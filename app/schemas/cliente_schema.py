from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.services.identificacion import validar_identificacion


class Entrada(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ClienteEntrada(Entrada):
    identificacion: str = Field(
        pattern=r"^[0-9]{10}([0-9]{3})?$", description="Cédula de 10 o RUC de 13 dígitos"
    )
    nombre_completo: str = Field(min_length=1, max_length=150)
    telefono: str = Field(pattern=r"^\+?[0-9]{7,15}$")
    correo: EmailStr = Field(max_length=120)

    @field_validator("identificacion")
    @classmethod
    def validar_documento(cls, valor: str) -> str:
        return validar_identificacion(valor)


class ClienteSalida(ClienteEntrada):
    model_config = ConfigDict(from_attributes=True)
    id: int
    limite: Decimal


class Limite(Entrada):
    limite: Decimal = Field(ge=0, max_digits=12, decimal_places=2)


class AbonoEntrada(Entrada):
    monto: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    id_turno: int = Field(gt=0)


class Movimiento(BaseModel):
    fecha: datetime
    tipo: str
    referencia: int
    monto: Decimal
    pendiente: Decimal | None = None


class Compra(BaseModel):
    id: int
    fecha_hora: datetime
    medio_pago: str
    total: Decimal


class Ficha(ClienteSalida):
    saldo: Decimal
    en_mora: bool
    movimientos: list[Movimiento]
    frecuente: bool
    productos_preferidos: list[str]
    medio_habitual: str | None
