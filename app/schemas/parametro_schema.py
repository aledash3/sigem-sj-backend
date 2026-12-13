from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator


def _entero(minimo: int, maximo: int) -> Callable[[str], str]:
    def validar(valor: str) -> str:
        if not valor.isdigit() or not minimo <= int(valor) <= maximo:
            raise ValueError(f"debe ser un número entero entre {minimo} y {maximo}")
        return str(int(valor))
    return validar


def _digitos(cantidad: int) -> Callable[[str], str]:
    def validar(valor: str) -> str:
        if not (valor.isdigit() and len(valor) == cantidad):
            raise ValueError(f"debe tener exactamente {cantidad} dígitos")
        return valor
    return validar


def _texto(minimo: int, maximo: int) -> Callable[[str], str]:
    def validar(valor: str) -> str:
        if not minimo <= len(valor) <= maximo:
            raise ValueError(f"debe tener entre {minimo} y {maximo} caracteres")
        return valor
    return validar


@dataclass(frozen=True)
class DefinicionParametro:
    descripcion: str
    validar: Callable[[str], str]


# RF-CF-07: claves admitidas, con su tipo y rango. Un módulo que necesite un parámetro nuevo lo
# añade aquí; así nadie guarda "treinta" como días de mora ni días de caducidad negativos.
CATALOGO_PARAMETROS: dict[str, DefinicionParametro] = {
    # Datos del negocio
    "razon_social": DefinicionParametro("Razón social del negocio", _texto(3, 150)),
    "nombre_comercial": DefinicionParametro("Nombre comercial", _texto(3, 150)),
    "ruc": DefinicionParametro("RUC del negocio (13 dígitos)", _digitos(13)),
    "direccion": DefinicionParametro("Dirección del establecimiento", _texto(5, 255)),
    # Numeración de comprobantes (formato SRI 001-001-000000001)
    "establecimiento": DefinicionParametro("Código de establecimiento SRI (3 dígitos)", _digitos(3)),
    "punto_emision": DefinicionParametro("Punto de emisión SRI (3 dígitos)", _digitos(3)),
    "secuencial_factura": DefinicionParametro("Siguiente número de factura", _entero(1, 999_999_999)),
    "ambiente_sri": DefinicionParametro("Ambiente del SRI: 1 pruebas, 2 producción", _entero(1, 2)),
    # Umbrales
    "dias_aviso_caducidad": DefinicionParametro("Días de aviso antes de la caducidad (inicial 7)", _entero(1, 365)),
    "dias_mora": DefinicionParametro("Días para considerar un fiado en mora (inicial 30)", _entero(1, 365)),
    "compras_cliente_frecuente": DefinicionParametro(
        "Compras para considerar frecuente a un cliente (inicial 8)", _entero(1, 1000)),
    "dias_cliente_frecuente": DefinicionParametro(
        "Ventana en días para contar las compras frecuentes (inicial 30)", _entero(1, 365)),
    "dias_sin_movimiento": DefinicionParametro(
        "Días sin ventas para reportar un producto sin movimiento", _entero(1, 365)),
}

_CLAVES_DOCUMENTADAS = "; ".join(f"`{clave}`: {d.descripcion}" for clave, d in CATALOGO_PARAMETROS.items())


class ParametroEntrada(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    clave: str = Field(description=f"Claves admitidas — {_CLAVES_DOCUMENTADAS}")
    valor: str = Field(min_length=1, max_length=255)
    descripcion: str | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def _validar_tipo_y_rango(self) -> "ParametroEntrada":
        definicion = CATALOGO_PARAMETROS.get(self.clave)
        if definicion is None:
            raise ValueError(f"{self.clave}: parámetro no reconocido")
        try:
            self.valor = definicion.validar(self.valor)
        except ValueError as error:
            raise ValueError(f"{self.clave}: {error}") from None
        if self.descripcion is None:
            self.descripcion = definicion.descripcion
        return self


class ParametrosEntrada(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parametros: list[ParametroEntrada] = Field(
        min_length=1,
        examples=[[
            {"clave": "razon_social", "valor": "Minimarket San José"},
            {"clave": "ruc", "valor": "1790000000001"},
            {"clave": "direccion", "valor": "Conocoto, Quito"},
            {"clave": "establecimiento", "valor": "001"},
            {"clave": "punto_emision", "valor": "001"},
            {"clave": "secuencial_factura", "valor": "1"},
            {"clave": "dias_aviso_caducidad", "valor": "7"},
            {"clave": "dias_mora", "valor": "30"},
            {"clave": "compras_cliente_frecuente", "valor": "8"},
            {"clave": "dias_cliente_frecuente", "valor": "30"},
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
