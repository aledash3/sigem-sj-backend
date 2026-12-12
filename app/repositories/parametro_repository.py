from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.parametro_sistema import ParametroSistema


def buscar(sesion: Session, clave: str) -> ParametroSistema | None:
    return sesion.get(ParametroSistema, clave)


def listar(sesion: Session) -> list[ParametroSistema]:
    return list(sesion.scalars(select(ParametroSistema).order_by(ParametroSistema.clave)))


def guardar(sesion: Session, parametro: ParametroSistema) -> None:
    sesion.add(parametro)
    sesion.flush()
