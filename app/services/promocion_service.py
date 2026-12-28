from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.database import transaccion
from app.models.producto import Producto
from app.models.promocion import Promocion
from app.models.usuario import Usuario
from app.models.venta import ahora_ecuador
from app.repositories import categoria_repository, producto_repository, promocion_repository
from app.schemas.promocion_schema import PromocionEntrada
from app.services import bitacora_service
from app.services.errores import NoEncontrado


def hoy() -> date:
    return ahora_ecuador().date()


def listar(sesion: Session, solo_vigentes: bool) -> list[Promocion]:
    return promocion_repository.listar(sesion, solo_vigentes, hoy())


def crear(sesion: Session, datos: PromocionEntrada, actor: Usuario) -> Promocion:
    """RF-VEN-05: solo el administrador (lo exige el controlador). Queda en la bitácora."""
    with transaccion(sesion):
        if datos.id_producto and producto_repository.buscar_por_id(sesion, datos.id_producto) is None:
            raise NoEncontrado("El producto no existe.")
        if datos.id_categoria and categoria_repository.buscar_por_id(sesion, datos.id_categoria) is None:
            raise NoEncontrado("La categoría no existe.")
        promocion = Promocion(**datos.model_dump(), id_usuario=actor.id)
        promocion_repository.guardar(sesion, promocion)
        bitacora_service.registrar(sesion, actor.id, "promocion", "CREAR", None,
                                   {"id": promocion.id, **datos.model_dump()})
    sesion.refresh(promocion)
    return promocion


def desactivar(sesion: Session, id_promocion: int, actor: Usuario) -> Promocion:
    with transaccion(sesion):
        promocion = promocion_repository.buscar_por_id(sesion, id_promocion)
        if promocion is None:
            raise NoEncontrado("La promoción no existe.")
        if not promocion.activa:
            return promocion
        promocion.activa = False
        bitacora_service.registrar(sesion, actor.id, "promocion", "DESACTIVAR",
                                   {"id": promocion.id, "activa": True}, {"id": promocion.id, "activa": False})
    sesion.refresh(promocion)
    return promocion


def mejor_descuento(sesion: Session, productos: dict[int, Producto],
                    cantidades: dict[int, Decimal]) -> dict[int, Promocion]:
    """Para cada producto, la promoción vigente con mayor porcentaje cuya cantidad mínima se cumple.
    Las promociones no se acumulan."""
    vigentes = promocion_repository.vigentes_para(
        sesion, set(productos), {p.id_categoria for p in productos.values()}, hoy()
    )
    elegidas: dict[int, Promocion] = {}
    for id_producto, producto in productos.items():
        aplicables = [
            p for p in vigentes
            if (p.id_producto == id_producto or p.id_categoria == producto.id_categoria)
            and cantidades[id_producto] >= p.cantidad_minima
        ]
        if aplicables:
            elegidas[id_producto] = max(aplicables, key=lambda p: (p.porcentaje, -p.id))
    return elegidas
