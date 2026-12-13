"""Etiquetas de góndola: nombre, precio final con IVA y código de barras (RF-INV-08)."""

from html import escape
from io import BytesIO

from reportlab.graphics.barcode import code128, createBarcodeDrawing
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle

from app.schemas.inventario_schema import EtiquetaRespuesta

COLUMNAS = 3
FUENTE = ParagraphStyle(
    "etiqueta",
    fontName="Helvetica",
    fontSize=8,
    leading=10,
    alignment=TA_CENTER,
    textColor=colors.HexColor("#14324B"),
)


def _ean13_valido(codigo: str) -> bool:
    """El código de barras externo solo se valida como 13 dígitos; no siempre es EAN-13."""
    if len(codigo) != 13 or not codigo.isdigit():
        return False
    suma = sum(
        int(digito) * (1 if posicion % 2 == 0 else 3)
        for posicion, digito in enumerate(codigo[:12])
    )
    return (10 - suma % 10) % 10 == int(codigo[12])


def _codigo_barras(codigo: str):
    """EAN-13 escaneable cuando es válido; Code128 como respaldo para códigos externos."""
    if _ean13_valido(codigo):
        return createBarcodeDrawing(
            "EAN13",
            value=codigo,
            barHeight=9 * mm,
            barWidth=0.30 * mm,
            humanReadable=True,
            fontSize=6,
        )
    return code128.Code128(
        codigo,
        barHeight=9 * mm,
        barWidth=0.30 * mm,
        humanReadable=True,
        fontSize=6,
    )


def _celda(etiqueta: EtiquetaRespuesta) -> list:
    contenido = (
        f"<b>{escape(etiqueta.nombre)}</b><br/>"
        f'<font size="14" color="#006D63"><b>${etiqueta.precio:.2f}</b></font><br/>'
        f'<font size="6">IVA incluido</font>'
    )
    return [Paragraph(contenido, FUENTE), _codigo_barras(etiqueta.codigo_barras)]


def pdf(etiquetas: list[EtiquetaRespuesta]) -> bytes:
    salida = BytesIO()
    documento = SimpleDocTemplate(
        salida,
        pagesize=A4,
        title="Etiquetas de productos",
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
    )
    celdas = [
        _celda(etiqueta)
        for etiqueta in etiquetas
        for _ in range(etiqueta.copias)
    ]
    filas = [
        celdas[inicio : inicio + COLUMNAS]
        for inicio in range(0, len(celdas), COLUMNAS)
    ]
    for fila in filas:
        fila.extend([""] * (COLUMNAS - len(fila)))
    tabla = Table(filas, colWidths=[documento.width / COLUMNAS] * COLUMNAS,
                  rowHeights=[36 * mm] * len(filas))
    tabla.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.6, colors.HexColor("#14324B")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    documento.build([tabla])
    return salida.getvalue()
