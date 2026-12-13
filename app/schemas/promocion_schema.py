from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class PromocionEntrada(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    nombre: str = Field(min_length=1, max_length=120, examples=["Leche 10 % de descuento"])
    id_producto: int | None = Field(default=None, gt=0, examples=[1])
    id_categoria: int | None = Field(default=None, gt=0)
    porcentaje: Decimal = Field(gt=0, le=100, max_digits=5, decimal_places=2, examples=["10"])
    cantidad_minima: Decimal = Field(default=Decimal("1"), gt=0, max_digits=12, decimal_places=3)
    fecha_inicio: date = Field(examples=["2026-12-01"])
    fecha_fin: date = Field(examples=["2026-12-31"])

    @model_validator(mode="after")
    def validar(self):
        if (self.id_producto is None) == (self.id_categoria is None):
            raise ValueError("indique id_producto o id_categoria, solo uno")
        if self.fecha_fin < self.fecha_inicio:
            raise ValueError("fecha_fin no puede ser anterior a fecha_inicio")
        return self


class PromocionRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str
    id_producto: int | None
    id_categoria: int | None
    porcentaje: Decimal
    cantidad_minima: Decimal
    fecha_inicio: date
    fecha_fin: date
    activa: bool
