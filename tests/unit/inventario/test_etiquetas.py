"""Etiquetas de góndola y asignación de códigos para impresión."""

from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

import pytest
from pypdf import PdfReader
from reportlab.graphics.barcode.code128 import Code128
from reportlab.graphics.shapes import Drawing
from reportlab.lib.units import mm

from app.schemas.inventario_schema import EtiquetaEntrada, EtiquetaRespuesta
from app.services import etiqueta_service, inventario_service
from app.services.errores import Conflicto, NoEncontrado
from tests.unit.inventario.helpers import ACTOR, por_id, producto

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


def test_ean13_valido():
    assert etiqueta_service._ean13_valido(EAN_VALIDO) is True
    assert etiqueta_service._ean13_valido("4006381333931") is True


@pytest.mark.parametrize(
    "codigo",
    [
        "",
        "123",
        "20000000000150",
        "20000000000A5",
        "2000000000016",
        "1234567890123",
        "abcdefghijklm",
    ],
)
def test_ean13_invalido(codigo):
    assert etiqueta_service._ean13_valido(codigo) is False


def test_codigo_barras_ean13():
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


def test_codigo_barras_code128():
    codigo = "7861234567890"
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


def test_codigo_barras_real():
    ean = etiqueta_service._codigo_barras(EAN_VALIDO)
    respaldo = etiqueta_service._codigo_barras("7861234567890")

    assert isinstance(ean, Drawing)
    assert isinstance(respaldo, Code128)
    assert respaldo.value == "7861234567890"


def test_celda_escapa_html():
    etiqueta = _etiqueta(nombre="Leche <b>1 L</b> & Cía", precio="1.10")

    contenido, codigo = etiqueta_service._celda(etiqueta)

    assert isinstance(codigo, Drawing)
    texto = contenido.text
    assert "Leche &lt;b&gt;1 L&lt;/b&gt; &amp; Cía" in texto
    assert "<b>1 L</b>" not in texto
    assert "$1.10" in texto
    assert "IVA incluido" in texto


def test_pdf_respeta_las_copias():
    etiquetas = [
        _etiqueta(copias=3, nombre="Leche entera 1 L"),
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
    assert texto.count("Leche entera 1 L") == 3
    assert texto.count("Pan integral") == 1
    assert texto.count("$1.10") == 3
    assert texto.count("$2.50") == 1
    assert texto.count("IVA incluido") == 4
    texto_compacto = "".join(texto.split())
    assert EAN_VALIDO in texto_compacto
    assert "7861234567890" in texto_compacto


def test_pdf_rellena_filas():
    etiquetas = [_etiqueta(id_producto=1, copias=2), _etiqueta(id_producto=2, copias=2)]

    contenido = etiqueta_service.pdf(etiquetas)

    assert contenido.startswith(b"%PDF")
    lector = PdfReader(BytesIO(contenido))
    texto = "\n".join(pagina.extract_text() for pagina in lector.pages)
    assert texto.count("IVA incluido") == 4


def test_etiquetas_devuelve_datos_y_asigna_faltante(sesion, productos, bitacora):
    leche = producto(
        id_producto=1,
        nombre="Leche",
        codigo_barras="2000000000015",
        precio_venta=Decimal("1.10"),
    )
    pan = producto(
        id_producto=2,
        nombre="Pan",
        codigo_barras=None,
        precio_venta=Decimal("0.50"),
        codigo_interno="P02",
    )
    productos.buscar_por_id_bloqueado.side_effect = por_id({1: leche, 2: pan})
    productos.buscar_por_codigo_barras.return_value = None
    datos = EtiquetaEntrada(id_productos=[1, 2], copias=3)

    etiquetas = inventario_service.etiquetas(sesion, datos, ACTOR)

    assert len(etiquetas) == 2
    assert etiquetas[0].id_producto == 1
    assert etiquetas[0].nombre == "Leche"
    assert etiquetas[0].codigo_barras == "2000000000015"
    assert etiquetas[0].precio == Decimal("1.10")
    assert etiquetas[0].copias == 3
    generado = inventario_service._generar_ean13(2)
    assert etiquetas[1].id_producto == 2
    assert etiquetas[1].nombre == "Pan"
    assert etiquetas[1].codigo_barras == generado
    assert etiquetas[1].precio == Decimal("0.50")
    assert etiquetas[1].copias == 3
    assert pan.codigo_barras == generado
    assert leche.codigo_barras == "2000000000015"
    productos.buscar_por_codigo_barras.assert_called_once_with(sesion, generado)
    sesion.flush.assert_called_once_with()
    bitacora.registrar.assert_called_once_with(
        sesion,
        5,
        "producto",
        "ASIGNAR_CODIGO_BARRAS",
        {"id": 2, "codigo_barras": None},
        {"id": 2, "codigo_barras": generado},
    )
    sesion.commit.assert_called_once_with()
    sesion.rollback.assert_not_called()


def test_etiquetas_producto_inexistente(sesion, productos):
    productos.buscar_por_id_bloqueado.return_value = None
    with pytest.raises(NoEncontrado, match="producto no existe"):
        inventario_service.etiquetas(
            sesion, EtiquetaEntrada(id_productos=[1], copias=1), ACTOR
        )

    sesion.rollback.assert_called_once_with()
    sesion.commit.assert_not_called()


def test_etiquetas_producto_inactivo(sesion, productos, bitacora):
    productos.buscar_por_id_bloqueado.return_value = producto(activo=False)
    with pytest.raises(Conflicto, match="producto está inactivo"):
        inventario_service.etiquetas(
            sesion, EtiquetaEntrada(id_productos=[1], copias=1), ACTOR
        )

    bitacora.registrar.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.commit.assert_not_called()


def test_etiquetas_codigo_duplicado(sesion, codigo_duplicado, bitacora):
    generado = inventario_service._generar_ean13(7)
    producto_actual = codigo_duplicado(generado)

    with pytest.raises(Conflicto, match="Ya existe un producto con ese código de barras"):
        inventario_service.etiquetas(
            sesion, EtiquetaEntrada(id_productos=[7], copias=2), ACTOR
        )

    assert producto_actual.codigo_barras is None
    bitacora.registrar.assert_not_called()
    sesion.flush.assert_not_called()
    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()


def test_etiquetas_error_integridad(sesion, conflicto_codigo_barras, bitacora):
    with pytest.raises(Conflicto, match="Ya existe un producto con ese código de barras"):
        inventario_service.etiquetas(
            sesion, EtiquetaEntrada(id_productos=[7], copias=2), ACTOR
        )

    bitacora.registrar.assert_called_once()
    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()
