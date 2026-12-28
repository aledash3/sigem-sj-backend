"""Cálculo de importes de una venta (RF-VEN-02 a 05), sin acceso a la base de datos.

Acuerdo: ``Producto.precio_venta`` es el precio final al público (PVP) con IVA incluido, el
mismo que muestra la etiqueta. Por cada línea:

    bruto     = precio × cantidad                     (redondeado a 2 decimales)
    descuento = bruto × porcentaje de promoción / 100 (redondeado a 2 decimales)
    total     = bruto − descuento
    base      = total / (1 + tarifa IVA / 100)        (redondeado a 2 decimales)
    iva       = total − base

Los totales del comprobante son la suma de las líneas ya redondeadas, así nunca difieren
de lo que se imprime línea por línea.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

CENTAVO = Decimal("0.01")
CERO = Decimal("0.00")
CIEN = Decimal(100)


def redondear(valor: Decimal) -> Decimal:
    return valor.quantize(CENTAVO, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class LineaCalculada:
    id_producto: int
    nombre_producto: str
    cantidad: Decimal
    precio_unitario: Decimal
    costo_unitario: Decimal
    tarifa_iva: Decimal
    id_promocion: int | None
    porcentaje_descuento: Decimal
    descuento: Decimal
    base_imponible: Decimal
    iva: Decimal
    total: Decimal


@dataclass(frozen=True)
class Totales:
    subtotal_iva_0: Decimal
    subtotal_gravado: Decimal
    descuento: Decimal
    iva: Decimal
    total: Decimal


def calcular_linea(
    *,
    id_producto: int,
    nombre_producto: str,
    cantidad: Decimal,
    precio_unitario: Decimal,
    costo_unitario: Decimal,
    tarifa_iva: Decimal,
    porcentaje_descuento: Decimal = CERO,
    id_promocion: int | None = None,
) -> LineaCalculada:
    if cantidad <= 0:
        raise ValueError("La cantidad debe ser mayor que cero.")
    bruto = redondear(precio_unitario * cantidad)
    descuento = redondear(bruto * porcentaje_descuento / CIEN)
    total = bruto - descuento
    base = redondear(total / (1 + tarifa_iva / CIEN))
    return LineaCalculada(
        id_producto=id_producto,
        nombre_producto=nombre_producto,
        cantidad=cantidad,
        precio_unitario=precio_unitario,
        costo_unitario=costo_unitario,
        tarifa_iva=tarifa_iva,
        id_promocion=id_promocion,
        porcentaje_descuento=porcentaje_descuento,
        descuento=descuento,
        base_imponible=base,
        iva=total - base,
        total=total,
    )


def totalizar(lineas: Iterable[LineaCalculada]) -> Totales:
    lineas = list(lineas)
    return Totales(
        subtotal_iva_0=sum((l.base_imponible for l in lineas if l.tarifa_iva == 0), CERO),
        subtotal_gravado=sum((l.base_imponible for l in lineas if l.tarifa_iva > 0), CERO),
        descuento=sum((l.descuento for l in lineas), CERO),
        iva=sum((l.iva for l in lineas), CERO),
        total=sum((l.total for l in lineas), CERO),
    )


def calcular_vuelto(total: Decimal, recibido: Decimal) -> Decimal:
    """RF-VEN-08: el vuelto nunca es negativo; si falta dinero, la venta no se confirma.

    >>> calcular_vuelto(Decimal("13.40"), Decimal("20.00"))
    Decimal('6.60')
    """
    if recibido < total:
        raise ValueError(f"El monto recibido ({recibido}) no cubre el total ({total}).")
    return redondear(recibido - total)
