"""Pruebas unitarias aisladas para el servicio de exportación a Excel y PDF."""

from decimal import Decimal
from io import BytesIO

from openpyxl import load_workbook
from pypdf import PdfReader

from app.schemas.reporte_schema import Reporte
from app.services import exportacion_service


def _reporte_muestra() -> Reporte:
    return Reporte(
        titulo="Ventas <Mensuales> & Cierres",
        periodo="2026-12-01 a 2026-12-31",
        avisos=["Fuente pendiente: compras & proveedores."],
        totales={"ventas": 2, "iva": Decimal("1.50"), "cantidad": Decimal("3.250")},
        secciones={
            "Productos": [
                {"producto": "=SUMA(A1:A2)", "cantidad": Decimal("3.250"), "total": Decimal("11.50")}
            ],
            "Vacía": [],
        },
    )


def test_etiqueta_y_tablas():
    assert exportacion_service._etiqueta("base_imponible") == "Base imponible"
    assert exportacion_service._etiqueta("iva_cobrado") == "IVA cobrado"

    tablas = list(exportacion_service._tablas(_reporte_muestra()))
    assert [nombre for nombre, _ in tablas] == ["Resumen", "Productos", "Vacía"]
    assert tablas[0][1][1]["indicador"] == "IVA"


def test_exportar_excel_estructura_y_seguridad_formulas():
    contenido = exportacion_service.excel(_reporte_muestra())
    libro = load_workbook(BytesIO(contenido))

    assert libro.sheetnames == ["Resumen", "Productos", "Vacía"]

    hoja_prod = libro["Productos"]
    # Fila 1: título, Fila 2: periodo, Fila 3: aviso, Fila 5: cabeceras, Fila 6: datos
    assert hoja_prod["A1"].value == "Ventas <Mensuales> & Cierres"
    assert hoja_prod["A3"].value == "Fuente pendiente: compras & proveedores."
    assert hoja_prod["A5"].value == "Producto"
    assert hoja_prod["A6"].value == "=SUMA(A1:A2)"
    assert hoja_prod["A6"].data_type == "s"
    assert hoja_prod["B6"].number_format == "#,##0.00#"
    assert hoja_prod["C6"].number_format == "#,##0.00"

    hoja_vacia = libro["Vacía"]
    assert hoja_vacia["A5"].value == "Sin datos disponibles"


def test_exportar_pdf_valido_y_texto_escapado():
    contenido = exportacion_service.pdf(_reporte_muestra())
    assert contenido.startswith(b"%PDF")

    lector = PdfReader(BytesIO(contenido))
    texto = "\n".join(pagina.extract_text() or "" for pagina in lector.pages)

    assert "Ventas <Mensuales> & Cierres" in texto
    assert "Fuente pendiente: compras & proveedores." in texto
    assert "=SUMA(A1:A2)" in texto
    assert "Sin datos disponibles" in texto
    assert "Página 1" in texto
