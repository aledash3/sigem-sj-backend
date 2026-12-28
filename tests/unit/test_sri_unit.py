"""Pruebas unitarias de sri.py y venta_calculo.py, incluidos sus doctest (RF-VEN-10, RNF-14)."""

import doctest
from datetime import date, datetime
from decimal import Decimal
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import pytest

from app.models.venta import ZONA_ECUADOR
from app.services import sri, venta_calculo

EMISOR = sri.Emisor(ruc="1790012345001", razon_social="Minimarket San José", direccion="Quito",
                    establecimiento="001", punto_emision="002", ambiente="1")


@pytest.mark.parametrize("modulo", [venta_calculo, sri], ids=["venta_calculo", "sri"])
def test_doctest_de_las_funciones_puras(modulo):
    resultado = doctest.testmod(modulo, optionflags=doctest.ELLIPSIS)
    assert resultado.attempted > 0, "el módulo debe documentar ejemplos ejecutables"
    assert resultado.failed == 0


# --- Clave de acceso ---------------------------------------------------------------------------

@pytest.mark.parametrize("numero, digito", [("41261533", "6"), ("0", "0"), ("6", "1"), ("10", "8")])
def test_digito_modulo11_incluye_los_casos_especiales(numero, digito):
    # 11 → "0" ("0"); 10 → "1" ("6": 6×2 = 12, 12 % 11 = 1, 11 − 1 = 10);
    # "10": pesos 2 y 3 desde la derecha, 0×2 + 1×3 = 3, 11 − 3 = 8.
    assert sri.digito_modulo11(numero) == digito


def test_clave_de_acceso_aleatoria_es_valida():
    clave = sri.clave_acceso(date(2026, 12, 12), "1790012345001", "2", "001", "002", 123)
    assert len(clave) == 49 and clave.isdigit()
    assert clave[23] == "2" and clave[24:30] == "001002" and clave[30:39] == "000000123"
    assert clave[47] == sri.EMISION_NORMAL and clave[-1] == sri.digito_modulo11(clave[:48])


@pytest.mark.parametrize("ruc, secuencial", [("123", 1), ("17900123450AB", 1), ("1790012345001", 10**9)])
def test_clave_de_acceso_con_datos_invalidos(ruc, secuencial):
    with pytest.raises(ValueError, match="revise el RUC y la numeración"):
        sri.clave_acceso(date(2026, 12, 12), ruc, "1", "001", "001", secuencial, "12345678")


@pytest.mark.parametrize("tarifa, codigo", [("0", "0"), ("12", "2"), ("14", "3"), ("15", "4"), ("15.00", "4"),
                                            ("5", "5"), ("8", "4")])
def test_codigo_de_porcentaje_de_iva(tarifa, codigo):
    assert sri._codigo_iva(Decimal(tarifa)) == codigo


# --- XML de la factura -------------------------------------------------------------------------

def _venta(medio="EFECTIVO"):
    return SimpleNamespace(
        fecha_hora=datetime(2026, 12, 12, 19, 0, tzinfo=ZONA_ECUADOR), medio_pago=medio,
        subtotal_iva_0=Decimal("1.10"), subtotal_gravado=Decimal("10.49"), descuento=Decimal("1.34"),
        total=Decimal("13.16"),
        detalles=[
            SimpleNamespace(id_producto=1, nombre_producto="Queso", cantidad=Decimal("2.000"),
                            tarifa_iva=Decimal("15.00"), base_imponible=Decimal("10.49"),
                            iva=Decimal("1.57"), descuento=Decimal("1.34")),
            SimpleNamespace(id_producto=2, nombre_producto="Pan", cantidad=Decimal("1.000"),
                            tarifa_iva=Decimal("0.00"), base_imponible=Decimal("1.10"),
                            iva=Decimal("0.00"), descuento=Decimal("0.00")),
        ],
    )


def test_xml_de_factura_con_dos_tarifas():
    comprador = sri.Comprador("1710034065", "Ana Pérez", "ana@example.org")
    raiz = ET.fromstring(sri.generar_xml_factura(_venta(), EMISOR, comprador, "9" * 49, 25))

    assert raiz.tag == "factura" and raiz.get("version") == "1.1.0"
    assert raiz.findtext("infoTributaria/secuencial") == "000000025"
    assert raiz.findtext("infoTributaria/ptoEmi") == "002"
    assert raiz.findtext("infoFactura/fechaEmision") == "12/12/2026"
    assert raiz.findtext("infoFactura/totalSinImpuestos") == "11.59"
    assert raiz.findtext("infoFactura/importeTotal") == "13.16"
    impuestos = {i.findtext("codigoPorcentaje"): (i.findtext("baseImponible"), i.findtext("valor"))
                 for i in raiz.findall("infoFactura/totalConImpuestos/totalImpuesto")}
    assert impuestos == {"0": ("1.10", "0.00"), "4": ("10.49", "1.57")}
    assert raiz.findtext("infoFactura/pagos/pago/formaPago") == "01"  # efectivo
    queso = raiz.findall("detalles/detalle")[0]
    # Precio unitario sin IVA y antes del descuento: (10.49 + 1.34) / 2, con 6 decimales.
    assert queso.findtext("precioUnitario") == "5.915000"
    assert queso.findtext("precioTotalSinImpuesto") == "10.49"
    assert raiz.find("infoAdicional/campoAdicional[@nombre='Email']").text == "ana@example.org"


def test_xml_pago_electronico_y_sin_correo():
    comprador = sri.Comprador("1790012345001", "Empresa S.A.")
    raiz = ET.fromstring(sri.generar_xml_factura(_venta("QR"), EMISOR, comprador, "9" * 49, 1))
    assert raiz.findtext("infoFactura/pagos/pago/formaPago") == sri.FORMA_PAGO_POR_DEFECTO
    assert raiz.findtext("infoFactura/tipoIdentificacionComprador") == "04"
    assert raiz.find("infoAdicional") is None


def test_envio_simulado_autoriza_con_la_misma_clave():
    resultado = sri.enviar("1" * 49, "<factura/>")
    assert resultado.autorizado is True and resultado.simulado is True
    assert resultado.numero_autorizacion == "1" * 49
    assert resultado.fecha_autorizacion.tzinfo == ZONA_ECUADOR


@pytest.mark.parametrize("cantidad", ["0", "-1"])
def test_linea_con_cantidad_no_positiva_se_rechaza(cantidad):
    with pytest.raises(ValueError, match="mayor que cero"):
        venta_calculo.calcular_linea(id_producto=1, nombre_producto="X", cantidad=Decimal(cantidad),
                                     precio_unitario=Decimal(1), costo_unitario=Decimal(0),
                                     tarifa_iva=Decimal(0))
