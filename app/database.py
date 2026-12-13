from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session

from app.config import Configuracion


class Base(DeclarativeBase):
    pass


@lru_cache
def obtener_motor() -> Engine:
    return create_engine(Configuracion().url_base_datos, pool_pre_ping=True)


def obtener_sesion() -> Iterator[Session]:
    with Session(obtener_motor()) as sesion:
        yield sesion


@contextmanager
def transaccion(sesion: Session) -> Iterator[Session]:
    """Confirma al salir y revierte todo ante un error (DA-02).

    A diferencia de ``sesion.begin()``, funciona aunque la sesión ya haya leído datos en la
    misma petición, por ejemplo al validar el usuario autenticado.
    """
    try:
        yield sesion
        sesion.commit()
    except Exception:
        sesion.rollback()
        raise
