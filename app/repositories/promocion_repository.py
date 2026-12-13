from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.promocion import Promocion


def buscar_por_id(sesion: Session, id_promocion: int) -> Promocion | None:
    return sesion.get(Promocion, id_promocion)


def listar(sesion: Session, solo_vigentes: bool, hoy: date) -> list[Promocion]:
    consulta = select(Promocion).order_by(Promocion.id)
    if solo_vigentes:
        consulta = consulta.where(Promocion.activa.is_(True), Promocion.fecha_inicio <= hoy,
                                  Promocion.fecha_fin >= hoy)
    return list(sesion.scalars(consulta))


def vigentes_para(sesion: Session, ids_producto: set[int], ids_categoria: set[int], hoy: date) -> list[Promocion]:
    consulta = select(Promocion).where(
        Promocion.activa.is_(True),
        Promocion.fecha_inicio <= hoy,
        Promocion.fecha_fin >= hoy,
        or_(Promocion.id_producto.in_(ids_producto), Promocion.id_categoria.in_(ids_categoria)),
    )
    return list(sesion.scalars(consulta))


def guardar(sesion: Session, promocion: Promocion) -> None:
    sesion.add(promocion)
    sesion.flush()
