from datetime import date

from sqlalchemy import case, select
from sqlalchemy.orm import Session

from app.models.inventario import LoteCaducidad


def buscar_por_id(
    sesion: Session, id_lote: int, bloquear: bool = False
) -> LoteCaducidad | None:
    consulta = select(LoteCaducidad).where(LoteCaducidad.id == id_lote)
    if bloquear:
        consulta = consulta.with_for_update(of=LoteCaducidad)
    return sesion.scalar(consulta)


def buscar_por_codigo(
    sesion: Session, id_producto: int, codigo: str
) -> LoteCaducidad | None:
    return sesion.scalar(
        select(LoteCaducidad).where(
            LoteCaducidad.id_producto == id_producto,
            LoteCaducidad.codigo_lote == codigo,
        )
    )


def disponibles_fefo(sesion: Session, id_producto: int) -> list[LoteCaducidad]:
    """Primero vence primero (FEFO). Un lote sin caducidad se consume al final."""
    sin_caducidad = case((LoteCaducidad.fecha_caducidad.is_(None), 1), else_=0)
    consulta = (
        select(LoteCaducidad)
        .where(
            LoteCaducidad.id_producto == id_producto,
            LoteCaducidad.cantidad_disponible > 0,
        )
        .order_by(
            sin_caducidad,
            LoteCaducidad.fecha_caducidad,
            LoteCaducidad.fecha_ingreso,
            LoteCaducidad.id,
        )
        .with_for_update(of=LoteCaducidad)
    )
    return list(sesion.scalars(consulta))


def listar(
    sesion: Session,
    id_producto: int | None,
    solo_disponibles: bool,
    hasta: date | None = None,
) -> list[LoteCaducidad]:
    consulta = select(LoteCaducidad).order_by(
        LoteCaducidad.fecha_caducidad, LoteCaducidad.id
    )
    if id_producto is not None:
        consulta = consulta.where(LoteCaducidad.id_producto == id_producto)
    if solo_disponibles:
        consulta = consulta.where(LoteCaducidad.cantidad_disponible > 0)
    if hasta is not None:
        consulta = consulta.where(
            LoteCaducidad.fecha_caducidad.is_not(None),
            LoteCaducidad.fecha_caducidad <= hasta,
        )
    return list(sesion.scalars(consulta))


def por_vencer(sesion: Session, hasta: date) -> list[LoteCaducidad]:
    return [
        lote
        for lote in listar(sesion, None, solo_disponibles=True, hasta=hasta)
        if lote.producto.activo
    ]


def guardar(sesion: Session, lote: LoteCaducidad) -> None:
    sesion.add(lote)
    sesion.flush()
