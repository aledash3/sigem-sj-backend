"""Pruebas unitarias de la lógica de negocio, sin base de datos (RNF-14)."""

from datetime import date
from decimal import Decimal

import pytest

from app.services import identificacion, sri
from app.services.venta_calculo import calcular_linea, calcular_vuelto, redondear, totalizar


def linea(precio, cantidad, tarifa="0", descuento="0", id_producto=1):
    return calcular_linea(id_producto=id_producto, nombre_producto="X", cantidad=Decimal(cantidad),
                          precio_unitario=Decimal(precio), costo_unitario=Decimal(1),
                          tarifa_iva=Decimal(tarifa), porcentaje_descuento=Decimal(descuento))


def test_precio_con_iva_incluido():
    calculada = linea("6.70", "2", "15")
    assert calculada.total == Decimal("13.40")
    assert calculada.base_imponible == Decimal("11.65")
    assert calculada.iva == Decimal("1.75")
    assert calculada.base_imponible + calculada.iva == calculada.total


def test_tarifa_cero_no_genera_iva():
    calculada = linea("10.00", "3")
    assert (calculada.total, calculada.base_imponible, calculada.iva) == (Decimal("30.00"), Decimal("30.00"), 0)


def test_descuento_y_cantidades_con_decimales():
    calculada = linea("2.99", "1.250", "15", "10")
    assert calculada.descuento == Decimal("0.37")  # 3.7375 → 3.74 bruto; 10 % = 0.374 → 0.37
    assert calculada.total == Decimal("3.37")


def test_totales_separan_bases_por_tarifa():
    totales = totalizar([linea("6.70", "2", "15"), linea("1.10", "1", id_producto=2)])
    assert totales.subtotal_gravado == Decimal("11.65")
    assert totales.subtotal_iva_0 == Decimal("1.10")
    assert totales.iva == Decimal("1.75")
    assert totales.total == Decimal("14.50")


def test_cantidad_invalida():
    with pytest.raises(ValueError):
        linea("1", "0")


def test_vuelto():
    assert calcular_vuelto(Decimal("13.40"), Decimal(20)) == Decimal("6.60")
    assert calcular_vuelto(Decimal(5), Decimal(5)) == 0
    with pytest.raises(ValueError):
        calcular_vuelto(Decimal("13.40"), Decimal("13.39"))


def test_redondeo_mitad_hacia_arriba():
    assert redondear(Decimal("0.125")) == Decimal("0.13")
    assert redondear(Decimal("0.124")) == Decimal("0.12")


def test_digito_verificador_modulo11():
    assert sri.digito_modulo11("41261533") == "6"  # ejemplo de la ficha técnica del SRI
    assert sri.digito_modulo11("0") == "0"  # 11 se convierte en 0


def test_clave_de_acceso():
    clave = sri.clave_acceso(date(2026, 12, 12), "1790012345001", "1", "001", "001", 7, "12345678")
    assert len(clave) == 49 and clave.startswith("1212202601")
    assert clave[39:47] == "12345678" and clave[-1] == sri.digito_modulo11(clave[:48])
    with pytest.raises(ValueError):
        sri.clave_acceso(date(2026, 12, 12), "123", "1", "001", "001", 7)


@pytest.mark.parametrize("identificacion, tipo", [("1712345678", "05"), ("1790012345001", "04"),
                                                  ("9999999999999", "07"), ("AB12345", "06")])
def test_tipo_identificacion(identificacion, tipo):
    assert sri.tipo_identificacion(identificacion) == tipo


@pytest.mark.parametrize("numero, valido", [
    ("1710034065", True), ("0926687856", True), ("3050000006", False), ("1712345678", False),
    ("2510034065", False), ("1760034065", False), ("171003406", False),
])
def test_cedula(numero, valido):
    assert identificacion.cedula_valida(numero) is valido


@pytest.mark.parametrize("numero, valido", [
    ("1710034065001", True), ("1790012345001", True), ("1760001550001", True),
    ("1710034065000", False), ("1790012345000", False), ("1760001550000", False),
    ("1770012345001", False), ("1712345678001", False),
])
def test_ruc(numero, valido):
    assert identificacion.ruc_valido(numero) is valido


def test_validar_identificacion_mensaje():
    with pytest.raises(ValueError, match="cédula de 10 dígitos o un RUC de 13"):
        identificacion.validar_identificacion("123")
