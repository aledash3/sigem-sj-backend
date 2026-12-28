"""Validación y confirmación de los documentos de recepción."""

from decimal import Decimal

import pytest

from app.services import inventario_service
from app.services.errores import Conflicto, NoEncontrado
from tests.unit.inventario.helpers import (
    compra,
    detalle,
    pedido,
)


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
