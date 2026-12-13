from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Cantidad = {"gt": 0, "max_digits": 12, "decimal_places": 3}
CantidadSaldos = {"ge": 0, "max_digits": 12, "decimal_places": 3}


class Entrada(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class ProductoResumen(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    codigo_interno: str
    codigo_barras: str | None
    nombre: str


class UsuarioResumen(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre_completo: str


class LoteRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    id_producto: int
    producto: ProductoResumen
    id_compra: int | None
    id_pedido: int | None
    codigo_lote: str | None
    cantidad_inicial: Decimal
    cantidad_disponible: Decimal
    costo_unitario: Decimal
    fecha_ingreso: date
    fecha_caducidad: date | None


class LoteMovimiento(BaseModel):
    id_lote: int
    cantidad: Decimal


class MovimientoRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    id_producto: int
    producto: ProductoResumen
    id_usuario: int
    usuario: UsuarioResumen
    id_lote: int | None
    tipo: str
    cantidad: Decimal
    saldo: Decimal
    motivo: str | None
    referencia: str | None
    detalle_lotes: list[LoteMovimiento] | None = None
    fecha_hora: datetime


class CaducidadEntrada(Entrada):
    id_producto: int = Field(gt=0, examples=[1])
    fecha_caducidad: date | None = Field(default=None, examples=["2027-01-31"])
    codigo_lote: str | None = Field(default=None, min_length=1, max_length=50)


class RecepcionEntrada(Entrada):
    """Una recepción completa: las cantidades y costos salen de la compra o del pedido."""

    id_compra: int | None = Field(default=None, gt=0, examples=[1])
    id_pedido: int | None = Field(default=None, gt=0, examples=[1])
    caducidades: list[CaducidadEntrada] = Field(
        default_factory=list, max_length=100
    )

    @model_validator(mode="after")
    def _un_solo_origen(self) -> "RecepcionEntrada":
        if (self.id_compra is None) == (self.id_pedido is None):
            raise ValueError("Indique una compra o un pedido, pero no ambos.")
        ids = [detalle.id_producto for detalle in self.caducidades]
        if len(ids) != len(set(ids)):
            raise ValueError("La recepción no puede repetir un producto.")
        return self


class RecepcionRespuesta(BaseModel):
    origen: Literal["COMPRA", "PEDIDO"]
    id_documento: int
    movimientos: list[MovimientoRespuesta]


class AjusteEntrada(Entrada):
    """RF-INV-04: todo ajuste exige motivo y queda firmado por quien lo autoriza."""

    id_producto: int = Field(gt=0, examples=[1])
    tipo: Literal["ENTRADA", "SALIDA"]
    cantidad: Decimal = Field(examples=["5"], **Cantidad)
    motivo: str = Field(min_length=5, max_length=200, examples=["Conteo físico"])
    fecha_caducidad: date | None = Field(default=None, examples=["2027-01-31"])
    codigo_lote: str | None = Field(default=None, min_length=1, max_length=50)

    @model_validator(mode="after")
    def _salida_sin_lote(self) -> "AjusteEntrada":
        if self.tipo == "SALIDA" and (
            self.fecha_caducidad is not None or self.codigo_lote is not None
        ):
            raise ValueError("Una salida no recibe caducidad ni código de lote.")
        return self


class AjusteRespuesta(BaseModel):
    movimiento: MovimientoRespuesta
    stock_actual: Decimal


class AlertaStock(BaseModel):
    producto: ProductoResumen
    stock_actual: Decimal
    stock_minimo: Decimal
    faltante: Decimal


class AlertaCaducidad(BaseModel):
    producto: ProductoResumen
    id_lote: int
    codigo_lote: str | None
    fecha_caducidad: date
    dias_restantes: int
    cantidad_disponible: Decimal


class AlertasRespuesta(BaseModel):
    dias_aviso: int
    stock_minimo: list[AlertaStock]
    por_caducar: list[AlertaCaducidad]


class CodigoBarrasEntrada(Entrada):
    codigo: str | None = Field(
        default=None,
        pattern=r"^\d{13}$",
        examples=["2000000000015"],
        description="Si se omite, el servidor genera un EAN-13 interno.",
    )
    regenerar: bool = Field(
        default=False,
        description="Permite reemplazar un código de barras ya asignado.",
    )


class EtiquetaEntrada(Entrada):
    id_productos: list[Annotated[int, Field(gt=0)]] = Field(
        min_length=1, max_length=100
    )
    copias: int = Field(default=1, ge=1, le=50)

    @model_validator(mode="after")
    def _sin_repetidos(self) -> "EtiquetaEntrada":
        if len(self.id_productos) != len(set(self.id_productos)):
            raise ValueError("No repita un producto en la misma solicitud.")
        return self


class EtiquetaRespuesta(BaseModel):
    id_producto: int
    nombre: str
    codigo_barras: str
    precio: Decimal = Field(description="Precio final con IVA incluido.")
    copias: int
