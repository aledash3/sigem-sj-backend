from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.categoria import Categoria


def listar(sesion: Session) -> list[Categoria]:
    consulta = select(Categoria).order_by(Categoria.nombre)
    return list(sesion.scalars(consulta))


def buscar_por_id(sesion: Session, id_categoria: int) -> Categoria | None:
    return sesion.get(Categoria, id_categoria)


def guardar(sesion: Session, categoria: Categoria) -> None:
    sesion.add(categoria)
    sesion.flush()
