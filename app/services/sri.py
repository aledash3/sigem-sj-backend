"""Factura electrónica del SRI (RF-VEN-10 y 11): clave de acceso, XML y envío.

Alcance de esta versión:
- La clave de acceso de 49 dígitos y su dígito verificador (módulo 11) siguen la ficha técnica
  del SRI.
- El XML sigue la estructura de la factura 1.1.0, pero todavía no se valida contra el XSD
  oficial ni se firma (XAdES-BES). Ambas cosas se hacen en certificación.
- ``enviar`` simula la autorización. Para conectarse al SRI hay que reemplazar esa función por el
  cliente SOAP de recepción y autorización, sin cambiar a quién la llama.
"""

import random
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from app.models.venta import EFECTIVO, Venta, ahora_ecuador

CODIGO_FACTURA = "01"
EMISION_NORMAL = "1"
# Código de porcentaje de IVA de la ficha técnica del SRI (tabla 17).
CODIGO_PORCENTAJE_IVA = {Decimal(0): "0", Decimal(12): "2", Decimal(14): "3",
                         Decimal(15): "4", Decimal(5): "5"}
# Formas de pago (tabla 24): 01 sin utilización del sistema financiero, 20 otros con utilización.
FORMA_PAGO = {EFECTIVO: "01"}
FORMA_PAGO_POR_DEFECTO = "20"
CONSUMIDOR_FINAL = "9999999999999"


class SinConexionSRI(Exception):
    """El SRI no respondió. El comprobante queda PENDIENTE para reintentar con la misma clave."""


@dataclass(frozen=True)
class ResultadoSRI:
    autorizado: bool
    numero_autorizacion: str | None
    fecha_autorizacion: datetime | None
    mensaje: str | None
    simulado: bool


@dataclass(frozen=True)
class Emisor:
    ruc: str
    razon_social: str
    direccion: str
    establecimiento: str
    punto_emision: str
    ambiente: str  # 1 pruebas, 2 producción


@dataclass(frozen=True)
class Comprador:
    identificacion: str
    razon_social: str
    correo: str | None = None


def tipo_identificacion(identificacion: str) -> str:
    """04 RUC, 05 cédula, 07 consumidor final, 06 pasaporte (tabla 6 de la ficha técnica).

    >>> [tipo_identificacion(x) for x in ("1790012345001", "1710034065", "9999999999999", "AB123")]
    ['04', '05', '07', '06']
    """
    if identificacion == CONSUMIDOR_FINAL:
        return "07"
    if identificacion.isdigit() and len(identificacion) == 13:
        return "04"
    if identificacion.isdigit() and len(identificacion) == 10:
        return "05"
    return "06"


def digito_modulo11(numero: str) -> str:
    """Dígito verificador de la clave de acceso: pesos 2 a 7 de derecha a izquierda.

    Ejemplo de la ficha técnica del SRI; si el resultado es 11 se usa 0 y si es 10, 1:

    >>> digito_modulo11("41261533")
    '6'
    >>> digito_modulo11("0")
    '0'
    """
    suma = sum(int(cifra) * (2 + i % 6) for i, cifra in enumerate(reversed(numero)))
    digito = 11 - suma % 11
    return {11: "0", 10: "1"}.get(digito, str(digito))


def clave_acceso(fecha: date, ruc: str, ambiente: str, establecimiento: str, punto_emision: str,
                 secuencial: int, codigo_numerico: str | None = None) -> str:
    """Clave de acceso de 49 dígitos: fecha, tipo, RUC, ambiente, serie, secuencial, código,
    tipo de emisión y dígito verificador.

    >>> clave = clave_acceso(date(2026, 12, 12), "1790012345001", "1", "001", "001", 7, "12345678")
    >>> len(clave), clave[:10], clave[24:39], clave[-1] == digito_modulo11(clave[:48])
    (49, '1212202601', '001001000000007', True)
    """
    codigo_numerico = codigo_numerico or f"{random.randint(0, 99_999_999):08d}"
    base = (f"{fecha:%d%m%Y}{CODIGO_FACTURA}{ruc}{ambiente}{establecimiento}{punto_emision}"
            f"{secuencial:09d}{codigo_numerico}{EMISION_NORMAL}")
    if len(base) != 48 or not base.isdigit():
        raise ValueError("Datos inválidos para la clave de acceso: revise el RUC y la numeración.")
    return base + digito_modulo11(base)


def _texto(padre: ET.Element, etiqueta: str, valor: object) -> ET.Element:
    elemento = ET.SubElement(padre, etiqueta)
    elemento.text = str(valor)
    return elemento


def _codigo_iva(tarifa: Decimal) -> str:
    return CODIGO_PORCENTAJE_IVA.get(tarifa.normalize() if tarifa else Decimal(0), "4")


def generar_xml_factura(venta: Venta, emisor: Emisor, comprador: Comprador, clave: str, secuencial: int) -> str:
    raiz = ET.Element("factura", id="comprobante", version="1.1.0")

    trib = ET.SubElement(raiz, "infoTributaria")
    for etiqueta, valor in (("ambiente", emisor.ambiente), ("tipoEmision", EMISION_NORMAL),
                            ("razonSocial", emisor.razon_social), ("ruc", emisor.ruc),
                            ("claveAcceso", clave), ("codDoc", CODIGO_FACTURA),
                            ("estab", emisor.establecimiento), ("ptoEmi", emisor.punto_emision),
                            ("secuencial", f"{secuencial:09d}"), ("dirMatriz", emisor.direccion)):
        _texto(trib, etiqueta, valor)

    info = ET.SubElement(raiz, "infoFactura")
    _texto(info, "fechaEmision", f"{venta.fecha_hora:%d/%m/%Y}")
    _texto(info, "tipoIdentificacionComprador", tipo_identificacion(comprador.identificacion))
    _texto(info, "razonSocialComprador", comprador.razon_social)
    _texto(info, "identificacionComprador", comprador.identificacion)
    _texto(info, "totalSinImpuestos", venta.subtotal_iva_0 + venta.subtotal_gravado)
    _texto(info, "totalDescuento", venta.descuento)

    impuestos: dict[Decimal, list[Decimal]] = {}
    for detalle in venta.detalles:
        acumulado = impuestos.setdefault(Decimal(detalle.tarifa_iva), [Decimal(0), Decimal(0)])
        acumulado[0] += detalle.base_imponible
        acumulado[1] += detalle.iva
    totales = ET.SubElement(info, "totalConImpuestos")
    for tarifa, (base, valor) in sorted(impuestos.items()):
        impuesto = ET.SubElement(totales, "totalImpuesto")
        _texto(impuesto, "codigo", "2")
        _texto(impuesto, "codigoPorcentaje", _codigo_iva(tarifa))
        _texto(impuesto, "baseImponible", base)
        _texto(impuesto, "valor", valor)
    _texto(info, "propina", "0.00")
    _texto(info, "importeTotal", venta.total)
    _texto(info, "moneda", "DOLAR")
    pago = ET.SubElement(ET.SubElement(info, "pagos"), "pago")
    _texto(pago, "formaPago", FORMA_PAGO.get(venta.medio_pago, FORMA_PAGO_POR_DEFECTO))
    _texto(pago, "total", venta.total)

    detalles = ET.SubElement(raiz, "detalles")
    for detalle in venta.detalles:
        nodo = ET.SubElement(detalles, "detalle")
        sin_iva = detalle.base_imponible + detalle.descuento
        _texto(nodo, "codigoPrincipal", detalle.id_producto)
        _texto(nodo, "descripcion", detalle.nombre_producto)
        _texto(nodo, "cantidad", detalle.cantidad)
        _texto(nodo, "precioUnitario", (sin_iva / Decimal(detalle.cantidad)).quantize(Decimal("0.000001")))
        _texto(nodo, "descuento", detalle.descuento)
        _texto(nodo, "precioTotalSinImpuesto", detalle.base_imponible)
        impuesto = ET.SubElement(ET.SubElement(nodo, "impuestos"), "impuesto")
        _texto(impuesto, "codigo", "2")
        _texto(impuesto, "codigoPorcentaje", _codigo_iva(Decimal(detalle.tarifa_iva)))
        _texto(impuesto, "tarifa", detalle.tarifa_iva)
        _texto(impuesto, "baseImponible", detalle.base_imponible)
        _texto(impuesto, "valor", detalle.iva)

    if comprador.correo:
        adicional = ET.SubElement(raiz, "infoAdicional")
        ET.SubElement(adicional, "campoAdicional", nombre="Email").text = comprador.correo

    return '<?xml version="1.0" encoding="UTF-8"?>' + ET.tostring(raiz, encoding="unicode")


def enviar(clave: str, xml: str) -> ResultadoSRI:
    """SIMULACIÓN: autoriza siempre. Reemplazar por el cliente SOAP del SRI en certificación.

    Debe lanzar ``SinConexionSRI`` si el servicio no responde.
    """
    return ResultadoSRI(autorizado=True, numero_autorizacion=clave, fecha_autorizacion=ahora_ecuador(),
                        mensaje="Autorización simulada", simulado=True)
