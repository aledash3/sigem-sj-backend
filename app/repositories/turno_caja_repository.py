from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.caja import MovimientoCaja, TurnoCaja


def buscar(sesion: Session, id_turno: int, bloquear: bool = False) -> TurnoCaja | None:
    consulta = select(TurnoCaja).where(TurnoCaja.id == id_turno)
    if bloquear:
        # El cierre y cada cobro toman el mismo bloqueo hasta confirmar la transacción.
        consulta = consulta.with_for_update().execution_options(populate_existing=True)
    return sesion.scalar(consulta)


def totales(sesion: Session, id_turno: int):
    return sesion.execute(
        select(MovimientoCaja.tipo, MovimientoCaja.medio_pago, func.sum(MovimientoCaja.monto))
        .where(MovimientoCaja.id_turno == id_turno)
        .group_by(MovimientoCaja.tipo, MovimientoCaja.medio_pago)
    ).all()


def guardar(sesion: Session, registro: TurnoCaja | MovimientoCaja) -> None:
    sesion.add(registro)
    sesion.flush()
