"""Alertas, lotes y kardex de inventario."""

from datetime import timedelta
from decimal import Decimal

import pytest

from app.services import inventario_service
from app.services.errores import ErrorNegocio
from tests.unit.inventario.helpers import HOY, lote, producto


def test_alertas_combina_stock_minimo_y_caducidad(sesion, hoy, productos, lotes, parametros):
    producto_bajo = producto(
        id_producto=1, nombre="Leche", stock_actual=Decimal(2), stock_minimo=Decimal(5)
    )
    producto_ok = producto(
        id_producto=2, nombre="Pan", stock_actual=Decimal(7), stock_minimo=Decimal(5)
    )
    lote_hoy = lote(
        9,
        1,
        disponible="4",
        codigo="L-9",
        fecha_caducidad=HOY + timedelta(days=3),
        producto=producto_bajo,
    )
    lote_vencido = lote(
        10,
        1,
        disponible="1",
        codigo=None,
        fecha_caducidad=HOY - timedelta(days=2),
        producto=producto_bajo,
    )
    parametros.valor.return_value = "7"
    productos.bajo_minimo.return_value = [producto_bajo, producto_ok]
    lotes.por_vencer.return_value = [lote_hoy, lote_vencido]

    resultado = inventario_service.alertas(sesion)

    parametros.valor.assert_called_once_with(sesion, "dias_aviso_caducidad", "7")
    productos.bajo_minimo.assert_called_once_with(sesion)
    lotes.por_vencer.assert_called_once_with(sesion, HOY + timedelta(days=7))
    assert resultado.dias_aviso == 7
    assert len(resultado.stock_minimo) == 2
    assert resultado.stock_minimo[0].producto.id == 1
    assert resultado.stock_minimo[0].stock_actual == Decimal(2)
    assert resultado.stock_minimo[0].stock_minimo == Decimal(5)
    assert resultado.stock_minimo[0].faltante == Decimal(3)
    assert resultado.stock_minimo[1].faltante == Decimal(0)
    assert len(resultado.por_caducar) == 2
    primera = resultado.por_caducar[0]
    assert primera.id_lote == 9
    assert primera.codigo_lote == "L-9"
    assert primera.fecha_caducidad == HOY + timedelta(days=3)
    assert primera.dias_restantes == 3
    assert primera.cantidad_disponible == Decimal(4)
    segunda = resultado.por_caducar[1]
    assert segunda.id_lote == 10
    assert segunda.codigo_lote is None
    assert segunda.dias_restantes == -2


def test_listar_lotes_delega(sesion, lotes):
    lotes.listar.return_value = ["lote"]
    assert inventario_service.listar_lotes(sesion, 1, True, HOY) == ["lote"]
    lotes.listar.assert_called_once_with(sesion, 1, True, HOY)


def test_kardex_rango_invalido(sesion, movimientos):
    with pytest.raises(ErrorNegocio, match="fecha inicial debe ser anterior o igual"):
        inventario_service.kardex(
            sesion, 1, HOY, HOY - timedelta(days=1), "ENTRADA", 50
        )
    movimientos.listar.assert_not_called()


def test_kardex_delega(sesion, movimientos):
    movimientos.listar.return_value = ["movimiento"]
    resultado = inventario_service.kardex(sesion, 1, HOY, HOY, "ENTRADA", 50)
    assert resultado == ["movimiento"]
    movimientos.listar.assert_called_once_with(sesion, 1, HOY, HOY, "ENTRADA", 50)
