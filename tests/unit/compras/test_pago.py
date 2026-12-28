"""Pago de facturas de compra."""

from datetime import UTC

import pytest

from app.services import compra_service
from app.services.errores import Conflicto, NoEncontrado
from tests.unit.compras.helpers import ACTOR, MOMENTO, compra


def test_pagar_factura(sesion, compras, bitacora, reloj):
    compra_actual = compra()
    compras.buscar_por_id.return_value = compra_actual

    resultado = compra_service.pagar(sesion, 9, ACTOR)

    assert resultado is compra_actual
    assert compra_actual.estado_pago == "PAGADA"
    assert compra_actual.fecha_pago == MOMENTO
    compras.buscar_por_id.assert_called_once_with(sesion, 9, bloquear=True)
    reloj.now.assert_called_once_with(UTC)
    sesion.flush.assert_called_once_with()
    bitacora.registrar.assert_called_once_with(
        sesion,
        5,
        "compra_proveedor",
        "PAGAR",
        {"estado_pago": "PENDIENTE"},
        {"estado_pago": "PAGADA"},
    )
    sesion.commit.assert_called_once_with()
    sesion.refresh.assert_called_once_with(compra_actual)
    sesion.rollback.assert_not_called()


def test_pagar_factura_ya_pagada(sesion, compras, bitacora, reloj):
    compra_actual = compra(estado_pago="PAGADA")
    compras.buscar_por_id.return_value = compra_actual

    with pytest.raises(Conflicto, match="factura ya está pagada"):
        compra_service.pagar(sesion, 9, ACTOR)

    assert compra_actual.estado_pago == "PAGADA"
    compras.buscar_por_id.assert_called_once_with(sesion, 9, bloquear=True)
    reloj.now.assert_not_called()
    sesion.flush.assert_not_called()
    bitacora.registrar.assert_not_called()
    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()


def test_pagar_factura_inexistente(sesion, compras, bitacora, reloj):
    compras.buscar_por_id.return_value = None

    with pytest.raises(NoEncontrado, match="factura de compra no existe"):
        compra_service.pagar(sesion, 99, ACTOR)

    compras.buscar_por_id.assert_called_once_with(sesion, 99, bloquear=True)
    reloj.now.assert_not_called()
    sesion.flush.assert_not_called()
    bitacora.registrar.assert_not_called()
    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()
