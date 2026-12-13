from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.proveedor import DetallePedidoProveedor, PedidoProveedor


def _consulta():
    return select(PedidoProveedor).options(
        joinedload(PedidoProveedor.proveedor),
        selectinload(PedidoProveedor.detalles).joinedload(
            DetallePedidoProveedor.producto
        ),
    )


def buscar_por_id(
    sesion: Session, id_pedido: int, bloquear: bool = False
) -> PedidoProveedor | None:
    consulta = _consulta().where(PedidoProveedor.id == id_pedido)
    if bloquear:
        consulta = consulta.with_for_update(of=PedidoProveedor)
    return sesion.scalar(consulta)


def buscar(
    sesion: Session,
    id_proveedor: int | None,
    desde: date | None,
    hasta: date | None,
    estado: str | None,
) -> list[PedidoProveedor]:
    consulta = _consulta().order_by(
        PedidoProveedor.fecha.desc(), PedidoProveedor.id.desc()
    )
    if id_proveedor is not None:
        consulta = consulta.where(PedidoProveedor.id_proveedor == id_proveedor)
    if desde is not None:
        consulta = consulta.where(PedidoProveedor.fecha >= desde)
    if hasta is not None:
        consulta = consulta.where(PedidoProveedor.fecha <= hasta)
    if estado:
        consulta = consulta.where(PedidoProveedor.estado == estado)
    return list(sesion.scalars(consulta))


def guardar(sesion: Session, pedido: PedidoProveedor) -> None:
    sesion.add(pedido)
    sesion.flush()
