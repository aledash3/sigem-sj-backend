from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.inventario import MovimientoInventario

ECUADOR = ZoneInfo("America/Guayaquil")


def _medianoche(sesion: Session, dia: date) -> datetime:
    instante = datetime.combine(dia, time.min, ECUADOR).astimezone(UTC)
    if sesion.get_bind().dialect.name == "sqlite":
        return instante.replace(tzinfo=None)
    return instante


def guardar(sesion: Session, movimiento: MovimientoInventario) -> None:
    sesion.add(movimiento)
    sesion.flush()


def buscar_por_id(sesion: Session, id_movimiento: int) -> MovimientoInventario | None:
    return sesion.get(MovimientoInventario, id_movimiento)


def salida_por_referencia(
    sesion: Session, id_producto: int, referencia: str
) -> MovimientoInventario | None:
    """Última salida del producto con esa referencia; la usa el reintegro."""
    return sesion.scalar(
        select(MovimientoInventario)
        .where(
            MovimientoInventario.id_producto == id_producto,
            MovimientoInventario.tipo == "SALIDA",
            MovimientoInventario.referencia == referencia,
        )
        .order_by(MovimientoInventario.id.desc())
        .limit(1)
    )


def total_reintegrado(
    sesion: Session, id_producto: int, referencia: str
) -> Decimal:
    """Cantidad ya devuelta para una referencia; evita reintegros duplicados."""
    total = sesion.scalar(
        select(func.coalesce(func.sum(MovimientoInventario.cantidad), 0)).where(
            MovimientoInventario.id_producto == id_producto,
            MovimientoInventario.tipo == "REINTEGRO",
            MovimientoInventario.referencia == referencia,
        )
    )
    return Decimal(total or 0)


def listar(
    sesion: Session,
    id_producto: int | None,
    desde: date | None,
    hasta: date | None,
    tipo: str | None,
    limite: int,
) -> list[MovimientoInventario]:
    consulta = (
        select(MovimientoInventario)
        .order_by(MovimientoInventario.id.desc())
        .limit(limite)
    )
    if id_producto is not None:
        consulta = consulta.where(
            MovimientoInventario.id_producto == id_producto
        )
    if desde is not None:
        consulta = consulta.where(
            MovimientoInventario.fecha_hora >= _medianoche(sesion, desde)
        )
    if hasta is not None:
        consulta = consulta.where(
            MovimientoInventario.fecha_hora
            < _medianoche(sesion, hasta + timedelta(days=1))
        )
    if tipo:
        consulta = consulta.where(MovimientoInventario.tipo == tipo)
    return list(sesion.scalars(consulta))
