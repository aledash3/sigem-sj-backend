from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import transaccion
from app.models.producto import Producto
from app.models.usuario import Usuario
from app.repositories import categoria_repository, producto_repository
from app.schemas.producto_schema import ProductoCambios, ProductoEntrada
from app.services import bitacora_service
from app.services.errores import Conflicto, ErrorNegocio, NoEncontrado


def _duplicado(error: IntegrityError) -> Conflicto:
    texto = str(error.orig).lower()
    if "codigo_interno" in texto:
        return Conflicto("Ya existe un producto con ese código interno.")
    if "codigo_barras" in texto:
        return Conflicto("Ya existe un producto con ese código de barras.")
    raise error


def _validar_categoria(sesion: Session, id_categoria: int) -> None:
    if categoria_repository.buscar_por_id(sesion, id_categoria) is None:
        raise NoEncontrado("La categoría no existe.")


def obtener(sesion: Session, id_producto: int) -> Producto:
    producto = producto_repository.buscar_por_id(sesion, id_producto)
    if producto is None:
        raise NoEncontrado("El producto no existe.")
    return producto


def obtener_por_codigo_barras(sesion: Session, codigo: str) -> Producto:
    producto = producto_repository.buscar_por_codigo_barras(sesion, codigo)
    if producto is None:
        raise NoEncontrado("No existe un producto con ese código de barras.")
    return producto


def buscar(sesion: Session, texto: str | None, id_categoria: int | None, solo_activos: bool) -> list[Producto]:
    return producto_repository.buscar(sesion, texto, id_categoria, solo_activos)


def registrar(sesion: Session, datos: ProductoEntrada) -> Producto:
    """RF-CF-03: el stock inicia en cero; lo aumenta Inventario al confirmar una recepción."""
    try:
        with transaccion(sesion):
            _validar_categoria(sesion, datos.id_categoria)
            producto = Producto(**datos.model_dump())
            producto_repository.guardar(sesion, producto)
    except IntegrityError as error:
        raise _duplicado(error) from error
    sesion.refresh(producto)
    return producto


def editar(sesion: Session, id_producto: int, datos: ProductoCambios) -> Producto:
    try:
        with transaccion(sesion):
            producto = obtener(sesion, id_producto)
            cambios = datos.model_dump(exclude_unset=True)
            if "id_categoria" in cambios:
                _validar_categoria(sesion, cambios["id_categoria"])
            for campo, valor in cambios.items():
                setattr(producto, campo, valor)
            sesion.flush()
    except IntegrityError as error:
        raise _duplicado(error) from error
    sesion.refresh(producto)
    return producto


def cambiar_precio(sesion: Session, id_producto: int, precio: Decimal, actor: Usuario) -> Producto:
    """RF-CF-04 y RN-CF-02: solo el administrador (lo exige el controlador); queda en la bitácora."""
    with transaccion(sesion):
        producto = obtener(sesion, id_producto)
        if not producto.activo:
            raise ErrorNegocio("No se puede cambiar el precio de un producto desactivado.")
        anterior = producto.precio_venta
        producto.precio_venta = precio
        bitacora_service.registrar(sesion, actor.id, "producto", "CAMBIAR_PRECIO",
                                   {"id": producto.id, "precio_venta": anterior},
                                   {"id": producto.id, "precio_venta": precio})
    sesion.refresh(producto)
    return producto


def desactivar(sesion: Session, id_producto: int, actor: Usuario) -> Producto:
    with transaccion(sesion):
        producto = obtener(sesion, id_producto)
        producto.activo = False
        bitacora_service.registrar(sesion, actor.id, "producto", "DESACTIVAR",
                                   {"id": producto.id, "activo": True}, {"id": producto.id, "activo": False})
    sesion.refresh(producto)
    return producto
