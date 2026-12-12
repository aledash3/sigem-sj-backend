from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.categoria import Categoria


def listar(sesion: Session) -> list[Categoria]:
    consulta = select(Categoria).order_by(Categoria.nombre)
    return list(sesion.scalars(consulta))


def guardar(sesion: Session, categoria: Categoria) -> None:
    sesion.add(categoria)
    sesion.flush()
