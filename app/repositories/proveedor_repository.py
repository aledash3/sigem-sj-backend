from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.proveedor import Proveedor


def buscar_por_id(sesion: Session, id_proveedor: int) -> Proveedor | None:
    return sesion.get(Proveedor, id_proveedor)


def buscar_por_ruc(sesion: Session, ruc: str) -> Proveedor | None:
    return sesion.scalar(select(Proveedor).where(Proveedor.ruc == ruc))


def buscar(
    sesion: Session, texto: str | None, activo: bool | None
) -> list[Proveedor]:
    consulta = select(Proveedor).order_by(Proveedor.razon_social)
    if texto:
        consulta = consulta.where(
            or_(
                Proveedor.razon_social.ilike(f"%{texto}%"),
                Proveedor.ruc == texto,
            )
        )
    if activo is not None:
        consulta = consulta.where(Proveedor.activo.is_(activo))
    return list(sesion.scalars(consulta))


def guardar(sesion: Session, proveedor: Proveedor) -> None:
    sesion.add(proveedor)
    sesion.flush()
