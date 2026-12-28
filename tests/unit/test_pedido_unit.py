"""Pruebas unitarias aisladas de pedidos a proveedores (sin base de datos)."""

from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.proveedor import DetallePedidoProveedor, PedidoProveedor
from app.schemas.proveedor_schema import PedidoEntrada, PedidoEstadoEntrada
from app.services import pedido_service
from app.services.errores import Conflicto, ErrorNegocio, NoEncontrado

PEDIDOS = "app.services.pedido_service.pedido_repository"
PRODUCTOS = "app.services.pedido_service.producto_repository"
PROVEEDOR = "app.services.pedido_service.proveedor_service"
BITACORA = "app.services.pedido_service.bitacora_service"
ACTOR = SimpleNamespace(id=5)


def _integrity(mensaje: str = "uq_pedido_producto") -> IntegrityError:
    return IntegrityError("INSERT", {}, Exception(mensaje))


def _pedido(estado: str = "PENDIENTE") -> SimpleNamespace:
    return SimpleNamespace(id=20, estado=estado, estado_recepcion="PENDIENTE")


def _entrada(**cambios) -> PedidoEntrada:
    datos = {
        "id_proveedor": 1,
        "fecha": date(2026, 12, 10),
        "detalles": [
            {"id_producto": 1, "cantidad": "2", "costo_unitario": "0.80"},
            {"id_producto": 2, "cantidad": "3", "costo_unitario": "1.00"},
        ],
    }
    return PedidoEntrada(**(datos | cambios))


def test_validar_productos():
    sesion = MagicMock()
    detalles = [SimpleNamespace(id_producto=1, cantidad=Decimal(2), costo_unitario=Decimal("0.80"))]
    with patch(f"{PRODUCTOS}.buscar_por_id", return_value=SimpleNamespace(id=1)) as buscar:
        pedido_service._validar_productos(sesion, detalles)

    buscar.assert_called_once_with(sesion, 1)


@pytest.mark.parametrize(
    "detalle",
    [
        SimpleNamespace(id_producto=1, cantidad=Decimal(0), costo_unitario=Decimal("0.80")),
        SimpleNamespace(id_producto=1, cantidad=Decimal(-1), costo_unitario=Decimal("0.80")),
        SimpleNamespace(id_producto=1, cantidad=Decimal(1), costo_unitario=Decimal("-0.01")),
    ],
)
def test_detalle_invalido(detalle):
    with (
        patch(f"{PRODUCTOS}.buscar_por_id") as buscar,
        pytest.raises(ErrorNegocio, match="mayor que cero"),
    ):
        pedido_service._validar_productos(MagicMock(), [detalle])

    buscar.assert_not_called()


def test_producto_inexistente():
    detalle = SimpleNamespace(id_producto=9, cantidad=Decimal(1), costo_unitario=Decimal("0.80"))
    with (
        patch(f"{PRODUCTOS}.buscar_por_id", return_value=None),
        pytest.raises(NoEncontrado, match="producto 9 no existe"),
    ):
        pedido_service._validar_productos(MagicMock(), [detalle])


def test_obtener_pedido():
    sesion = MagicMock()
    pedido = _pedido()
    with patch(f"{PEDIDOS}.buscar_por_id", return_value=pedido) as buscar:
        assert pedido_service.obtener(sesion, 20) is pedido
    buscar.assert_called_once_with(sesion, 20)

    with (
        patch(f"{PEDIDOS}.buscar_por_id", return_value=None),
        pytest.raises(NoEncontrado, match="pedido no existe"),
    ):
        pedido_service.obtener(sesion, 99)


def test_buscar_pedidos():
    sesion = MagicMock()
    with patch(f"{PEDIDOS}.buscar", return_value=["pedido"]) as buscar:
        resultado = pedido_service.buscar(
            sesion, 1, date(2026, 12, 1), date(2026, 12, 31), "PENDIENTE"
        )

    assert resultado == ["pedido"]
    buscar.assert_called_once_with(
        sesion, 1, date(2026, 12, 1), date(2026, 12, 31), "PENDIENTE"
    )


def test_buscar_pedidos_rango_invalido():
    sesion = MagicMock()
    with (
        patch(f"{PEDIDOS}.buscar") as buscar,
        pytest.raises(ErrorNegocio, match="fecha inicial debe ser anterior o igual"),
    ):
        pedido_service.buscar(sesion, None, date(2026, 12, 31), date(2026, 12, 1), None)

    buscar.assert_not_called()


def test_crear_pedido_valido():
    sesion = MagicMock()
    with (
        patch(f"{PROVEEDOR}.obtener_activo", return_value=SimpleNamespace(id=1)) as proveedor,
        patch(
            f"{PRODUCTOS}.buscar_por_id",
            side_effect=lambda _sesion, id_producto: SimpleNamespace(id=id_producto),
        ),
        patch(f"{PEDIDOS}.guardar") as guardar,
    ):
        pedido = pedido_service.registrar(sesion, _entrada(), ACTOR)

    assert isinstance(pedido, PedidoProveedor)
    assert pedido.id_proveedor == 1
    assert pedido.id_usuario == 5
    assert pedido.fecha == date(2026, 12, 10)
    assert len(pedido.detalles) == 2
    assert all(isinstance(detalle, DetallePedidoProveedor) for detalle in pedido.detalles)
    assert [(d.id_producto, d.cantidad, d.costo_unitario) for d in pedido.detalles] == [
        (1, Decimal(2), Decimal("0.80")),
        (2, Decimal(3), Decimal("1.00")),
    ]
    proveedor.assert_called_once_with(sesion, 1)
    guardar.assert_called_once_with(sesion, pedido)
    sesion.commit.assert_called_once_with()
    sesion.refresh.assert_called_once_with(pedido)
    sesion.rollback.assert_not_called()


def test_pedido_proveedor_inactivo():
    sesion = MagicMock()
    with (
        patch(
            f"{PROVEEDOR}.obtener_activo",
            side_effect=Conflicto("El proveedor está inactivo."),
        ),
        patch(f"{PRODUCTOS}.buscar_por_id") as buscar_producto,
        patch(f"{PEDIDOS}.guardar") as guardar,
        pytest.raises(Conflicto, match="proveedor está inactivo"),
    ):
        pedido_service.registrar(sesion, _entrada(), ACTOR)

    buscar_producto.assert_not_called()
    guardar.assert_not_called()
    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()


def test_pedido_producto_inexistente():
    sesion = MagicMock()
    with (
        patch(f"{PROVEEDOR}.obtener_activo", return_value=SimpleNamespace(id=1)),
        patch(f"{PRODUCTOS}.buscar_por_id", return_value=None),
        patch(f"{PEDIDOS}.guardar") as guardar,
        pytest.raises(NoEncontrado, match="producto 1 no existe"),
    ):
        pedido_service.registrar(sesion, _entrada(), ACTOR)

    guardar.assert_not_called()
    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()


def test_pedido_producto_repetido():
    sesion = MagicMock()
    with (
        patch(f"{PROVEEDOR}.obtener_activo", return_value=SimpleNamespace(id=1)),
        patch(f"{PRODUCTOS}.buscar_por_id", return_value=SimpleNamespace(id=1)),
        patch(f"{PEDIDOS}.guardar", side_effect=_integrity()),
        pytest.raises(Conflicto, match="repite un producto"),
    ):
        pedido_service.registrar(sesion, _entrada(), ACTOR)

    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()


@pytest.mark.parametrize("estado", ["RECIBIDO", "CANCELADO"])
def test_cambiar_estado_pendiente(estado):
    sesion = MagicMock()
    pedido = _pedido()
    with (
        patch(f"{PEDIDOS}.buscar_por_id", return_value=pedido) as buscar,
        patch(f"{BITACORA}.registrar") as registrar,
    ):
        resultado = pedido_service.cambiar_estado(
            sesion, 20, PedidoEstadoEntrada(estado=estado), ACTOR
        )

    assert resultado is pedido
    assert pedido.estado == estado
    buscar.assert_called_once_with(sesion, 20, bloquear=True)
    sesion.flush.assert_called_once_with()
    registrar.assert_called_once_with(
        sesion,
        5,
        "pedido_proveedor",
        "CAMBIAR_ESTADO",
        {"estado": "PENDIENTE"},
        {"estado": estado},
    )
    sesion.commit.assert_called_once_with()
    sesion.refresh.assert_called_once_with(pedido)
    sesion.rollback.assert_not_called()


@pytest.mark.parametrize("estado", ["RECIBIDO", "CANCELADO"])
def test_cambiar_estado_no_pendiente(estado):
    sesion = MagicMock()
    pedido = _pedido(estado=estado)
    with (
        patch(f"{PEDIDOS}.buscar_por_id", return_value=pedido),
        patch(f"{BITACORA}.registrar") as registrar,
        pytest.raises(Conflicto, match="Solo un pedido pendiente puede cambiar de estado"),
    ):
        pedido_service.cambiar_estado(
            sesion, 20, PedidoEstadoEntrada(estado="CANCELADO"), ACTOR
        )

    assert pedido.estado == estado
    sesion.flush.assert_not_called()
    registrar.assert_not_called()
    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()


def test_cambiar_estado_inexistente():
    sesion = MagicMock()
    with (
        patch(f"{PEDIDOS}.buscar_por_id", return_value=None),
        patch(f"{BITACORA}.registrar") as registrar,
        pytest.raises(NoEncontrado, match="pedido no existe"),
    ):
        pedido_service.cambiar_estado(
            sesion, 99, PedidoEstadoEntrada(estado="CANCELADO"), ACTOR
        )

    sesion.flush.assert_not_called()
    registrar.assert_not_called()
    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()
