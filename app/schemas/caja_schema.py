from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field

Importe = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]


class Entrada(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Apertura(Entrada):
    monto_inicial: Decimal = Field(ge=0, max_digits=12, decimal_places=2, examples=["50.00"])


class MovimientoEntrada(Entrada):
    tipo: Literal["INGRESO", "EGRESO"]
    monto: Decimal = Field(gt=0, max_digits=12, decimal_places=2, examples=["15.00"])
    concepto: str = Field(min_length=1, max_length=150, examples=["Pago al panadero"])


class Arqueo(Entrada):
    efectivo_contado: Importe
    transferencias_verificadas: Importe
    observacion: str | None = Field(default=None, max_length=300)


class MovimientoRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    id_turno: int
    id_usuario: int
    fecha: datetime
    tipo: str
    concepto: str
    monto: Decimal


class ResumenTurno(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    id_usuario: int
    estado: str
    fecha_apertura: datetime
    fecha_cierre: datetime | None
    monto_inicial: Decimal
    ventas_efectivo: Decimal = Decimal(0)
    ventas_transferencia: Decimal = Decimal(0)
    ventas_fiado: Decimal = Decimal(0)
    ingresos: Decimal = Decimal(0)
    egresos: Decimal = Decimal(0)
    efectivo_contado: Decimal | None
    transferencias_verificadas: Decimal | None
    diferencia: Decimal | None
    observacion: str | None

    @computed_field
    @property
    def efectivo_esperado(self) -> Decimal:
        return self.monto_inicial + self.ventas_efectivo + self.ingresos - self.egresos
