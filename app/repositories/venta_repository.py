from datetime import date, datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.comprobante_sri import ComprobanteSRI
from app.models.parametro_sistema import ParametroSistema
from app.models.venta import ZONA_ECUADOR, Venta


def buscar_por_id(sesion: Session, id_venta: int, bloquear: bool = False) -> Venta | None:
    if bloquear:
        return sesion.scalar(select(Venta).where(Venta.id == id_venta).with_for_update())
    return sesion.get(Venta, id_venta)


def buscar_por_origen(sesion: Session, id_origen: str) -> Venta | None:
    return sesion.scalar(select(Venta).where(Venta.id_origen == id_origen))


def listar(sesion: Session, desde: date | None, hasta: date | None, id_turno: int | None,
           estado: str | None, limite: int) -> list[Venta]:
    consulta = select(Venta).order_by(Venta.id.desc()).limit(limite)
    if desde:
        consulta = consulta.where(Venta.fecha_hora >= datetime.combine(desde, time.min, ZONA_ECUADOR))
    if hasta:
        consulta = consulta.where(
            Venta.fecha_hora < datetime.combine(hasta + timedelta(days=1), time.min, ZONA_ECUADOR)
        )
    if id_turno is not None:
        consulta = consulta.where(Venta.id_turno == id_turno)
    if estado:
        consulta = consulta.where(Venta.estado == estado)
    return list(sesion.scalars(consulta))


def totales_por_turno(sesion: Session, id_turno: int) -> list[tuple[str, str, int, object]]:
    """(estado, medio_pago, número de ventas, suma del total) del turno."""
    consulta = (
        select(Venta.estado, Venta.medio_pago, func.count(Venta.id), func.sum(Venta.total))
        .where(Venta.id_turno == id_turno)
        .group_by(Venta.estado, Venta.medio_pago)
    )
    return [tuple(fila) for fila in sesion.execute(consulta)]


def guardar(sesion: Session, venta: Venta) -> None:
    sesion.add(venta)
    sesion.flush()


def bloquear_parametro(sesion: Session, clave: str) -> ParametroSistema | None:
    return sesion.scalar(select(ParametroSistema).where(ParametroSistema.clave == clave).with_for_update())


def buscar_comprobante(sesion: Session, id_comprobante: int, bloquear: bool = False) -> ComprobanteSRI | None:
    consulta = select(ComprobanteSRI).where(ComprobanteSRI.id == id_comprobante)
    return sesion.scalar(consulta.with_for_update() if bloquear else consulta)


def listar_comprobantes(sesion: Session, estado: str | None, limite: int) -> list[ComprobanteSRI]:
    consulta = select(ComprobanteSRI).order_by(ComprobanteSRI.id).limit(limite)
    if estado:
        consulta = consulta.where(ComprobanteSRI.estado == estado)
    return list(sesion.scalars(consulta))
