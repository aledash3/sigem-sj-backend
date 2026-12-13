from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.bitacora_auditoria import BitacoraAuditoria


def agregar(sesion: Session, registro: BitacoraAuditoria) -> None:
    sesion.add(registro)
    sesion.flush()


def listar(sesion: Session, entidad: str | None, limite: int) -> list[BitacoraAuditoria]:
    consulta = select(BitacoraAuditoria).order_by(BitacoraAuditoria.id.desc()).limit(limite)
    if entidad:
        consulta = consulta.where(BitacoraAuditoria.entidad == entidad)
    return list(sesion.scalars(consulta))
