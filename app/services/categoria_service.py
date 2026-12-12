from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import transaccion
from app.models.categoria import Categoria
from app.repositories import categoria_repository
from app.schemas.categoria_schema import CategoriaEntrada


class CategoriaRepetida(Exception):
    pass


def listar_categorias(sesion: Session) -> list[Categoria]:
    return categoria_repository.listar(sesion)


def crear_categoria(sesion: Session, datos: CategoriaEntrada) -> Categoria:
    categoria = Categoria(**datos.model_dump())
    try:
        with transaccion(sesion):
            categoria_repository.guardar(sesion, categoria)
    except IntegrityError as error:
        # El índice único también protege frente a dos altas simultáneas.
        if "uq_categoria_nombre" not in str(error.orig):
            raise
        raise CategoriaRepetida("Ya existe una categoría con ese nombre.") from error
    return categoria
