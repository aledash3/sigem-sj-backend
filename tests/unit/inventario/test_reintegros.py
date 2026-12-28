"""Reintegros a lotes específicos y genéricos."""

from decimal import Decimal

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
