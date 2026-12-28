"""Recepción de compras y pedidos en inventario."""

from datetime import timedelta
from decimal import Decimal

import pytest

from app.schemas.inventario_schema import CaducidadEntrada, RecepcionEntrada
from app.services import inventario_service
from app.services.errores import Conflicto, ErrorNegocio, NoEncontrado
from tests.unit.inventario.helpers import (
    ACTOR,
    HOY,
    LIMITE,
    asignar_id_lote,
    compra,
    detalle,
    integrity,
    lote,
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


def test_recepcion_compra_pedido_inexistente(sesion, compras, pedidos):
    compras.buscar_id_pedido.return_value = 20
    pedidos.buscar_por_id.return_value = None
    with pytest.raises(NoEncontrado, match="pedido asociado a la factura no existe"):
        inventario_service._recepcion_de_compra(sesion, 10)

    compras.buscar_por_id.assert_not_called()
    compras.listar_por_pedido.assert_not_called()


def test_recepcion_compra_inexistente_sin_pedido(sesion, compras):
    compras.buscar_id_pedido.return_value = None
    compras.buscar_por_id.return_value = None
    with pytest.raises(NoEncontrado, match="factura de compra no existe"):
        inventario_service._recepcion_de_compra(sesion, 10)


def test_recepcion_compra_inexistente_con_pedido(sesion, compras, pedidos):
    compras.buscar_id_pedido.return_value = 20
    pedidos.buscar_por_id.return_value = pedido(id_pedido=20)
    compras.listar_por_pedido.return_value = []
    with pytest.raises(NoEncontrado, match="factura de compra no existe"):
        inventario_service._recepcion_de_compra(sesion, 10)

    compras.listar_por_pedido.assert_called_once_with(sesion, 20, bloquear=True)


def test_recepcion_compra_asociacion_cambiada(sesion, compras):
    compras.buscar_id_pedido.return_value = None
    compras.buscar_por_id.return_value = compra(id_compra=10, id_pedido=20)
    with pytest.raises(Conflicto, match="asociación entre pedido y factura cambió"):
        inventario_service._recepcion_de_compra(sesion, 10)


def test_recepcion_compra_ya_recibida(sesion, compras):
    compras.buscar_id_pedido.return_value = None
    compras.buscar_por_id.return_value = compra(
        id_compra=10, estado_recepcion="RECIBIDA"
    )
    with pytest.raises(Conflicto, match="ya fue recibida"):
        inventario_service._recepcion_de_compra(sesion, 10)


def test_recepcion_compra_pedido_cancelado(sesion, compras, pedidos):
    compra_actual = compra(id_compra=10, id_pedido=20)
    compras.buscar_id_pedido.return_value = 20
    pedidos.buscar_por_id.return_value = pedido(id_pedido=20, estado="CANCELADO")
    compras.listar_por_pedido.return_value = [compra_actual]
    with pytest.raises(Conflicto, match="pedido de esta factura está cancelado"):
        inventario_service._recepcion_de_compra(sesion, 10)


def test_recepcion_compra_pedido_ya_recibido(sesion, compras, pedidos):
    compra_actual = compra(id_compra=10, id_pedido=20)
    compras.buscar_id_pedido.return_value = 20
    pedidos.buscar_por_id.return_value = pedido(
        id_pedido=20, estado="RECIBIDO", estado_recepcion="RECIBIDA"
    )
    compras.listar_por_pedido.return_value = [compra_actual]
    with pytest.raises(Conflicto, match="pedido de esta factura ya fue recibido"):
        inventario_service._recepcion_de_compra(sesion, 10)


def test_recepcion_compra_facturas_inconsistentes(sesion, compras, pedidos):
    compra_actual = compra(id_compra=10, id_pedido=20)
    otra_compra = compra(id_compra=11, id_pedido=20)
    compras.buscar_id_pedido.return_value = 20
    pedidos.buscar_por_id.return_value = pedido(id_pedido=20)
    compras.listar_por_pedido.return_value = [compra_actual, otra_compra]
    with pytest.raises(Conflicto, match="facturas asociadas inconsistentes"):
        inventario_service._recepcion_de_compra(sesion, 10)


def test_recepcion_compra_valida_lineas(sesion, compras, pedidos):
    pedido_actual = pedido(id_pedido=20, detalles=[detalle(1, "5")])
    compra_actual = compra(
        id_compra=10, id_pedido=20, detalles=[detalle(1, "5", "0.75")]
    )
    compras.buscar_id_pedido.return_value = 20
    pedidos.buscar_por_id.return_value = pedido_actual
    compras.listar_por_pedido.return_value = [compra_actual]

    resultado = inventario_service._recepcion_de_compra(sesion, 10)

    assert resultado == ("COMPRA", 10, [(1, Decimal(5), Decimal("0.75"))])


def test_recepcion_compra_detalles_distintos(sesion, compras, pedidos):
    pedido_actual = pedido(id_pedido=20, detalles=[detalle(1, "5")])
    compra_actual = compra(
        id_compra=10, id_pedido=20, detalles=[detalle(1, "4")]
    )
    compras.buscar_id_pedido.return_value = 20
    pedidos.buscar_por_id.return_value = pedido_actual
    compras.listar_por_pedido.return_value = [compra_actual]
    with pytest.raises(Conflicto, match="deben coincidir con el pedido"):
        inventario_service._recepcion_de_compra(sesion, 10)


def test_recepcion_pedido_inexistente(sesion, compras, pedidos):
    pedidos.buscar_por_id.return_value = None
    with pytest.raises(NoEncontrado, match="pedido no existe"):
        inventario_service._recepcion_de_pedido(sesion, 20)

    compras.listar_por_pedido.assert_not_called()


def test_recepcion_pedido_cancelado(sesion, compras, pedidos):
    pedidos.buscar_por_id.return_value = pedido(id_pedido=20, estado="CANCELADO")
    with pytest.raises(Conflicto, match="pedido cancelado"):
        inventario_service._recepcion_de_pedido(sesion, 20)

    compras.listar_por_pedido.assert_not_called()


def test_recepcion_pedido_ya_recibido(sesion, compras, pedidos):
    pedidos.buscar_por_id.return_value = pedido(
        id_pedido=20, estado="RECIBIDO", estado_recepcion="RECIBIDA"
    )
    with pytest.raises(Conflicto, match="ya fue recibido"):
        inventario_service._recepcion_de_pedido(sesion, 20)

    compras.listar_por_pedido.assert_not_called()


def test_recepcion_pedido_varias_facturas(sesion, compras, pedidos):
    pedidos.buscar_por_id.return_value = pedido(id_pedido=20)
    compras.listar_por_pedido.return_value = [
        compra(id_compra=10, id_pedido=20),
        compra(id_compra=11, id_pedido=20),
    ]
    with pytest.raises(Conflicto, match="más de una factura asociada"):
        inventario_service._recepcion_de_pedido(sesion, 20)


def test_recepcion_pedido_factura_detalles_distintos(sesion, compras, pedidos):
    pedidos.buscar_por_id.return_value = pedido(
        id_pedido=20, detalles=[detalle(1, "5")]
    )
    compras.listar_por_pedido.return_value = [
        compra(id_compra=10, id_pedido=20, detalles=[detalle(1, "4")])
    ]
    with pytest.raises(Conflicto, match="deben coincidir con el pedido"):
        inventario_service._recepcion_de_pedido(sesion, 20)


def test_marcar_recibido_compra_inexistente(sesion, compras, pedidos):
    compras.buscar_por_id.return_value = None
    with pytest.raises(Conflicto, match="factura de compra ya no existe"):
        inventario_service._marcar_recibido(sesion, "COMPRA", 10)

    pedidos.buscar_por_id.assert_not_called()


def test_marcar_recibido_pedido_inexistente_para_compra(sesion, compras, pedidos):
    compra_actual = compra(id_compra=10, id_pedido=20)
    compras.buscar_por_id.return_value = compra_actual
    pedidos.buscar_por_id.return_value = None
    with pytest.raises(Conflicto, match="pedido ya no existe"):
        inventario_service._marcar_recibido(sesion, "COMPRA", 10)

    assert compra_actual.estado_recepcion == "RECIBIDA"


def test_marcar_recibido_pedido_inexistente(sesion, pedidos):
    pedidos.buscar_por_id.return_value = None
    with pytest.raises(Conflicto, match="pedido ya no existe"):
        inventario_service._marcar_recibido(sesion, "PEDIDO", 20)


def test_marcar_recibido_pedido_cancelado(sesion, pedidos):
    pedidos.buscar_por_id.return_value = pedido(id_pedido=20, estado="CANCELADO")
    with pytest.raises(Conflicto, match="cancelado o inexistente"):
        inventario_service._marcar_recibido(sesion, "PEDIDO", 20)


def test_marcar_recibido_compra_con_pedido_cancelado(sesion, compras, pedidos):
    compras.buscar_por_id.return_value = compra(id_compra=10, id_pedido=20)
    pedidos.buscar_por_id.return_value = pedido(id_pedido=20, estado="CANCELADO")
    with pytest.raises(Conflicto, match="cancelado o inexistente"):
        inventario_service._marcar_recibido(sesion, "COMPRA", 10)


def test_marcar_recibido_compra_sin_pedido(sesion, compras, pedidos):
    compra_actual = compra(id_compra=10, id_pedido=None)
    compras.buscar_por_id.return_value = compra_actual

    inventario_service._marcar_recibido(sesion, "COMPRA", 10)

    assert compra_actual.estado_recepcion == "RECIBIDA"
    pedidos.buscar_por_id.assert_not_called()
    compras.listar_por_pedido.assert_not_called()


def test_marcar_recibido_pedido_confirma_facturas(sesion, compras, pedidos):
    pedido_actual = pedido(id_pedido=20)
    facturas = [
        compra(id_compra=10, id_pedido=20),
        compra(id_compra=11, id_pedido=20),
    ]
    pedidos.buscar_por_id.return_value = pedido_actual
    compras.listar_por_pedido.return_value = facturas

    inventario_service._marcar_recibido(sesion, "PEDIDO", 20)

    compras.listar_por_pedido.assert_called_once_with(sesion, 20)
    assert pedido_actual.estado == "RECIBIDO"
    assert pedido_actual.estado_recepcion == "RECIBIDA"
    assert all(factura.estado_recepcion == "RECIBIDA" for factura in facturas)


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
