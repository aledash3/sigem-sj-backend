"""Asignación de códigos de barras y preparación de etiquetas."""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import transaccion
from app.models.producto import Producto
from app.models.usuario import Usuario
from app.repositories import (
    producto_repository,
)
from app.schemas.inventario_schema import (
    CodigoBarrasEntrada,
    EtiquetaEntrada,
    EtiquetaRespuesta,
)
from app.services import bitacora_service
from app.services.errores import Conflicto
from app.services.inventario_movimientos import _producto


def _generar_ean13(id_producto: int) -> str:
    base = f"200{id_producto:09d}"
    suma = sum(
        int(digito) * (1 if posicion % 2 == 0 else 3) for posicion, digito in enumerate(base)
    )
    return f"{base}{(10 - suma % 10) % 10}"


def _asignar_codigo_interno(sesion: Session, producto: Producto, actor: Usuario) -> str:
    if producto.codigo_barras:
        return producto.codigo_barras
    codigo = _generar_ean13(producto.id)
    if producto_repository.buscar_por_codigo_barras(sesion, codigo) is not None:
        raise Conflicto("Ya existe un producto con ese código de barras.")
    anterior = producto.codigo_barras
    producto.codigo_barras = codigo
    bitacora_service.registrar(
        sesion,
        actor.id,
        "producto",
        "ASIGNAR_CODIGO_BARRAS",
        {"id": producto.id, "codigo_barras": anterior},
        {"id": producto.id, "codigo_barras": codigo},
    )
    sesion.flush()
    return codigo


def asignar_codigo_barras(
    sesion: Session, id_producto: int, datos: CodigoBarrasEntrada, actor: Usuario
) -> Producto:
    """RF-INV-08: cada producto recibe un código único; el interno es un EAN-13 válido."""
    try:
        with transaccion(sesion):
            producto = _producto(sesion, id_producto)
            if not producto.activo:
                raise Conflicto("No se puede asignar un código a un producto inactivo.")
            if datos.codigo is None:
                if producto.codigo_barras and not datos.regenerar:
                    raise Conflicto("El producto ya tiene un código de barras.")
                codigo = _generar_ean13(producto.id)
            else:
                codigo = datos.codigo
            existente = producto_repository.buscar_por_codigo_barras(sesion, codigo)
            if existente is not None and existente.id != producto.id:
                raise Conflicto("Ya existe un producto con ese código de barras.")
            anterior = producto.codigo_barras
            producto.codigo_barras = codigo
            sesion.flush()
            bitacora_service.registrar(
                sesion,
                actor.id,
                "producto",
                "ASIGNAR_CODIGO_BARRAS",
                {"id": producto.id, "codigo_barras": anterior},
                {"id": producto.id, "codigo_barras": codigo},
            )
    except IntegrityError as error:
        raise Conflicto("Ya existe un producto con ese código de barras.") from error
    sesion.refresh(producto)
    return producto


def etiquetas(sesion: Session, datos: EtiquetaEntrada, actor: Usuario) -> list[EtiquetaRespuesta]:
    """RF-INV-08: nombre, precio final con IVA y código de barras para imprimir."""
    try:
        with transaccion(sesion):
            resultado = []
            for id_producto in datos.id_productos:
                producto = _producto(sesion, id_producto)
                if not producto.activo:
                    raise Conflicto(f"{producto.nombre}: el producto está inactivo.")
                codigo = _asignar_codigo_interno(sesion, producto, actor)
                resultado.append(
                    EtiquetaRespuesta(
                        id_producto=producto.id,
                        nombre=producto.nombre,
                        codigo_barras=codigo,
                        precio=producto.precio_venta,
                        copias=datos.copias,
                    )
                )
    except IntegrityError as error:
        raise Conflicto("Ya existe un producto con ese código de barras.") from error
    return resultado
