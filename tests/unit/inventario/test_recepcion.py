"""Recepción de compras y pedidos en inventario."""

from datetime import timedelta
from decimal import Decimal

import pytest

from app.schemas.inventario_schema import CaducidadEntrada, RecepcionEntrada
from app.services import inventario_service
from app.services.errores import Conflicto, ErrorNegocio
from tests.unit.inventario.helpers import (
    ACTOR,
    HOY,
    asignar_id_lote,
    compra,
    detalle,
    integrity,
    pedido,
    por_id,
    producto,
)


def test_recibir_compra_sin_pedido(
    sesion, hoy, productos, lotes, movimientos, compras, bitacora
):
    producto_actual = producto(
        es_perecible=True, stock_actual=Decimal(2), costo_unitario=Decimal("0.50")
    )
    compra_actual = compra(id_compra=10, detalles=[detalle(1, "5", "0.80")])
    vencimiento = HOY + timedelta(days=30)
    datos = RecepcionEntrada(
        id_compra=10,
        caducidades=[
            CaducidadEntrada(
                id_producto=1, fecha_caducidad=vencimiento, codigo_lote="LOTE-1"
            )
        ],
    )
    compras.buscar_id_pedido.return_value = None
    compras.buscar_por_id.return_value = compra_actual
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    lotes.buscar_por_codigo.return_value = None
    lotes.guardar.side_effect = asignar_id_lote(77)

    origen, id_documento, movimientos_recibidos = inventario_service.recibir(
        sesion, datos, ACTOR
    )

    assert (origen, id_documento) == ("COMPRA", 10)
    assert len(movimientos_recibidos) == 1
    movimiento = movimientos_recibidos[0]
    assert movimiento.tipo == "ENTRADA"
    assert movimiento.cantidad == Decimal(5)
    assert movimiento.saldo == Decimal(7)
    assert movimiento.id_producto == 1
    assert movimiento.id_usuario == 5
    assert movimiento.id_lote == 77
    assert movimiento.motivo is None
    assert movimiento.referencia == "Recepción COMPRA 10"
    assert movimiento.detalle_lotes is None
    assert producto_actual.stock_actual == Decimal(7)
    assert producto_actual.costo_unitario == Decimal("0.80")

    lote_creado = lotes.guardar.call_args.args[1]
    assert lote_creado.id_compra == 10
    assert lote_creado.id_pedido is None
    assert lote_creado.codigo_lote == "LOTE-1"
    assert lote_creado.cantidad_inicial == Decimal(5)
    assert lote_creado.cantidad_disponible == Decimal(5)
    assert lote_creado.costo_unitario == Decimal("0.80")
    assert lote_creado.fecha_ingreso == HOY
    assert lote_creado.fecha_caducidad == vencimiento
    assert lote_creado.id == 77

    assert compra_actual.estado_recepcion == "RECIBIDA"
    movimientos.guardar.assert_called_once_with(sesion, movimiento)
    bitacora.registrar.assert_called_once_with(
        sesion,
        5,
        "inventario",
        "RECEPCION",
        None,
        {"origen": "COMPRA", "id_documento": 10, "productos": [1]},
    )
    sesion.commit.assert_called_once_with()
    sesion.rollback.assert_not_called()
    sesion.refresh.assert_called_once_with(movimiento)


def test_recibir_compra_con_pedido(
    sesion, hoy, productos, lotes, movimientos, compras, pedidos, bitacora
):
    producto_actual = producto(stock_actual=Decimal(1))
    pedido_actual = pedido(id_pedido=20, detalles=[detalle(1, "4")])
    compra_actual = compra(id_compra=10, id_pedido=20, detalles=[detalle(1, "4")])
    datos = RecepcionEntrada(id_compra=10)
    compras.buscar_id_pedido.return_value = 20
    pedidos.buscar_por_id.return_value = pedido_actual
    compras.listar_por_pedido.return_value = [compra_actual]
    compras.buscar_por_id.return_value = compra_actual
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    lotes.buscar_por_codigo.return_value = None
    lotes.guardar.side_effect = asignar_id_lote(78)

    origen, id_documento, movimientos_recibidos = inventario_service.recibir(
        sesion, datos, ACTOR
    )

    assert (origen, id_documento) == ("COMPRA", 10)
    assert len(movimientos_recibidos) == 1
    lote_creado = lotes.guardar.call_args.args[1]
    assert lote_creado.codigo_lote == "C-10-1"
    assert lote_creado.id_compra == 10
    assert lote_creado.id_pedido is None
    assert compra_actual.estado_recepcion == "RECIBIDA"
    assert pedido_actual.estado == "RECIBIDO"
    assert pedido_actual.estado_recepcion == "RECIBIDA"
    assert producto_actual.stock_actual == Decimal(5)
    compras.listar_por_pedido.assert_any_call(sesion, 20, bloquear=True)
    compras.listar_por_pedido.assert_any_call(sesion, 20)
    pedidos.buscar_por_id.assert_any_call(sesion, 20, bloquear=True)
    pedidos.buscar_por_id.assert_any_call(sesion, 20)
    sesion.commit.assert_called_once_with()
    sesion.rollback.assert_not_called()


def test_recibir_pedido_sin_factura(
    sesion, hoy, productos, lotes, movimientos, compras, pedidos, bitacora
):
    leche = producto(id_producto=1, nombre="Leche", stock_actual=Decimal(0))
    pan = producto(
        id_producto=2, nombre="Pan", codigo_interno="P02", stock_actual=Decimal(3)
    )
    pedido_actual = pedido(
        id_pedido=20, detalles=[detalle(2, "2", "0.50"), detalle(1, "3", "0.80")]
    )
    datos = RecepcionEntrada(id_pedido=20)
    pedidos.buscar_por_id.return_value = pedido_actual
    compras.listar_por_pedido.return_value = []
    productos.buscar_por_id_bloqueado.side_effect = por_id({1: leche, 2: pan})
    lotes.buscar_por_codigo.return_value = None
    lotes.guardar.side_effect = asignar_id_lote(101)

    origen, id_documento, movimientos_recibidos = inventario_service.recibir(
        sesion, datos, ACTOR
    )

    assert (origen, id_documento) == ("PEDIDO", 20)
    assert [movimiento.id_producto for movimiento in movimientos_recibidos] == [1, 2]
    assert [movimiento.cantidad for movimiento in movimientos_recibidos] == [
        Decimal(3),
        Decimal(2),
    ]
    assert [movimiento.saldo for movimiento in movimientos_recibidos] == [
        Decimal(3),
        Decimal(5),
    ]
    assert [movimiento.referencia for movimiento in movimientos_recibidos] == [
        "Recepción PEDIDO 20",
        "Recepción PEDIDO 20",
    ]
    assert [movimiento.detalle_lotes for movimiento in movimientos_recibidos] == [
        None,
        None,
    ]
    assert leche.stock_actual == Decimal(3)
    assert pan.stock_actual == Decimal(5)
    assert pedido_actual.estado == "RECIBIDO"
    assert pedido_actual.estado_recepcion == "RECIBIDA"
    compras.listar_por_pedido.assert_any_call(sesion, 20, bloquear=True)
    assert sesion.refresh.call_count == 2
    sesion.commit.assert_called_once_with()


def test_recibir_pedido_con_factura(
    sesion, hoy, productos, lotes, movimientos, compras, pedidos, bitacora
):
    producto_actual = producto(stock_actual=Decimal(1))
    pedido_actual = pedido(id_pedido=20, detalles=[detalle(1, "4")])
    compra_actual = compra(
        id_compra=10, id_pedido=20, detalles=[detalle(1, "4", "0.75")]
    )
    datos = RecepcionEntrada(id_pedido=20)
    pedidos.buscar_por_id.return_value = pedido_actual
    compras.listar_por_pedido.return_value = [compra_actual]
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    lotes.buscar_por_codigo.return_value = None
    lotes.guardar.side_effect = asignar_id_lote(79)

    origen, id_documento, movimientos_recibidos = inventario_service.recibir(
        sesion, datos, ACTOR
    )

    assert (origen, id_documento) == ("PEDIDO", 20)
    assert len(movimientos_recibidos) == 1
    lote_creado = lotes.guardar.call_args.args[1]
    assert lote_creado.id_pedido == 20
    assert lote_creado.id_compra is None
    assert lote_creado.codigo_lote == "P-20-1"
    assert movimientos_recibidos[0].cantidad == Decimal(4)
    assert compra_actual.estado_recepcion == "RECIBIDA"
    assert pedido_actual.estado == "RECIBIDO"
    assert pedido_actual.estado_recepcion == "RECIBIDA"


def test_recibir_caducidad_ajena(
    sesion, hoy, productos, lotes, movimientos, compras, bitacora
):
    compra_actual = compra(detalles=[detalle(1, "5")])
    datos = RecepcionEntrada(
        id_compra=10, caducidades=[CaducidadEntrada(id_producto=2)]
    )
    compras.buscar_id_pedido.return_value = None
    compras.buscar_por_id.return_value = compra_actual

    with pytest.raises(ErrorNegocio, match="no pertenece al documento"):
        inventario_service.recibir(sesion, datos, ACTOR)

    productos.buscar_por_id_bloqueado.assert_not_called()
    lotes.guardar.assert_not_called()
    movimientos.guardar.assert_not_called()
    bitacora.registrar.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.commit.assert_not_called()
    sesion.refresh.assert_not_called()


def test_recibir_convierte_integridad(
    sesion, hoy, productos, lotes, movimientos, compras, bitacora
):
    producto_actual = producto(stock_actual=Decimal(0))
    compra_actual = compra(detalles=[detalle(1, "5")])
    datos = RecepcionEntrada(id_compra=10)
    compras.buscar_id_pedido.return_value = None
    compras.buscar_por_id.return_value = compra_actual
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    lotes.buscar_por_codigo.return_value = None
    lotes.guardar.side_effect = integrity("uq_lote_codigo")

    with pytest.raises(Conflicto, match="repite un lote o un producto"):
        inventario_service.recibir(sesion, datos, ACTOR)

    movimientos.guardar.assert_not_called()
    bitacora.registrar.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.commit.assert_not_called()
    sesion.refresh.assert_not_called()
    assert producto_actual.stock_actual == Decimal(0)
