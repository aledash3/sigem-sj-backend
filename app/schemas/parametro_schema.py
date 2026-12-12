from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

ClaveParametro = Field(pattern=r"^[a-z0-9_]{2,60}$")


class ParametroEntrada(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    clave: str = ClaveParametro
    valor: str = Field(min_length=1, max_length=255)
    descripcion: str | None = Field(default=None, max_length=255)


class ParametrosEntrada(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parametros: list[ParametroEntrada] = Field(
        min_length=1,
        examples=[[
            {"clave": "dias_aviso_caducidad", "valor": "7", "descripcion": "Días antes de la caducidad"},
            {"clave": "dias_mora", "valor": "30"},
            {"clave": "compras_cliente_frecuente", "valor": "8"},
        ]],
    )


class ParametroRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    clave: str
    valor: str
    descripcion: str | None


class IvaCategoriaEntrada(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tarifa_iva: Decimal = Field(ge=0, le=100, max_digits=5, decimal_places=2, examples=["15"])


class IvaCategoriaRespuesta(BaseModel):
    id_categoria: int
    tarifa_iva: Decimal
    productos_actualizados: int


class BitacoraRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    id_usuario: int
    entidad: str
    accion: str
    detalle_anterior: str | None
    detalle_nuevo: str | None
    fecha_hora: datetime
