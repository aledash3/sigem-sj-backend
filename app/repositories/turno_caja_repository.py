from sqlalchemy import String, cast, func, select, tuple_
from sqlalchemy.orm import Session

from app.models.caja import MovimientoCaja, TurnoCaja
from app.models.venta import ANULADA, FIADO, Venta


def buscar(sesion: Session, id_turno: int, bloquear: bool = False) -> TurnoCaja | None:
    consulta = select(TurnoCaja).where(TurnoCaja.id == id_turno)
    if bloquear:
        # El cierre y cada cobro toman el mismo bloqueo hasta confirmar la transacción.
        consulta = consulta.with_for_update().execution_options(populate_existing=True)
    return sesion.scalar(consulta)


def totales_por_turno(sesion: Session, ids: list[int]):
    """Caja y Reportes usan el mismo corte para los fiados de cada turno."""
    m = MovimientoCaja
    cierre = TurnoCaja.fecha_cierre
    if sesion.get_bind().dialect.name == "sqlite":
        # SQLite guarda Caja en UTC y Ventas en hora de Ecuador, sin zona.
        # Convertir los segundos completos y conservar los microsegundos del cierre.
        segundos = func.datetime(func.substr(cierre, 1, 19), "-5 hours", type_=String)
        cierre = segundos + func.substr(cierre, 20)
    anuladas = (
        select(Venta.id_turno, cast(Venta.id, String))
        .join(TurnoCaja, TurnoCaja.id == Venta.id_turno)
        .where(
            Venta.id_turno.in_(ids),
            Venta.medio_pago == FIADO,
            Venta.estado == ANULADA,
            TurnoCaja.fecha_cierre.is_(None) | (Venta.fecha_anulacion <= cierre),
        )
    )
    fiado_anulado = (
        (m.tipo == "VENTA")
        & (m.medio_pago == FIADO)
        & m.id_origen.is_not(None)
        & tuple_(m.id_turno, m.id_origen).in_(anuladas)
    )
    return sesion.execute(
        select(m.id_turno, m.tipo, m.medio_pago, func.sum(m.monto))
        .where(m.id_turno.in_(ids), ~fiado_anulado)
        .group_by(m.id_turno, m.tipo, m.medio_pago)
    ).all()


def guardar(sesion: Session, registro: TurnoCaja | MovimientoCaja) -> None:
    sesion.add(registro)
    sesion.flush()
