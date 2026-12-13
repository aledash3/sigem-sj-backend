from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.models.venta import MEDIOS_PAGO
from app.services.identificacion import validar_identificacion

Dinero = {"ge": 0, "max_digits": 12, "decimal_places": 2}
MedioPago = Literal[MEDIOS_PAGO]  # type: ignore[valid-type]


class Entrada(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class LineaEntrada(Entrada):
    id_producto: int = Field(gt=0, examples=[1])
    cantidad: Decimal = Field(gt=0, max_digits=12, decimal_places=3, examples=[2])


class CarritoEntrada(Entrada):
    """Carrito sin confirmar: el cliente lo reenvía cada vez que cambia una cantidad o quita una línea."""

    detalles: list[LineaEntrada] = Field(min_length=1, max_length=200)


class ClienteFactura(Entrada):
    """RN-VEN-03: cédula o RUC válidos y correo obligatorio para enviar la factura electrónica."""

    identificacion: str = Field(min_length=10, max_length=13, examples=["1710034065"])
    razon_social: str = Field(min_length=1, max_length=300, examples=["Cliente de prueba"])
    correo: EmailStr = Field(max_length=120, examples=["cliente@example.org"])

    @field_validator("identificacion")
    @classmethod
    def validar_identificacion(cls, valor: str) -> str:
        return validar_identificacion(valor)


class VentaEntrada(CarritoEntrada):
    id_origen: str = Field(min_length=1, max_length=60, pattern=r"^[A-Za-z0-9._:-]+$", examples=["caja01-0007"])
    id_turno: int = Field(gt=0, examples=[1])
    medio_pago: MedioPago = Field(examples=["EFECTIVO"])
    monto_recibido: Decimal | None = Field(default=None, examples=["20.00"], **Dinero)
    referencia_pago: str | None = Field(default=None, min_length=1, max_length=60)
    pago_verificado: bool = Field(default=False, description="Transferencia o QR confirmados por el cajero")
    id_cliente: int | None = Field(default=None, gt=0)
    solicita_factura: bool = False
    cliente_factura: ClienteFactura | None = None

    @model_validator(mode="after")
    def validar_pago(self):
        if self.medio_pago == "EFECTIVO" and self.monto_recibido is None:
            raise ValueError("monto_recibido es obligatorio para pagos en efectivo")
        if self.medio_pago in ("TRANSFERENCIA", "QR"):
            if not self.referencia_pago:
                raise ValueError("referencia_pago es obligatoria para transferencia o QR")
            if not self.pago_verificado:
                raise ValueError("el pago por transferencia o QR debe estar verificado")
        if self.medio_pago == "FIADO" and self.id_cliente is None:
            raise ValueError("id_cliente es obligatorio para vender a fiado")
        return self


class AnulacionEntrada(Entrada):
    motivo: str = Field(min_length=5, max_length=250, examples=["Cliente devolvió el producto sellado"])


class LineaRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id_producto: int
    nombre_producto: str
    cantidad: Decimal
    precio_unitario: Decimal
    tarifa_iva: Decimal
    id_promocion: int | None
    descuento: Decimal
    base_imponible: Decimal
    iva: Decimal
    total: Decimal


class CotizacionRespuesta(BaseModel):
    detalles: list[LineaRespuesta]
    subtotal_iva_0: Decimal
    subtotal_gravado: Decimal
    descuento: Decimal
    iva: Decimal
    total: Decimal


class ComprobanteResumen(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    numero: str
    clave_acceso: str
    estado: str
    simulado: bool


class VentaRespuesta(CotizacionRespuesta):
    model_config = ConfigDict(from_attributes=True)

    id: int
    id_origen: str
    id_usuario: int
    id_turno: int
    id_cliente: int | None
    fecha_hora: datetime
    medio_pago: str
    referencia_pago: str | None
    tipo_comprobante: str
    monto_recibido: Decimal
    vuelto: Decimal
    estado: str
    motivo_anulacion: str | None
    fecha_anulacion: datetime | None
    comprobante: ComprobanteResumen | None


class TotalesTurno(BaseModel):
    """Lo que Caja (#5) y Reportes (#7) leen de Ventas. Excluye las anuladas."""

    id_turno: int
    ventas_confirmadas: int
    por_medio_pago: dict[str, Decimal]
    total: Decimal
    ventas_anuladas: int
    total_anulado: Decimal


class ComprobanteRespuesta(ComprobanteResumen):
    id_venta: int
    identificacion_comprador: str
    razon_social_comprador: str
    correo_comprador: str | None
    intentos: int
    ultimo_error: str | None
    numero_autorizacion: str | None
    fecha_autorizacion: datetime | None


class FiltroVentas(BaseModel):
    desde: date | None = None
    hasta: date | None = None
    id_turno: int | None = None
    estado: str | None = None
