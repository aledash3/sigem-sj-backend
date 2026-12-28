from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from tests.unit.compras.helpers import (
    BITACORA,
    COMPRAS,
    MOMENTO,
    PEDIDOS,
    PRODUCTOS,
    PROVEEDOR,
    producto,
)


@pytest.fixture
def sesion():
    return MagicMock()


@pytest.fixture
def compras():
    with (
        patch(f"{COMPRAS}.buscar_por_id") as buscar_por_id,
        patch(f"{COMPRAS}.buscar") as buscar,
        patch(f"{COMPRAS}.guardar") as guardar,
        patch(f"{COMPRAS}.listar_por_pedido") as listar_por_pedido,
    ):
        listar_por_pedido.return_value = []
        yield SimpleNamespace(
            buscar_por_id=buscar_por_id,
            buscar=buscar,
            guardar=guardar,
            listar_por_pedido=listar_por_pedido,
        )


@pytest.fixture
def pedidos():
    with patch(f"{PEDIDOS}.buscar_por_id") as buscar_por_id:
        yield SimpleNamespace(buscar_por_id=buscar_por_id)


@pytest.fixture
def productos():
    with patch(f"{PRODUCTOS}.buscar_por_id") as buscar_por_id:
        buscar_por_id.side_effect = lambda _sesion, id_producto: producto(id_producto)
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


@pytest.fixture
def reloj():
    with patch("app.services.compra_service.datetime") as reloj:
        reloj.now.return_value = MOMENTO
        yield reloj
