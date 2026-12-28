"""Vinculación de una factura con el pedido de origen."""

from decimal import Decimal

import pytest

from app.services import compra_service
from app.services.errores import Conflicto, NoEncontrado
from tests.unit.compras.helpers import (
    ACTOR,
    compra,
    detalle,
    entrada,
    pedido,
)


def test_pedido_inexistente(sesion, proveedor, productos, compras, pedidos):
    pedidos.buscar_por_id.return_value = None

    with pytest.raises(NoEncontrado, match="pedido no existe"):
        compra_service.registrar(sesion, entrada(id_pedido=20), ACTOR)

    pedidos.buscar_por_id.assert_called_once_with(sesion, 20, bloquear=True)
    productos.buscar_por_id.assert_not_called()
    compras.guardar.assert_not_called()
    sesion.rollback.assert_called_once_with()


def test_pedido_de_otro_proveedor(sesion, proveedor, productos, compras, pedidos):
    pedidos.buscar_por_id.return_value = pedido(id_proveedor=2)

    with pytest.raises(Conflicto, match="pedido pertenece a otro proveedor"):
        compra_service.registrar(sesion, entrada(id_pedido=20), ACTOR)

    compras.listar_por_pedido.assert_not_called()
    productos.buscar_por_id.assert_not_called()
    compras.guardar.assert_not_called()
    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()


def test_pedido_cancelado(sesion, proveedor, productos, compras, pedidos):
    pedidos.buscar_por_id.return_value = pedido(estado="CANCELADO")

    with pytest.raises(Conflicto, match="No se puede facturar un pedido cancelado"):
        compra_service.registrar(sesion, entrada(id_pedido=20), ACTOR)

    compras.listar_por_pedido.assert_not_called()
    compras.guardar.assert_not_called()
    sesion.rollback.assert_called_once_with()


@pytest.mark.parametrize(
    ("estado", "estado_recepcion"),
    [("RECIBIDO", "PENDIENTE"), ("PENDIENTE", "RECIBIDA")],
)
def test_pedido_ya_recibido(
    sesion, proveedor, productos, compras, pedidos, estado, estado_recepcion
):
    pedidos.buscar_por_id.return_value = pedido(
        estado=estado, estado_recepcion=estado_recepcion
    )

    with pytest.raises(Conflicto, match="ya fue recibido; no admite otra factura"):
        compra_service.registrar(sesion, entrada(id_pedido=20), ACTOR)

    compras.listar_por_pedido.assert_not_called()
    compras.guardar.assert_not_called()
    sesion.rollback.assert_called_once_with()


def test_pedido_con_factura(sesion, proveedor, productos, compras, pedidos):
    pedidos.buscar_por_id.return_value = pedido()
    compras.listar_por_pedido.return_value = [compra()]

    with pytest.raises(Conflicto, match="pedido ya tiene una factura asociada"):
        compra_service.registrar(sesion, entrada(id_pedido=20), ACTOR)

    compras.listar_por_pedido.assert_called_once_with(sesion, 20)
    productos.buscar_por_id.assert_not_called()
    compras.guardar.assert_not_called()
    sesion.rollback.assert_called_once_with()


def test_pedido_no_coincide(sesion, proveedor, productos, compras, pedidos):
    pedidos.buscar_por_id.return_value = pedido(detalles=[detalle(1, "2")])

    with pytest.raises(Conflicto, match="deben coincidir con el pedido"):
        compra_service.registrar(sesion, entrada(id_pedido=20), ACTOR)

    productos.buscar_por_id.assert_not_called()
    compras.guardar.assert_not_called()
    sesion.rollback.assert_called_once_with()


def test_compra_pedido_valido(sesion, proveedor, productos, compras, pedidos):
    pedido_actual = pedido(
        detalles=[detalle(2, "3", "1.00"), detalle(1, "2", "0.80")]
    )
    pedidos.buscar_por_id.return_value = pedido_actual

    compra_registrada = compra_service.registrar(
        sesion, entrada(id_pedido=20), ACTOR
    )

    assert compra_registrada.id_pedido == 20
    assert compra_registrada.subtotal == Decimal("4.60")
    assert compra_registrada.valor_iva == Decimal("0.69")
    assert compra_registrada.monto_total == Decimal("5.29")
    pedidos.buscar_por_id.assert_called_once_with(sesion, 20, bloquear=True)
    compras.listar_por_pedido.assert_called_once_with(sesion, 20)
    compras.guardar.assert_called_once_with(sesion, compra_registrada)
    sesion.commit.assert_called_once_with()
    sesion.refresh.assert_called_once_with(compra_registrada)
    sesion.rollback.assert_not_called()
