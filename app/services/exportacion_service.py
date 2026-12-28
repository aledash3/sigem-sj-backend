"""Los archivos se generan en memoria a partir de la misma consulta que recibe la API."""

from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle

from app.schemas.reporte_schema import Reporte

AZUL = "14324B"
VERDE = "006D63"
CLARO = "EBF4F4"


def _etiqueta(clave):
    return clave.replace("_", " ").capitalize().replace("Iva", "IVA")


def _tablas(reporte):
    yield "Resumen", [{"indicador": _etiqueta(k), "valor": v} for k, v in reporte.totales.items()]
    yield from reporte.secciones.items()


def _escribir_filas(hoja, filas, columnas, cabecera):
    for i, fila in enumerate(filas, cabecera + 1):
        for j, valor in enumerate(fila.values(), 1):
            celda = hoja.cell(i, j, valor)
            if isinstance(valor, str):
                # Un nombre que empiece por '=' debe seguir siendo texto al abrirlo.
                celda.data_type = "s"
                celda.alignment = Alignment(wrap_text=True, vertical="center")
            elif isinstance(valor, Decimal):
                celda.number_format = (
                    "#,##0.00#"
                    if columnas[j - 1] in ("cantidad", "stock", "disponible", "mínimo")
                    or fila.get("indicador") == "Cantidad"
                    else "#,##0.00"
                )
            if (i - cabecera) % 2 == 0:
                celda.fill = PatternFill("solid", fgColor=CLARO)


def excel(reporte: Reporte) -> bytes:
    libro = Workbook()
    libro.remove(libro.active)
    for titulo, filas in _tablas(reporte):
        hoja = libro.create_sheet(titulo)
        hoja.sheet_view.showGridLines = False
        hoja.sheet_properties.pageSetUpPr.fitToPage = True
        hoja.page_setup.orientation = "landscape"
        hoja.page_setup.fitToWidth = 1
        hoja.page_setup.fitToHeight = 0
        columnas = list(filas[0]) if filas else []
        ancho = max(2, len(columnas))
        for indice, texto in enumerate([reporte.titulo, reporte.periodo, *reporte.avisos], 1):
            hoja.merge_cells(start_row=indice, start_column=1, end_row=indice, end_column=ancho)
            celda = hoja.cell(indice, 1, texto)
            celda.font = Font(
                name="Calibri",
                bold=indice == 1,
                size=15 if indice == 1 else 11,
                color="FFFFFF" if indice == 1 else AZUL,
            )
            celda.fill = PatternFill("solid", fgColor=AZUL if indice == 1 else CLARO)
            celda.alignment = Alignment(vertical="center", wrap_text=True)
            hoja.row_dimensions[indice].height = 30
        cabecera = 4 + len(reporte.avisos)
        if not filas:
            hoja.cell(cabecera, 1, "Sin datos disponibles")
        for j, clave in enumerate(columnas, 1):
            celda = hoja.cell(cabecera, j, _etiqueta(clave))
            celda.font = Font(bold=True, color="FFFFFF")
            celda.fill = PatternFill("solid", fgColor=VERDE)
        _escribir_filas(hoja, filas, columnas, cabecera)
        for j in range(1, ancho + 1):
            largo = (
                max((len(str(f[columnas[j - 1]])) for f in filas), default=0)
                if j <= len(columnas)
                else 0
            )
            hoja.column_dimensions[get_column_letter(j)].width = max(
                34 if ancho == 2 else 19, min(largo + 4, 45)
            )
        if filas:
            hoja.auto_filter.ref = f"A{cabecera}:{get_column_letter(ancho)}{hoja.max_row}"
            hoja.freeze_panes = f"A{cabecera + 1}"
            hoja.print_title_rows = f"1:{cabecera}"
    salida = BytesIO()
    libro.save(salida)
    return salida.getvalue()


def pdf(reporte: Reporte) -> bytes:
    salida = BytesIO()
    documento = SimpleDocTemplate(
        salida,
        pagesize=landscape(A4),
        title=reporte.titulo,
        leftMargin=30,
        rightMargin=30,
        topMargin=68,
        bottomMargin=35,
    )
    texto = ParagraphStyle(
        "texto", fontName="Helvetica", fontSize=9, leading=12, textColor=colors.HexColor("#" + AZUL)
    )
    numero = ParagraphStyle("numero", parent=texto, alignment=TA_RIGHT)
    encabezado = ParagraphStyle(
        "cabecera", parent=texto, fontName="Helvetica-Bold", textColor=colors.white
    )
    encabezado_numero = ParagraphStyle("importe", parent=encabezado, alignment=TA_RIGHT)
    seccion = ParagraphStyle(
        "seccion",
        parent=texto,
        fontName="Helvetica-Bold",
        fontSize=12,
        leading=16,
        keepWithNext=True,
        spaceAfter=5,
    )

    def pagina(lienzo, doc):
        ancho, alto = doc.pagesize
        lienzo.setFillColor(colors.HexColor("#" + AZUL))
        lienzo.setFont("Helvetica-Bold", 17)
        lienzo.drawString(36, alto - 33, reporte.titulo)
        lienzo.setFont("Helvetica", 10)
        lienzo.drawString(36, alto - 50, reporte.periodo)
        lienzo.drawRightString(ancho - 36, alto - 33, "SIGEM-SJ   /   MINIMARKET SAN JOSÉ")
        lienzo.drawRightString(ancho - 36, 20, f"Página {doc.page}")

    contenido = [Paragraph(escape(aviso), texto) for aviso in reporte.avisos]
    for titulo, filas in _tablas(reporte):
        contenido.extend([Spacer(1, 10), Paragraph(titulo, seccion)])
        if not filas:
            contenido.append(Paragraph("Sin datos disponibles", texto))
            continue
        cabeceras = [
            Paragraph(_etiqueta(k), encabezado if isinstance(v, str) else encabezado_numero)
            for k, v in filas[0].items()
        ]
        datos = [
            [
                Paragraph(escape(str(v)), texto if isinstance(v, str) else numero)
                for v in fila.values()
            ]
            for fila in filas
        ]
        amplias = {"producto", "cliente", "proveedor", "cajero", "categoría", "cierre"}
        pesos = [1.65 if k in amplias else 1.24 if k == "transferencia" else 1 for k in filas[0]]
        anchos = [(documento.width - 12) * peso / sum(pesos) for peso in pesos]
        tabla = LongTable([cabeceras, *datos], colWidths=anchos, repeatRows=1)
        tabla.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#" + VERDE)),
                    (
                        "ROWBACKGROUNDS",
                        (0, 1),
                        (-1, -1),
                        [colors.whitesmoke, colors.HexColor("#" + CLARO)],
                    ),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        contenido.append(tabla)
    documento.build(contenido, onFirstPage=pagina, onLaterPages=pagina)
    return salida.getvalue()
