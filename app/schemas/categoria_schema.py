from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class CategoriaEntrada(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    nombre: str = Field(min_length=1, max_length=80, examples=["Lácteos"])
    descripcion: str | None = Field(default=None, max_length=250, examples=["Leche y yogur"])


class CategoriaRespuesta(CategoriaEntrada):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tarifa_iva: Decimal


class ErrorCategoria(BaseModel):
    detail: str
