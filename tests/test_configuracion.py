import pytest
from pydantic import ValidationError

from app.config import Configuracion

BASE = {"postgres_db": "sigem", "postgres_user": "sigem", "postgres_password": "x", "postgres_host": "db"}


@pytest.mark.parametrize("secreto", ["", "   ", "corto", "a" * 31])
def test_jwt_secreto_vacio_o_corto_impide_arrancar(secreto):
    with pytest.raises(ValidationError, match="JWT_SECRETO debe tener al menos 32 caracteres"):
        Configuracion(_env_file=None, **BASE, jwt_secreto=secreto)


def test_jwt_secreto_valido():
    secreto = "f" * 64
    assert Configuracion(_env_file=None, **BASE, jwt_secreto=secreto).jwt_secreto.get_secret_value() == secreto
