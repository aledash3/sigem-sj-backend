from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.categoria_schema import CategoriaRespuesta

Dinero = {"ge": 0, "max_digits": 12, "decimal_places": 2}
Cantidad = {"ge": 0, "max_digits": 12, "decimal_places": 3}
Tarifa = {"ge": 0, "le": 100, "max_digits": 5, "decimal_places": 2}


class Entrada(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class ProductoEntrada(Entrada):
    codigo_interno: str = Field(min_length=1, max_length=30, examples=["P01"])
    codigo_barras: str | None = Field(default=None, min_length=1, max_length=30, examples=["7861234567890"])
    nombre: str = Field(min_length=1, max_length=120, examples=["Leche"])
    id_categoria: int = Field(examples=[1])
    costo_unitario: Decimal = Field(default=Decimal("0"), examples=["0.80"], **Dinero)
    precio_venta: Decimal = Field(examples=["1.10"], **Dinero)
    unidad_medida: str = Field(min_length=1, max_length=20, examples=["unidad"])
    tarifa_iva: Decimal | None = Field(
        default=None, examples=[None], **Tarifa,
        description="Si se omite, el producto hereda el IVA configurado en su categoría (RF-CF-05).",
    )
    stock_minimo: Decimal = Field(default=Decimal("0"), examples=[5], **Cantidad)
    es_perecible: bool = Field(default=False, examples=[True])


class ProductoCambios(Entrada):
    """El precio se cambia en PATCH /api/productos/{id}/precio para dejarlo en la bitácora.

    Los campos se pueden omitir, pero solo codigo_barras admite null: los demás son obligatorios
    en la tabla y un null responde 422.
    """

    codigo_barras: str | None = Field(default=None, min_length=1, max_length=30)
    nombre: str = Field(default=None, min_length=1, max_length=120)
    id_categoria: int = None
    costo_unitario: Decimal = Field(default=None, **Dinero)
    unidad_medida: str = Field(default=None, min_length=1, max_length=20)
    tarifa_iva: Decimal = Field(default=None, **Tarifa)
    stock_minimo: Decimal = Field(default=None, **Cantidad)
    es_perecible: bool = None


class PrecioEntrada(Entrada):
    precio_venta: Decimal = Field(examples=["1.25"], **Dinero)


class ProductoRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    codigo_interno: str
    codigo_barras: str | None
    nombre: str
    categoria: CategoriaRespuesta
    costo_unitario: Decimal
    precio_venta: Decimal
    unidad_medida: str
    tarifa_iva: Decimal
    stock_actual: Decimal
    stock_minimo: Decimal
    es_perecible: bool
    activo: bool
