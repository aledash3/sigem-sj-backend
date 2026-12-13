from datetime import datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.cliente import Cliente, Fiado
from app.models.venta import CONFIRMADA, ZONA_ECUADOR, DetalleVenta, Venta


def buscar(sesion: Session, q: str):
    consulta = select(Cliente)
    if q:
        consulta = consulta.where(
            Cliente.identificacion.startswith(q, autoescape=True)
            | Cliente.nombre_completo.icontains(q, autoescape=True)
        )
    return sesion.scalars(consulta.order_by(Cliente.nombre_completo, Cliente.id).limit(100)).all()


def pendientes(sesion, cliente_id):
    return sesion.scalars(
        select(Fiado)
        .where(Fiado.id_cliente == cliente_id, Fiado.pendiente > 0)
        .order_by(Fiado.fecha, Fiado.id_venta)
    ).all()


def confirmadas(cliente_id, desde=None, hasta=None):
    consulta = select(Venta).where(Venta.id_cliente == cliente_id, Venta.estado == CONFIRMADA)
    if desde:
        consulta = consulta.where(
            Venta.fecha_hora >= datetime.combine(desde, time.min, ZONA_ECUADOR)
        )
    if hasta:
        consulta = consulta.where(
            Venta.fecha_hora <= datetime.combine(hasta, time.max, ZONA_ECUADOR)
        )
    return consulta


def preferencias(sesion, cliente_id, hoy, dias, minimo):
    compras = confirmadas(cliente_id).subquery()
    recientes = confirmadas(cliente_id, hoy - timedelta(days=dias - 1), hoy).subquery()
    visitas = sesion.scalar(select(func.count()).select_from(recientes))
    medio = sesion.scalar(
        select(compras.c.medio_pago)
        .group_by(compras.c.medio_pago)
        .order_by(func.count().desc(), compras.c.medio_pago)
        .limit(1)
    )
    productos = sesion.scalars(
        select(func.max(DetalleVenta.nombre_producto))
        .join(compras, compras.c.id == DetalleVenta.id_venta)
        .group_by(DetalleVenta.id_producto)
        .order_by(func.sum(DetalleVenta.cantidad).desc(), DetalleVenta.id_producto)
        .limit(5)
    ).all()
    return visitas >= minimo, productos, medio
