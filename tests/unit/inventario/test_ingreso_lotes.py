"""Ingreso de una línea de producto y creación de su lote."""

from datetime import timedelta
from decimal import Decimal

import pytest

from app.schemas.inventario_schema import CaducidadEntrada
from app.services import inventario_service
from app.services.errores import Conflicto, ErrorNegocio
from tests.unit.inventario.helpers import (
    ACTOR,
    HOY,
    LIMITE,
    asignar_id_lote,
    lote,
    producto,
)


def test_ingresar_linea_producto_inactivo(sesion, productos, lotes):
    productos.buscar_por_id_bloqueado.return_value = producto(activo=False)
    with pytest.raises(Conflicto, match="producto está inactivo"):
        inventario_service._ingresar_linea(
            sesion, ACTOR, "COMPRA", 10, 1, Decimal(1), Decimal(1), None
        )

    lotes.guardar.assert_not_called()


def test_ingresar_linea_stock_excedido(sesion, productos, lotes):
    productos.buscar_por_id_bloqueado.return_value = producto(stock_actual=LIMITE)
    with pytest.raises(ErrorNegocio, match="stock supera el máximo permitido"):
        inventario_service._ingresar_linea(
            sesion, ACTOR, "COMPRA", 10, 1, Decimal(1), Decimal(1), None
        )

    lotes.guardar.assert_not_called()


def test_ingresar_linea_perecedero_sin_fecha(sesion, productos, lotes):
    productos.buscar_por_id_bloqueado.return_value = producto(es_perecible=True)
    with pytest.raises(ErrorNegocio, match="fecha de caducidad es obligatoria"):
        inventario_service._ingresar_linea(
            sesion, ACTOR, "COMPRA", 10, 1, Decimal(1), Decimal(1), None
        )

    lotes.buscar_por_codigo.assert_not_called()


def test_ingresar_linea_codigo_repetido(sesion, productos, lotes, movimientos):
    producto_actual = producto(stock_actual=Decimal(1), costo_unitario=Decimal("0.80"))
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    lotes.buscar_por_codigo.return_value = lote()

    with pytest.raises(Conflicto, match="código de lote ya existe"):
        inventario_service._ingresar_linea(
            sesion, ACTOR, "COMPRA", 10, 1, Decimal(2), Decimal(1), None
        )

    lotes.buscar_por_codigo.assert_called_once_with(sesion, 1, "C-10-1")
    lotes.guardar.assert_not_called()
    movimientos.guardar.assert_not_called()
    assert producto_actual.stock_actual == Decimal(1)


def test_ingresar_linea_costo_cero(sesion, hoy, productos, lotes, movimientos):
    producto_actual = producto(stock_actual=Decimal(2), costo_unitario=Decimal("0.80"))
    caducidad = CaducidadEntrada(
        id_producto=1, fecha_caducidad=HOY + timedelta(days=5)
    )
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    lotes.buscar_por_codigo.return_value = None
    lotes.guardar.side_effect = asignar_id_lote(55)

    movimiento = inventario_service._ingresar_linea(
        sesion, ACTOR, "COMPRA", 10, 1, Decimal(2), Decimal(0), caducidad
    )

    assert producto_actual.stock_actual == Decimal(4)
    assert producto_actual.costo_unitario == Decimal("0.80")
    lotes.buscar_por_codigo.assert_called_once_with(sesion, 1, "C-10-1")
    lote_creado = lotes.guardar.call_args.args[1]
    assert lote_creado.codigo_lote == "C-10-1"
    assert lote_creado.fecha_caducidad == caducidad.fecha_caducidad
    assert lote_creado.fecha_ingreso == HOY
    assert lote_creado.cantidad_inicial == Decimal(2)
    assert lote_creado.cantidad_disponible == Decimal(2)
    assert lote_creado.costo_unitario == Decimal(0)
    assert lote_creado.id_compra == 10
    assert lote_creado.id_pedido is None
    assert movimiento.tipo == "ENTRADA"
    assert movimiento.cantidad == Decimal(2)
    assert movimiento.saldo == Decimal(4)
    assert movimiento.id_lote == 55
    assert movimiento.referencia == "Recepción COMPRA 10"
    assert movimiento.detalle_lotes is None
    movimientos.guardar.assert_called_once_with(sesion, movimiento)
