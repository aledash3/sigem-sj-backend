"""Pruebas unitarias aisladas de etiquetas de góndola (sin base de datos)."""

from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

import pytest
from pypdf import PdfReader
from reportlab.graphics.barcode.code128 import Code128
from reportlab.graphics.shapes import Drawing
from reportlab.lib.units import mm

from app.schemas.inventario_schema import EtiquetaRespuesta
from app.services import etiqueta_service

EAN_VALIDO = "2000000000015"


def _etiqueta(
    id_producto: int = 1,
    nombre: str = "Leche entera 1 L",
    codigo_barras: str = EAN_VALIDO,
    precio: str = "1.10",
    copias: int = 1,
) -> EtiquetaRespuesta:
    return EtiquetaRespuesta(
        id_producto=id_producto,
        nombre=nombre,
        codigo_barras=codigo_barras,
        precio=Decimal(precio),
        copias=copias,
    )


# ----------------------------------------------------------------- _ean13_valido


def test_ean13_valido_acepta_codigos_con_digito_verificador_correcto():
    assert etiqueta_service._ean13_valido(EAN_VALIDO) is True
    assert etiqueta_service._ean13_valido("4006381333931") is True


@pytest.mark.parametrize(
    "codigo",
    [
        "",
        "123",
        "20000000000150",
        "20000000000A5",
        "2000000000016",  # dígito verificador incorrecto
        "1234567890123",
        "abcdefghijklm",
    ],
)
def test_ean13_valido_rechaza_longitud_caracteres_o_verificador_invalidos(codigo):
    assert etiqueta_service._ean13_valido(codigo) is False


# ---------------------------------------------------------------- _codigo_barras


def test_codigo_barras_usa_ean13_cuando_el_codigo_es_valido():
    with (
        patch.object(etiqueta_service, "createBarcodeDrawing") as crear_ean,
        patch.object(etiqueta_service.code128, "Code128") as crear_code128,
    ):
        crear_ean.return_value = "dibujo-ean13"
        resultado = etiqueta_service._codigo_barras(EAN_VALIDO)

    assert resultado == "dibujo-ean13"
    crear_ean.assert_called_once_with(
        "EAN13",
        value=EAN_VALIDO,
        barHeight=9 * mm,
        barWidth=0.30 * mm,
        humanReadable=True,
        fontSize=6,
    )
    crear_code128.assert_not_called()


def test_codigo_barras_usa_code128_como_respaldo_de_codigos_externos():
    codigo = "7861234567890"  # trece dígitos, pero no es un EAN-13 válido
    with (
        patch.object(etiqueta_service, "createBarcodeDrawing") as crear_ean,
        patch.object(etiqueta_service.code128, "Code128") as crear_code128,
    ):
        crear_code128.return_value = "dibujo-code128"
        resultado = etiqueta_service._codigo_barras(codigo)

    assert resultado == "dibujo-code128"
    crear_ean.assert_not_called()
    crear_code128.assert_called_once_with(
        codigo,
        barHeight=9 * mm,
        barWidth=0.30 * mm,
        humanReadable=True,
        fontSize=6,
    )


def test_codigo_barras_genera_dibujos_reales_para_ambos_formatos():
    ean = etiqueta_service._codigo_barras(EAN_VALIDO)
    respaldo = etiqueta_service._codigo_barras("7861234567890")

    assert isinstance(ean, Drawing)
    assert isinstance(respaldo, Code128)
    assert respaldo.value == "7861234567890"


# ----------------------------------------------------------------------- _celda


def test_celda_escapa_html_y_muestra_precio_final_con_iva():
    etiqueta = _etiqueta(nombre="Leche <b>1 L</b> & Cía", precio="1.10")

    contenido, codigo = etiqueta_service._celda(etiqueta)

    assert isinstance(codigo, Drawing)
    texto = contenido.text
    assert "Leche &lt;b&gt;1 L&lt;/b&gt; &amp; Cía" in texto
    assert "<b>1 L</b>" not in texto
    assert "$1.10" in texto
    assert "IVA incluido" in texto


# ------------------------------------------------------------------------- pdf


def test_pdf_genera_documento_valido_con_copias_y_codigos():
    etiquetas = [
        _etiqueta(copias=3, nombre="Leche <entera> & Cía"),
        _etiqueta(
            id_producto=2,
            nombre="Pan integral",
            codigo_barras="7861234567890",
            precio="2.50",
            copias=1,
        ),
    ]

    contenido = etiqueta_service.pdf(etiquetas)

    assert contenido.startswith(b"%PDF")
    lector = PdfReader(BytesIO(contenido))
    assert len(lector.pages) >= 1
    texto = "\n".join(pagina.extract_text() for pagina in lector.pages)
    assert "Leche <entera> & Cía" in texto
    assert "Pan integral" in texto
    assert "$1.10" in texto
    assert "$2.50" in texto
    assert "IVA incluido" in texto
    # ReportLab separa visualmente los dígitos del EAN-13 con espacios.
    texto_compacto = "".join(texto.split())
    assert EAN_VALIDO in texto_compacto
    assert "7861234567890" in texto_compacto


def test_pdf_rellena_la_ultima_fila_con_celdas_vacias():
    # Cuatro celdas en una tabla de tres columnas: la segunda fila queda incompleta.
    etiquetas = [_etiqueta(id_producto=1, copias=2), _etiqueta(id_producto=2, copias=2)]

    contenido = etiqueta_service.pdf(etiquetas)

    assert contenido.startswith(b"%PDF")
    lector = PdfReader(BytesIO(contenido))
    texto = "\n".join(pagina.extract_text() for pagina in lector.pages)
    assert texto.count("IVA incluido") == 4
