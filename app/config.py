from functools import lru_cache

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

LONGITUD_MINIMA_SECRETO = 32


class Configuracion(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    postgres_db: str
    postgres_user: str
    postgres_password: SecretStr
    postgres_host: str
    postgres_port: int = 5432

    # Autenticación (RNF-10). JWT_SECRETO es obligatorio y no se publica.
    jwt_secreto: SecretStr
    jwt_minutos: int = 480
    intentos_maximos: int = 5
    minutos_bloqueo: int = 15

    @field_validator("jwt_secreto")
    @classmethod
    def _secreto_robusto(cls, secreto: SecretStr) -> SecretStr:
        """Un secreto vacío o corto permitiría falsificar sesiones; la API no arranca sin uno válido."""
        if len(secreto.get_secret_value().strip()) < LONGITUD_MINIMA_SECRETO:
            raise ValueError(
                f"JWT_SECRETO debe tener al menos {LONGITUD_MINIMA_SECRETO} caracteres. Genere uno con: "
                'python -c "import secrets; print(secrets.token_hex(32))"'
            )
        return secreto

    @property
    def url_base_datos(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


@lru_cache
def obtener_configuracion() -> Configuracion:
    return Configuracion()
