from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.proveedor import CompraProveedor, DetalleCompraProveedor


def _consulta():
    return select(CompraProveedor).options(
        joinedload(CompraProveedor.proveedor),
        selectinload(CompraProveedor.detalles).joinedload(
            DetalleCompraProveedor.producto
        ),
    )


def buscar_por_id(
    sesion: Session, id_compra: int, bloquear: bool = False
) -> CompraProveedor | None:
    consulta = _consulta().where(CompraProveedor.id == id_compra)
    if bloquear:
        consulta = consulta.with_for_update(of=CompraProveedor)
    return sesion.scalar(consulta)


def buscar_id_pedido(sesion: Session, id_compra: int) -> int | None:
    return sesion.scalar(
        select(CompraProveedor.id_pedido).where(CompraProveedor.id == id_compra)
    )


def listar_por_pedido(
    sesion: Session, id_pedido: int, bloquear: bool = False
) -> list[CompraProveedor]:
    """Facturas asociadas a un pedido; sirven para sincronizar su recepción."""
    consulta = (
        _consulta()
        .where(CompraProveedor.id_pedido == id_pedido)
        .order_by(CompraProveedor.id)
    )
    if bloquear:
        consulta = consulta.with_for_update(of=CompraProveedor)
    return list(
        sesion.scalars(consulta)
    )


def buscar(
    sesion: Session,
    id_proveedor: int | None,
    desde: date | None,
    hasta: date | None,
    estado_pago: str | None,
) -> list[CompraProveedor]:
    consulta = _consulta().order_by(
        CompraProveedor.fecha_compra.desc(), CompraProveedor.id.desc()
    )
    if id_proveedor is not None:
        consulta = consulta.where(CompraProveedor.id_proveedor == id_proveedor)
    if desde is not None:
        consulta = consulta.where(CompraProveedor.fecha_compra >= desde)
    if hasta is not None:
        consulta = consulta.where(CompraProveedor.fecha_compra <= hasta)
    if estado_pago:
        consulta = consulta.where(CompraProveedor.estado_pago == estado_pago)
    return list(sesion.scalars(consulta))


def guardar(sesion: Session, compra: CompraProveedor) -> None:
    sesion.add(compra)
    sesion.flush()
