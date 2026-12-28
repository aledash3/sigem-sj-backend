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


@pytest.fixture
def sesion():
    return MagicMock()


@pytest.fixture
def repo():
    with (
        patch(f"{PEDIDOS}.buscar_por_id") as buscar_por_id,
        patch(f"{PEDIDOS}.buscar") as buscar,
        patch(f"{PEDIDOS}.guardar") as guardar,
    ):
        yield SimpleNamespace(
            buscar_por_id=buscar_por_id,
            buscar=buscar,
            guardar=guardar,
        )


@pytest.fixture
def productos():
    with patch(f"{PRODUCTOS}.buscar_por_id") as buscar_por_id:
        yield SimpleNamespace(buscar_por_id=buscar_por_id)


@pytest.fixture
def proveedor():
    with patch(f"{PROVEEDOR}.obtener_activo") as obtener_activo:
        obtener_activo.return_value = SimpleNamespace(id=1)
        yield SimpleNamespace(obtener_activo=obtener_activo)


@pytest.fixture
def bitacora():
    with patch(f"{BITACORA}.registrar") as registrar:
        yield SimpleNamespace(registrar=registrar)


def _integrity(mensaje: str = "uq_pedido_producto") -> IntegrityError:
    return IntegrityError("INSERT", {}, Exception(mensaje))


def _pedido(estado: str = "PENDIENTE") -> SimpleNamespace:
    return SimpleNamespace(id=20, estado=estado, estado_recepcion="PENDIENTE")


def _detalle(
    id_producto: int = 1, cantidad: str = "2", costo: str = "0.80"
) -> SimpleNamespace:
    return SimpleNamespace(
        id_producto=id_producto,
        cantidad=Decimal(cantidad),
        costo_unitario=Decimal(costo),
    )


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


def test_validar_productos(sesion, productos):
    productos.buscar_por_id.return_value = SimpleNamespace(id=1)

    pedido_service._validar_productos(sesion, [_detalle(1, "2", "0.80")])

    productos.buscar_por_id.assert_called_once_with(sesion, 1)


@pytest.mark.parametrize(
    ("cantidad", "costo"),
    [("0", "0.80"), ("-1", "0.80"), ("1", "-0.01")],
)
def test_detalle_invalido(sesion, productos, cantidad, costo):
    with pytest.raises(ErrorNegocio, match="mayor que cero"):
        pedido_service._validar_productos(sesion, [_detalle(1, cantidad, costo)])

    productos.buscar_por_id.assert_not_called()


def test_producto_inexistente(sesion, productos):
    productos.buscar_por_id.return_value = None

    with pytest.raises(NoEncontrado, match="producto 9 no existe"):
        pedido_service._validar_productos(sesion, [_detalle(9, "1", "0.80")])


def test_obtener_pedido(sesion, repo):
    pedido = _pedido()
    repo.buscar_por_id.return_value = pedido

    assert pedido_service.obtener(sesion, 20) is pedido
    repo.buscar_por_id.assert_called_once_with(sesion, 20)


def test_obtener_pedido_inexistente(sesion, repo):
    repo.buscar_por_id.return_value = None

    with pytest.raises(NoEncontrado, match="pedido no existe"):
        pedido_service.obtener(sesion, 99)


def test_buscar_pedidos(sesion, repo):
    repo.buscar.return_value = ["pedido"]

    resultado = pedido_service.buscar(
        sesion, 1, date(2026, 12, 1), date(2026, 12, 31), "PENDIENTE"
    )

    assert resultado == ["pedido"]
    repo.buscar.assert_called_once_with(
        sesion, 1, date(2026, 12, 1), date(2026, 12, 31), "PENDIENTE"
    )


def test_buscar_pedidos_mismo_dia(sesion, repo):
    repo.buscar.return_value = ["pedido"]
    dia = date(2026, 12, 10)

    resultado = pedido_service.buscar(sesion, 1, dia, dia, "PENDIENTE")

    assert resultado == ["pedido"]
    repo.buscar.assert_called_once_with(sesion, 1, dia, dia, "PENDIENTE")


def test_buscar_pedidos_rango_invalido(sesion, repo):
    with pytest.raises(ErrorNegocio, match="fecha inicial debe ser anterior o igual"):
        pedido_service.buscar(
            sesion, None, date(2026, 12, 31), date(2026, 12, 1), None
        )

    repo.buscar.assert_not_called()


def test_crear_pedido_valido(sesion, repo, productos, proveedor):
    productos.buscar_por_id.side_effect = (
        lambda _sesion, id_producto: SimpleNamespace(id=id_producto)
    )

    pedido = pedido_service.registrar(sesion, _entrada(), ACTOR)

    assert isinstance(pedido, PedidoProveedor)
    assert pedido.id_proveedor == 1
    assert pedido.id_usuario == 5
    assert pedido.fecha == date(2026, 12, 10)
    assert len(pedido.detalles) == 2
    assert all(
        isinstance(detalle, DetallePedidoProveedor) for detalle in pedido.detalles
    )
    assert [(d.id_producto, d.cantidad, d.costo_unitario) for d in pedido.detalles] == [
        (1, Decimal(2), Decimal("0.80")),
        (2, Decimal(3), Decimal("1.00")),
    ]
    proveedor.obtener_activo.assert_called_once_with(sesion, 1)
    repo.guardar.assert_called_once_with(sesion, pedido)
    sesion.commit.assert_called_once_with()
    sesion.refresh.assert_called_once_with(pedido)
    sesion.rollback.assert_not_called()


def test_pedido_proveedor_inactivo(sesion, repo, productos, proveedor):
    proveedor.obtener_activo.side_effect = Conflicto("El proveedor está inactivo.")

    with pytest.raises(Conflicto, match="proveedor está inactivo"):
        pedido_service.registrar(sesion, _entrada(), ACTOR)

    productos.buscar_por_id.assert_not_called()
    repo.guardar.assert_not_called()
    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()


def test_pedido_producto_inexistente(sesion, repo, productos, proveedor):
    productos.buscar_por_id.return_value = None

    with pytest.raises(NoEncontrado, match="producto 1 no existe"):
        pedido_service.registrar(sesion, _entrada(), ACTOR)

    repo.guardar.assert_not_called()
    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()


def test_pedido_producto_repetido(sesion, repo, productos, proveedor):
    productos.buscar_por_id.return_value = SimpleNamespace(id=1)
    repo.guardar.side_effect = _integrity()

    with pytest.raises(Conflicto, match="repite un producto"):
        pedido_service.registrar(sesion, _entrada(), ACTOR)

    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()


@pytest.mark.parametrize("estado", ["RECIBIDO", "CANCELADO"])
def test_cambiar_estado_pendiente(sesion, repo, bitacora, estado):
    pedido = _pedido()
    repo.buscar_por_id.return_value = pedido

    resultado = pedido_service.cambiar_estado(
        sesion, 20, PedidoEstadoEntrada(estado=estado), ACTOR
    )

    assert resultado is pedido
    assert pedido.estado == estado
    repo.buscar_por_id.assert_called_once_with(sesion, 20, bloquear=True)
    sesion.flush.assert_called_once_with()
    bitacora.registrar.assert_called_once_with(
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
def test_cambiar_estado_no_pendiente(sesion, repo, bitacora, estado):
    pedido = _pedido(estado=estado)
    repo.buscar_por_id.return_value = pedido

    with pytest.raises(
        Conflicto, match="Solo un pedido pendiente puede cambiar de estado"
    ):
        pedido_service.cambiar_estado(
            sesion, 20, PedidoEstadoEntrada(estado="CANCELADO"), ACTOR
        )

    assert pedido.estado == estado
    sesion.flush.assert_not_called()
    bitacora.registrar.assert_not_called()
    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()


def test_cambiar_estado_inexistente(sesion, repo, bitacora):
    repo.buscar_por_id.return_value = None

    with pytest.raises(NoEncontrado, match="pedido no existe"):
        pedido_service.cambiar_estado(
            sesion, 99, PedidoEstadoEntrada(estado="CANCELADO"), ACTOR
        )

    sesion.flush.assert_not_called()
    bitacora.registrar.assert_not_called()
    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()
