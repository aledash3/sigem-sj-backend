from datetime import UTC

from sqlalchemy import String, cast, func, select
from sqlalchemy.orm import Session

from app.models.caja import MovimientoCaja, TurnoCaja
from app.models.venta import ANULADA, FIADO, ZONA_ECUADOR, Venta


def buscar(sesion: Session, id_turno: int, bloquear: bool = False) -> TurnoCaja | None:
    consulta = select(TurnoCaja).where(TurnoCaja.id == id_turno)
    if bloquear:
        # El cierre y cada cobro toman el mismo bloqueo hasta confirmar la transacción.
        consulta = consulta.with_for_update().execution_options(populate_existing=True)
    return sesion.scalar(consulta)


def totales(sesion: Session, turno: TurnoCaja):
    """Conservar los cobros originales y excluir solo fiados anulados antes del cierre."""
    anulada = select(Venta.id).where(
        Venta.id_turno == turno.id,
        Venta.medio_pago == FIADO,
        Venta.estado == ANULADA,
        cast(Venta.id, String) == MovimientoCaja.id_origen,
    )
    cierre = turno.fecha_cierre
    if cierre is not None:
        # SQLite omite la zona al guardar. Caja escribe UTC y Ventas hora de Ecuador.
        if cierre.tzinfo is None:
            cierre = cierre.replace(tzinfo=UTC).astimezone(ZONA_ECUADOR).replace(tzinfo=None)
        anulada = anulada.where(Venta.fecha_anulacion <= cierre)
    fiado_anulado = (
        (MovimientoCaja.tipo == "VENTA")
        & (MovimientoCaja.medio_pago == FIADO)
        & anulada.exists()
    )
    return sesion.execute(
        select(MovimientoCaja.tipo, MovimientoCaja.medio_pago, func.sum(MovimientoCaja.monto))
        .where(MovimientoCaja.id_turno == turno.id, ~fiado_anulado)
        .group_by(MovimientoCaja.tipo, MovimientoCaja.medio_pago)
    ).all()


def guardar(sesion: Session, registro: TurnoCaja | MovimientoCaja) -> None:
    sesion.add(registro)
    sesion.flush()
