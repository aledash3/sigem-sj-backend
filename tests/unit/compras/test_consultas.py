"""Consulta de facturas por identificador y rango de fechas."""

from datetime import date

import pytest

from app.services import compra_service
from app.services.errores import ErrorNegocio, NoEncontrado
from tests.unit.compras.helpers import (
    compra,
)


def test_obtener_compra(sesion, compras):
    compra_actual = compra()
    compras.buscar_por_id.return_value = compra_actual

    assert compra_service.obtener(sesion, 9) is compra_actual
    compras.buscar_por_id.assert_called_once_with(sesion, 9)


def test_obtener_compra_inexistente(sesion, compras):
    compras.buscar_por_id.return_value = None
    with pytest.raises(NoEncontrado, match="factura de compra no existe"):
        compra_service.obtener(sesion, 99)


def test_buscar_compras(sesion, compras):
    compras.buscar.return_value = ["compra"]
    resultado = compra_service.buscar(
        sesion, 1, date(2026, 12, 1), date(2026, 12, 31), "PENDIENTE"
    )

    assert resultado == ["compra"]
    compras.buscar.assert_called_once_with(
        sesion, 1, date(2026, 12, 1), date(2026, 12, 31), "PENDIENTE"
    )


def test_buscar_compras_mismo_dia(sesion, compras):
    compras.buscar.return_value = ["compra"]
    dia = date(2026, 12, 10)

    resultado = compra_service.buscar(sesion, 1, dia, dia, "PENDIENTE")

    assert resultado == ["compra"]
    compras.buscar.assert_called_once_with(sesion, 1, dia, dia, "PENDIENTE")


def test_buscar_compras_rango_invalido(sesion, compras):
    with pytest.raises(ErrorNegocio, match="fecha inicial debe ser anterior o igual"):
        compra_service.buscar(
            sesion, None, date(2026, 12, 31), date(2026, 12, 1), None
        )

    compras.buscar.assert_not_called()
