"""Reintegros de productos al inventario."""

from decimal import Decimal
from unittest.mock import call

import pytest

from app.services import inventario_service
from app.services.errores import Conflicto, ErrorNegocio, NoEncontrado
from tests.unit.inventario.helpers import (
    ACTOR,
    HOY,
    LIMITE,
    asignar_id_lote,
    integrity,
    lote,
    movimiento,
    por_id,
    producto,
)


@pytest.mark.parametrize("cantidad", ["0", "-1"])
def test_reintegrar_cantidad_invalida(sesion, productos, cantidad):
    with pytest.raises(ErrorNegocio, match="mayor que cero"):
        inventario_service.reintegrar(sesion, 1, Decimal(cantidad), ACTOR)

    productos.buscar_por_id_bloqueado.assert_not_called()
    sesion.commit.assert_not_called()


def test_reintegrar_producto_inexistente(sesion, productos):
    productos.buscar_por_id_bloqueado.return_value = None
    with pytest.raises(NoEncontrado, match="producto no existe"):
        inventario_service.reintegrar(sesion, 99, Decimal(1), ACTOR)


def test_reintegrar_stock_excedido(sesion, productos):
    productos.buscar_por_id_bloqueado.return_value = producto(stock_actual=LIMITE)
    with pytest.raises(ErrorNegocio, match="stock supera el máximo permitido"):
        inventario_service.reintegrar(sesion, 1, Decimal(1), ACTOR)


def test_reintegrar_lote_especifico(sesion, productos, lotes, movimientos):
    producto_actual = producto(stock_actual=Decimal(2))
    lote_actual = lote(7, 1, disponible="3", inicial="10")
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    lotes.buscar_por_id.return_value = lote_actual

    movimiento_creado = inventario_service.reintegrar(
        sesion, 1, Decimal(2), ACTOR, id_lote=7
    )

    lotes.buscar_por_id.assert_called_once_with(sesion, 7, bloquear=True)
    assert lote_actual.cantidad_disponible == Decimal(5)
    assert producto_actual.stock_actual == Decimal(4)
    assert movimiento_creado.tipo == "REINTEGRO"
    assert movimiento_creado.cantidad == Decimal(2)
    assert movimiento_creado.saldo == Decimal(4)
    assert movimiento_creado.id_lote == 7
    assert movimiento_creado.referencia is None
    assert movimiento_creado.detalle_lotes == [{"id_lote": 7, "cantidad": "2"}]
    movimientos.guardar.assert_called_once_with(sesion, movimiento_creado)
    sesion.commit.assert_not_called()


def test_reintegrar_lote_inexistente(sesion, productos, lotes, movimientos):
    producto_actual = producto(stock_actual=Decimal(2))
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    lotes.buscar_por_id.return_value = None

    with pytest.raises(NoEncontrado, match="lote no existe para ese producto"):
        inventario_service.reintegrar(sesion, 1, Decimal(2), ACTOR, id_lote=1)

    lotes.buscar_por_id.assert_called_once_with(sesion, 1, bloquear=True)
    assert producto_actual.stock_actual == Decimal(2)
    movimientos.guardar.assert_not_called()


def test_reintegrar_lote_de_otro_producto(sesion, productos, lotes, movimientos):
    producto_actual = producto(stock_actual=Decimal(2))
    lote_ajeno = lote(2, 2, disponible="8", inicial="10")
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    lotes.buscar_por_id.return_value = lote_ajeno

    with pytest.raises(NoEncontrado, match="lote no existe para ese producto"):
        inventario_service.reintegrar(sesion, 1, Decimal(2), ACTOR, id_lote=2)

    assert lote_ajeno.cantidad_disponible == Decimal(8)
    movimientos.guardar.assert_not_called()


def test_reintegrar_lote_sin_cupo(sesion, productos, lotes, movimientos):
    producto_actual = producto(stock_actual=Decimal(2))
    lote_lleno = lote(3, 1, disponible="9", inicial="10")
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    lotes.buscar_por_id.return_value = lote_lleno

    with pytest.raises(ErrorNegocio, match="supera la cantidad consumida del lote"):
        inventario_service.reintegrar(sesion, 1, Decimal(2), ACTOR, id_lote=3)

    assert lote_lleno.cantidad_disponible == Decimal(9)
    assert producto_actual.stock_actual == Decimal(2)
    movimientos.guardar.assert_not_called()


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


def test_reintegrar_sin_movimiento_crea_lote_generico(
    sesion, hoy, productos, lotes, movimientos
):
    producto_actual = producto(stock_actual=Decimal(2))
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    lotes.buscar_por_codigo.return_value = None
    lotes.guardar.side_effect = asignar_id_lote(99)

    movimiento_creado = inventario_service.reintegrar(
        sesion, 1, Decimal(2), ACTOR
    )

    movimientos.salida_por_referencia.assert_not_called()
    lotes.buscar_por_codigo.assert_called_once_with(sesion, 1, "REINTEGRO-1")
    lote_creado = lotes.guardar.call_args.args[1]
    assert lote_creado.codigo_lote == "REINTEGRO-1"
    assert lote_creado.cantidad_inicial == Decimal(2)
    assert lote_creado.cantidad_disponible == Decimal(2)
    assert lote_creado.costo_unitario == Decimal("0.80")
    assert lote_creado.fecha_ingreso == HOY
    assert lote_creado.fecha_caducidad is None
    assert lote_creado.id == 99
    assert producto_actual.stock_actual == Decimal(4)
    assert movimiento_creado.tipo == "REINTEGRO"
    assert movimiento_creado.id_lote == 99
    assert movimiento_creado.detalle_lotes == [{"id_lote": 99, "cantidad": "2"}]
    movimientos.guardar.assert_called_once_with(sesion, movimiento_creado)


def test_reintegrar_referencia_sin_salida_acumula_generico(
    sesion, productos, lotes, movimientos
):
    producto_actual = producto(stock_actual=Decimal(2))
    generico = lote(
        5, 1, disponible="1", inicial="1", codigo="REINTEGRO-1", producto=producto_actual
    )
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    movimientos.salida_por_referencia.return_value = None
    lotes.buscar_por_codigo.return_value = generico

    movimiento_creado = inventario_service.reintegrar(
        sesion, 1, Decimal(2), ACTOR, referencia="REF-GEN"
    )

    movimientos.salida_por_referencia.assert_called_once_with(sesion, 1, "REF-GEN")
    movimientos.total_reintegrado.assert_not_called()
    lotes.buscar_por_codigo.assert_called_once_with(sesion, 1, "REINTEGRO-1")
    lotes.guardar.assert_not_called()
    assert generico.cantidad_inicial == Decimal(3)
    assert generico.cantidad_disponible == Decimal(3)
    assert producto_actual.stock_actual == Decimal(4)
    assert movimiento_creado.tipo == "REINTEGRO"
    assert movimiento_creado.cantidad == Decimal(2)
    assert movimiento_creado.saldo == Decimal(4)
    assert movimiento_creado.id_lote == 5
    assert movimiento_creado.referencia == "REF-GEN"
    assert movimiento_creado.detalle_lotes == [{"id_lote": 5, "cantidad": "2"}]
    movimientos.guardar.assert_called_once_with(sesion, movimiento_creado)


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


def test_lote_generico_cantidad_maxima(sesion, lotes):
    with pytest.raises(ErrorNegocio, match="cantidad supera el máximo permitido"):
        inventario_service._lote_generico(
            sesion, producto(), LIMITE + Decimal("0.001")
        )

    lotes.buscar_por_codigo.assert_not_called()


def test_lote_generico_acumulacion_maxima(sesion, lotes):
    producto_actual = producto(costo_unitario=Decimal("0.80"))
    lleno = lote(
        5, 1, disponible=LIMITE, inicial=LIMITE, producto=producto_actual
    )
    lotes.buscar_por_codigo.return_value = lleno
    with pytest.raises(ErrorNegocio, match="lote genérico supera el máximo permitido"):
        inventario_service._lote_generico(sesion, producto_actual, Decimal(1))

    lotes.buscar_por_codigo.assert_called_once_with(sesion, 1, "REINTEGRO-1")


def test_lote_generico_colision(sesion, hoy, lotes):
    lotes.buscar_por_codigo.return_value = None
    lotes.guardar.side_effect = integrity("uq_lote_codigo")
    with pytest.raises(Conflicto, match="colisión"):
        inventario_service._lote_generico(sesion, producto(), Decimal(2))
