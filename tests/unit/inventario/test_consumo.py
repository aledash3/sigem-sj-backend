"""Consumo de existencias por ventas."""

from decimal import Decimal

import pytest

from app.services import inventario_service
from app.services.errores import Conflicto, ErrorNegocio, NoEncontrado
from tests.unit.inventario.helpers import ACTOR, lote, producto


@pytest.mark.parametrize("cantidad", ["0", "-1"])
def test_consumir_cantidad_invalida(sesion, productos, cantidad):
    with pytest.raises(ErrorNegocio, match="mayor que cero"):
        inventario_service.consumir(sesion, 1, Decimal(cantidad), ACTOR)

    productos.buscar_por_id_bloqueado.assert_not_called()
    sesion.commit.assert_not_called()


def test_consumir_producto_inexistente(sesion, productos):
    productos.buscar_por_id_bloqueado.return_value = None
    with pytest.raises(NoEncontrado, match="producto no existe"):
        inventario_service.consumir(sesion, 99, Decimal(1), ACTOR)


def test_consumir_stock_insuficiente(sesion, productos, lotes):
    productos.buscar_por_id_bloqueado.return_value = producto(stock_actual=Decimal(3))
    with pytest.raises(Conflicto, match="stock insuficiente"):
        inventario_service.consumir(sesion, 1, Decimal(5), ACTOR)

    lotes.disponibles_fefo.assert_not_called()


def test_consumir_un_lote(sesion, productos, lotes, movimientos):
    producto_actual = producto(stock_actual=Decimal(10))
    lote_actual = lote(1, disponible="10", inicial="10")
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    lotes.disponibles_fefo.return_value = [lote_actual]

    movimiento = inventario_service.consumir(
        sesion, 1, Decimal(4), ACTOR, referencia="VENTA-9"
    )

    assert producto_actual.stock_actual == Decimal(6)
    assert lote_actual.cantidad_disponible == Decimal(6)
    assert movimiento.tipo == "SALIDA"
    assert movimiento.cantidad == Decimal(-4)
    assert movimiento.saldo == Decimal(6)
    assert movimiento.id_lote == 1
    assert movimiento.referencia == "VENTA-9"
    assert movimiento.detalle_lotes == [{"id_lote": 1, "cantidad": "4"}]
    movimientos.guardar.assert_called_once_with(sesion, movimiento)
    sesion.commit.assert_not_called()


def test_consumir_varios_lotes(sesion, productos, lotes, movimientos):
    producto_actual = producto(stock_actual=Decimal(12))
    primer_lote = lote(1, disponible="3", inicial="10")
    segundo_lote = lote(2, disponible="9", inicial="10")
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    lotes.disponibles_fefo.return_value = [primer_lote, segundo_lote]

    movimiento = inventario_service.consumir(
        sesion, 1, Decimal(5), ACTOR, referencia="VENTA-10"
    )

    assert producto_actual.stock_actual == Decimal(7)
    assert primer_lote.cantidad_disponible == Decimal(0)
    assert segundo_lote.cantidad_disponible == Decimal(7)
    assert movimiento.id_lote is None
    assert movimiento.cantidad == Decimal(-5)
    assert movimiento.saldo == Decimal(7)
    assert movimiento.detalle_lotes == [
        {"id_lote": 1, "cantidad": "3"},
        {"id_lote": 2, "cantidad": "2"},
    ]
    movimientos.guardar.assert_called_once_with(sesion, movimiento)


def test_consumir_sin_lotes(sesion, productos, lotes, movimientos):
    producto_actual = producto(stock_actual=Decimal(4))
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    lotes.disponibles_fefo.return_value = []

    movimiento = inventario_service.consumir(sesion, 1, Decimal(2), ACTOR)

    assert producto_actual.stock_actual == Decimal(2)
    assert movimiento.id_lote is None
    assert movimiento.detalle_lotes is None
    assert movimiento.referencia is None
    movimientos.guardar.assert_called_once_with(sesion, movimiento)


def test_consumir_todo_el_stock(sesion, productos, lotes, movimientos):
    producto_actual = producto(stock_actual=Decimal(4))
    lote_actual = lote(1, disponible="4", inicial="4")
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    lotes.disponibles_fefo.return_value = [lote_actual]

    movimiento = inventario_service.consumir(sesion, 1, Decimal(4), ACTOR)

    assert producto_actual.stock_actual == Decimal(0)
    assert lote_actual.cantidad_disponible == Decimal(0)
    assert movimiento.tipo == "SALIDA"
    assert movimiento.cantidad == Decimal(-4)
    assert movimiento.saldo == Decimal(0)
    assert movimiento.id_lote == 1
    assert movimiento.detalle_lotes == [{"id_lote": 1, "cantidad": "4"}]
    movimientos.guardar.assert_called_once_with(sesion, movimiento)
