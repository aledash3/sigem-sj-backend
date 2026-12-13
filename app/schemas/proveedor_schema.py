from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

Cantidad = {"gt": 0, "max_digits": 12, "decimal_places": 3}
Costo = {"ge": 0, "max_digits": 12, "decimal_places": 2}
Importe = {"ge": 0, "max_digits": 14, "decimal_places": 2}


class Entrada(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class ProveedorEntrada(Entrada):
    ruc: str = Field(
        min_length=13,
        max_length=13,
        pattern=r"^\d{13}$",
        examples=["1790000000001"],
    )
    razon_social: str = Field(
        min_length=1, max_length=150, examples=["Distribuidora Andina"]
    )
    telefono: str = Field(min_length=1, max_length=20, examples=["0990000000"])
    correo: EmailStr = Field(
        max_length=120,
        examples=["ventas@example.org"],
        description="Correo válido de hasta 120 caracteres.",
    )
    plazo_pago_dias: int = Field(default=0, ge=0, le=365, examples=[30])


class ProveedorCambios(Entrada):
    """Los campos son opcionales, pero ninguno admite null."""

    ruc: str = Field(default=None, min_length=13, max_length=13, pattern=r"^\d{13}$")
    razon_social: str = Field(default=None, min_length=1, max_length=150)
    telefono: str = Field(default=None, min_length=1, max_length=20)
    correo: EmailStr = Field(default=None, max_length=120)
    plazo_pago_dias: int = Field(default=None, ge=0, le=365)
    activo: bool = Field(default=None)


class ProductoResumen(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    codigo_interno: str
    nombre: str


class DetallePedidoEntrada(Entrada):
    id_producto: int = Field(gt=0, examples=[1])
    cantidad: Decimal = Field(examples=["10"], **Cantidad)
    costo_unitario: Decimal = Field(default=Decimal(0), examples=["0.65"], **Costo)


class PedidoEntrada(Entrada):
    id_proveedor: int = Field(gt=0, examples=[1])
    fecha: date = Field(default_factory=date.today, examples=["2026-12-12"])
    detalles: list[DetallePedidoEntrada] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def _sin_productos_repetidos(self) -> "PedidoEntrada":
        ids = [detalle.id_producto for detalle in self.detalles]
        if len(ids) != len(set(ids)):
            raise ValueError("El pedido no puede repetir un producto.")
        return self


class PedidoEstadoEntrada(Entrada):
    estado: Literal["RECIBIDO", "CANCELADO"]


class DetalleCompraEntrada(Entrada):
    id_producto: int = Field(gt=0, examples=[1])
    cantidad: Decimal = Field(examples=["20"], **Cantidad)
    costo_unitario: Decimal = Field(examples=["0.65"], **Costo)


class CompraEntrada(Entrada):
    id_proveedor: int = Field(gt=0, examples=[1])
    id_pedido: int | None = Field(default=None, gt=0)
    numero: str = Field(
        min_length=1, max_length=30, examples=["001-001-000000123"]
    )
    fecha_compra: date = Field(default_factory=date.today, examples=["2026-12-12"])
    valor_iva: Decimal | None = Field(
        default=None,
        examples=["0.15"],
        description=(
            "Opcional. El servidor calcula el 15 % del subtotal; si se envía, "
            "el importe debe coincidir."
        ),
        **Importe,
    )
    detalles: list[DetalleCompraEntrada] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def _sin_productos_repetidos(self) -> "CompraEntrada":
        ids = [detalle.id_producto for detalle in self.detalles]
        if len(ids) != len(set(ids)):
            raise ValueError("La factura no puede repetir un producto.")
        return self


class ProveedorRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ruc: str
    razon_social: str
    telefono: str
    correo: str
    plazo_pago_dias: int
    activo: bool


class DetallePedidoRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    id_producto: int
    producto: ProductoResumen
    cantidad: Decimal
    costo_unitario: Decimal


class PedidoRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    id_proveedor: int
    proveedor: ProveedorRespuesta
    fecha: date
    estado: str
    estado_recepcion: str
    detalles: list[DetallePedidoRespuesta]


class DetalleCompraRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    id_producto: int
    producto: ProductoResumen
    cantidad: Decimal
    costo_unitario: Decimal
    subtotal_linea: Decimal


class CompraRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    id_proveedor: int
    proveedor: ProveedorRespuesta
    id_pedido: int | None
    numero: str
    fecha_compra: date
    subtotal: Decimal
    valor_iva: Decimal
    monto_total: Decimal
    estado_pago: str
    fecha_pago: datetime | None
    estado_recepcion: str
    detalles: list[DetalleCompraRespuesta]
