"""Reintegros por movimiento de salida y distribución entre lotes."""

from decimal import Decimal
from unittest.mock import call

import pytest

from app.services import inventario_service
from app.services.errores import ErrorNegocio, NoEncontrado
from tests.unit.inventario.helpers import (
    ACTOR,
    asignar_id_lote,
    lote,
    movimiento,
    por_id,
    producto,
)


def test_reintegrar_por_movimiento_clasifica_lotes(sesion, productos, lotes, movimientos):
    producto_actual = producto(stock_actual=Decimal(10))
    salida = movimiento(
        50,
        1,
        "SALIDA",
        "-5",
        "VENTA-50",
        [
            {"id_lote": 1, "cantidad": "3"},
            {"id_lote": 2, "cantidad": "2"},
            {"id_lote": 3, "cantidad": "1"},
        ],
    )
    primer_lote = lote(1, 1, disponible="7", inicial="10")
    segundo_lote = lote(2, 1, disponible="8", inicial="10")
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    movimientos.buscar_por_id.return_value = salida
    movimientos.total_reintegrado.return_value = Decimal(0)
    lotes.buscar_por_id.side_effect = por_id({1: primer_lote, 2: segundo_lote})

    movimiento_creado = inventario_service.reintegrar(
        sesion, 1, Decimal(4), ACTOR, id_movimiento=50
    )

    movimientos.buscar_por_id.assert_called_once_with(sesion, 50)
    movimientos.total_reintegrado.assert_called_once_with(sesion, 1, "VENTA-50")
    assert lotes.buscar_por_id.call_args_list == [
        call(sesion, 1, bloquear=True),
        call(sesion, 2, bloquear=True),
    ]
    assert primer_lote.cantidad_disponible == Decimal(10)
    assert segundo_lote.cantidad_disponible == Decimal(9)
    assert producto_actual.stock_actual == Decimal(14)
    assert movimiento_creado.tipo == "REINTEGRO"
    assert movimiento_creado.cantidad == Decimal(4)
    assert movimiento_creado.saldo == Decimal(14)
    assert movimiento_creado.id_lote is None
    assert movimiento_creado.referencia == "VENTA-50"
    assert movimiento_creado.detalle_lotes == [
        {"id_lote": 1, "cantidad": "3"},
        {"id_lote": 2, "cantidad": "1"},
    ]
    movimientos.guardar.assert_called_once_with(sesion, movimiento_creado)
    sesion.commit.assert_not_called()


def test_reintegrar_por_referencia_rechaza_exceso(sesion, productos, lotes, movimientos):
    producto_actual = producto(stock_actual=Decimal(5))
    salida = movimiento(
        60, 1, "SALIDA", "-3", "VENTA-60", [{"id_lote": 1, "cantidad": "3"}]
    )
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    movimientos.salida_por_referencia.return_value = salida
    movimientos.total_reintegrado.return_value = Decimal(2)

    with pytest.raises(ErrorNegocio, match="supera lo que queda de la salida original"):
        inventario_service.reintegrar(
            sesion, 1, Decimal(2), ACTOR, referencia="VENTA-60"
        )

    movimientos.salida_por_referencia.assert_called_once_with(sesion, 1, "VENTA-60")
    movimientos.total_reintegrado.assert_called_once_with(sesion, 1, "VENTA-60")
    lotes.buscar_por_id.assert_not_called()
    movimientos.guardar.assert_not_called()
    assert producto_actual.stock_actual == Decimal(5)


def test_reintegrar_por_referencia_devuelve_restante(sesion, productos, lotes, movimientos):
    producto_actual = producto(stock_actual=Decimal(5))
    salida = movimiento(
        60, 1, "SALIDA", "-3", "VENTA-60", [{"id_lote": 1, "cantidad": "3"}]
    )
    lote_actual = lote(1, 1, disponible="8", inicial="10")
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    movimientos.salida_por_referencia.return_value = salida
    movimientos.total_reintegrado.return_value = Decimal(1)
    lotes.buscar_por_id.return_value = lote_actual

    movimiento_creado = inventario_service.reintegrar(
        sesion, 1, Decimal(1), ACTOR, referencia="VENTA-60"
    )

    movimientos.salida_por_referencia.assert_called_once_with(sesion, 1, "VENTA-60")
    movimientos.total_reintegrado.assert_called_once_with(sesion, 1, "VENTA-60")
    lotes.buscar_por_id.assert_called_once_with(sesion, 1, bloquear=True)
    assert lote_actual.cantidad_disponible == Decimal(9)
    assert producto_actual.stock_actual == Decimal(6)
    assert movimiento_creado.tipo == "REINTEGRO"
    assert movimiento_creado.cantidad == Decimal(1)
    assert movimiento_creado.saldo == Decimal(6)
    assert movimiento_creado.id_lote == 1
    assert movimiento_creado.referencia == "VENTA-60"
    assert movimiento_creado.detalle_lotes == [{"id_lote": 1, "cantidad": "1"}]
    movimientos.guardar.assert_called_once_with(sesion, movimiento_creado)


def test_reintegrar_movimiento_sin_referencia(sesion, productos, lotes, movimientos):
    producto_actual = producto(stock_actual=Decimal(2))
    salida = movimiento(
        70, 1, "SALIDA", "-2", None, [{"id_lote": 1, "cantidad": "2"}]
    )
    lote_actual = lote(1, 1, disponible="8", inicial="10")
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    movimientos.buscar_por_id.return_value = salida
    lotes.buscar_por_id.return_value = lote_actual

    movimiento_creado = inventario_service.reintegrar(
        sesion, 1, Decimal(2), ACTOR, id_movimiento=70
    )

    movimientos.total_reintegrado.assert_not_called()
    assert lote_actual.cantidad_disponible == Decimal(10)
    assert producto_actual.stock_actual == Decimal(4)
    assert movimiento_creado.referencia is None
    assert movimiento_creado.id_lote == 1
    assert movimiento_creado.detalle_lotes == [{"id_lote": 1, "cantidad": "2"}]


def test_reintegrar_movimiento_inexistente(sesion, productos, lotes, movimientos):
    producto_actual = producto(stock_actual=Decimal(5))
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    movimientos.buscar_por_id.return_value = None

    with pytest.raises(NoEncontrado, match="movimiento de salida no existe"):
        inventario_service.reintegrar(
            sesion, 1, Decimal(1), ACTOR, id_movimiento=50
        )

    movimientos.buscar_por_id.assert_called_once_with(sesion, 50)
    movimientos.total_reintegrado.assert_not_called()
    movimientos.guardar.assert_not_called()
    lotes.buscar_por_id.assert_not_called()
    assert producto_actual.stock_actual == Decimal(5)


def test_reintegrar_movimiento_de_otro_producto(sesion, productos, lotes, movimientos):
    producto_actual = producto(stock_actual=Decimal(5))
    salida_otro = movimiento(51, 2, "SALIDA", "-2", "X")
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    movimientos.buscar_por_id.return_value = salida_otro

    with pytest.raises(NoEncontrado, match="no corresponde al producto"):
        inventario_service.reintegrar(
            sesion, 1, Decimal(1), ACTOR, id_movimiento=51
        )

    movimientos.buscar_por_id.assert_called_once_with(sesion, 51)
    movimientos.total_reintegrado.assert_not_called()
    movimientos.guardar.assert_not_called()
    lotes.buscar_por_id.assert_not_called()
    assert producto_actual.stock_actual == Decimal(5)


def test_reintegrar_movimiento_tipo_entrada(sesion, productos, lotes, movimientos):
    producto_actual = producto(stock_actual=Decimal(5))
    entrada = movimiento(52, 1, "ENTRADA", "2", "Y")
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    movimientos.buscar_por_id.return_value = entrada

    with pytest.raises(NoEncontrado, match="no corresponde al producto"):
        inventario_service.reintegrar(
            sesion, 1, Decimal(1), ACTOR, id_movimiento=52
        )

    movimientos.total_reintegrado.assert_not_called()
    movimientos.guardar.assert_not_called()
    lotes.buscar_por_id.assert_not_called()
    assert producto_actual.stock_actual == Decimal(5)


def test_devolver_a_lotes_ignora_detalle_invalido(sesion, hoy, lotes):
    producto_actual = producto()
    lote_ok = lote(5, 1, disponible="5", inicial="10")
    lote_ajeno = lote(6, 2, disponible="5", inicial="10")
    lote_lleno = lote(7, 1, disponible="10", inicial="10")
    catalogo = {5: lote_ok, 6: lote_ajeno, 7: lote_lleno}
    salida = movimiento(
        detalle_lotes=[
            "no-es-dict",
            {"id_lote": 1},
            {"id_lote": 2, "cantidad": "abc"},
            {"id_lote": True, "cantidad": "1"},
            {"id_lote": "abc", "cantidad": "1"},
            {"id_lote": None, "cantidad": "1"},
            {"id_lote": "01", "cantidad": "1"},
            {"id_lote": 0, "cantidad": "1"},
            {"id_lote": 3, "cantidad": "NaN"},
            {"id_lote": 3, "cantidad": "0"},
            {"id_lote": 4, "cantidad": "1"},
            {"id_lote": 6, "cantidad": "1"},
            {"id_lote": 7, "cantidad": "1"},
            {"id_lote": 5, "cantidad": "2"},
        ]
    )
    lotes.buscar_por_id.side_effect = por_id(catalogo)
    lotes.buscar_por_codigo.return_value = None
    lotes.guardar.side_effect = asignar_id_lote(99)

    devueltos = inventario_service._devolver_a_lotes(
        sesion, producto_actual, Decimal(5), salida
    )

    assert [llamada.args[1] for llamada in lotes.buscar_por_id.call_args_list] == [
        4,
        6,
        7,
        5,
    ]
    assert all(
        llamada.kwargs["bloquear"] is True
        for llamada in lotes.buscar_por_id.call_args_list
    )
    assert lote_ok.cantidad_disponible == Decimal(7)
    assert len(devueltos) == 2
    assert devueltos[0] == (lote_ok, Decimal(2))
    generico, cantidad_generica = devueltos[1]
    assert cantidad_generica == Decimal(3)
    assert generico.id == 99
    assert generico.codigo_lote == "REINTEGRO-1"
    assert generico.cantidad_disponible == Decimal(3)
    lotes.guardar.assert_called_once()


def test_devolver_a_lotes_detalle_no_es_lista(sesion, hoy, lotes):
    producto_actual = producto()
    salida = movimiento(detalle_lotes=None)
    lotes.buscar_por_codigo.return_value = None
    lotes.guardar.side_effect = asignar_id_lote(99)

    devueltos = inventario_service._devolver_a_lotes(
        sesion, producto_actual, Decimal(1), salida
    )

    assert len(devueltos) == 1
    lote_generico, cantidad = devueltos[0]
    assert lote_generico.id == 99
    assert lote_generico.codigo_lote == "REINTEGRO-1"
    assert cantidad == Decimal(1)
