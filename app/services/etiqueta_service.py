"""Etiquetas de góndola: nombre, precio final con IVA y código de barras (RF-INV-06)."""

from html import escape
from io import BytesIO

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


def _celda(etiqueta: EtiquetaRespuesta) -> Paragraph:
    contenido = (
        f"<b>{escape(etiqueta.nombre)}</b><br/>"
        f'<font size="14" color="#006D63"><b>${etiqueta.precio:.2f}</b></font><br/>'
        f'<font size="6">IVA incluido</font><br/>'
        f'<font name="Courier">{escape(etiqueta.codigo_barras)}</font>'
    )
    return Paragraph(contenido, FUENTE)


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
                  rowHeights=[24 * mm] * len(filas))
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
