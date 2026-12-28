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
    """Redondea a centavos con la regla comercial (la mitad sube).

    >>> redondear(Decimal("0.125"))
    Decimal('0.13')
    >>> redondear(Decimal("0.124"))
    Decimal('0.12')
    """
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
    """Calcula una línea con el precio de venta (PVP) que ya incluye IVA.

    Dos quesos de $6,70 con IVA 15 %: se cobran $13,40, de los cuales $1,75 son IVA.

    >>> linea = calcular_linea(id_producto=1, nombre_producto="Queso", cantidad=Decimal("2"),
    ...                        precio_unitario=Decimal("6.70"), costo_unitario=Decimal("4.00"),
    ...                        tarifa_iva=Decimal("15"))
    >>> linea.total, linea.base_imponible, linea.iva
    (Decimal('13.40'), Decimal('11.65'), Decimal('1.75'))

    Con una promoción del 10 % el descuento se aplica antes de separar el IVA:

    >>> linea = calcular_linea(id_producto=1, nombre_producto="Queso", cantidad=Decimal("2"),
    ...                        precio_unitario=Decimal("6.70"), costo_unitario=Decimal("4.00"),
    ...                        tarifa_iva=Decimal("15"), porcentaje_descuento=Decimal("10"))
    >>> linea.descuento, linea.total
    (Decimal('1.34'), Decimal('12.06'))
    """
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
    """Suma las líneas ya redondeadas y separa la base con IVA 0 % de la gravada.

    >>> def nueva(precio, tarifa):
    ...     return calcular_linea(id_producto=1, nombre_producto="X", cantidad=Decimal("1"),
    ...                           precio_unitario=Decimal(precio), costo_unitario=Decimal("0"),
    ...                           tarifa_iva=Decimal(tarifa))
    >>> totales = totalizar([nueva("6.70", "15"), nueva("1.10", "0")])
    >>> totales.subtotal_iva_0, totales.subtotal_gravado, totales.iva, totales.total
    (Decimal('1.10'), Decimal('5.83'), Decimal('0.87'), Decimal('7.80'))
    """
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
    >>> calcular_vuelto(Decimal("13.40"), Decimal("10.00"))
    Traceback (most recent call last):
        ...
    ValueError: El monto recibido (10.00) no cubre el total (13.40).
    """
    if recibido < total:
        raise ValueError(f"El monto recibido ({recibido}) no cubre el total ({total}).")
    return redondear(recibido - total)
