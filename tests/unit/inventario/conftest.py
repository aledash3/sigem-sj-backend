from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from tests.unit.inventario.helpers import (
    BITACORA,
    COMPRA,
    HOY,
    LOTE,
    MOV,
    PARAM,
    PEDIDO,
    PROD,
    integrity,
    producto,
)


@pytest.fixture
def sesion():
    return MagicMock()


@pytest.fixture
def hoy():
    with patch("app.services.inventario_service._hoy_ecuador", return_value=HOY) as reloj:
        yield reloj


@pytest.fixture
def productos():
    with (
        patch(f"{PROD}.buscar_por_id_bloqueado") as buscar_por_id_bloqueado,
        patch(f"{PROD}.buscar_por_codigo_barras") as buscar_por_codigo_barras,
        patch(f"{PROD}.bajo_minimo") as bajo_minimo,
    ):
        yield SimpleNamespace(
            buscar_por_id_bloqueado=buscar_por_id_bloqueado,
            buscar_por_codigo_barras=buscar_por_codigo_barras,
            bajo_minimo=bajo_minimo,
        )


@pytest.fixture
def lotes():
    with (
        patch(f"{LOTE}.buscar_por_id") as buscar_por_id,
        patch(f"{LOTE}.buscar_por_codigo") as buscar_por_codigo,
        patch(f"{LOTE}.disponibles_fefo") as disponibles_fefo,
        patch(f"{LOTE}.guardar") as guardar,
        patch(f"{LOTE}.listar") as listar,
        patch(f"{LOTE}.por_vencer") as por_vencer,
    ):
        yield SimpleNamespace(
            buscar_por_id=buscar_por_id,
            buscar_por_codigo=buscar_por_codigo,
            disponibles_fefo=disponibles_fefo,
            guardar=guardar,
            listar=listar,
            por_vencer=por_vencer,
        )


@pytest.fixture
def movimientos():
    with (
        patch(f"{MOV}.guardar") as guardar,
        patch(f"{MOV}.buscar_por_id") as buscar_por_id,
        patch(f"{MOV}.salida_por_referencia") as salida_por_referencia,
        patch(f"{MOV}.total_reintegrado") as total_reintegrado,
        patch(f"{MOV}.listar") as listar,
    ):
        yield SimpleNamespace(
            guardar=guardar,
            buscar_por_id=buscar_por_id,
            salida_por_referencia=salida_por_referencia,
            total_reintegrado=total_reintegrado,
            listar=listar,
        )


@pytest.fixture
def compras():
    with (
        patch(f"{COMPRA}.buscar_id_pedido") as buscar_id_pedido,
        patch(f"{COMPRA}.buscar_por_id") as buscar_por_id,
        patch(f"{COMPRA}.listar_por_pedido") as listar_por_pedido,
    ):
        yield SimpleNamespace(
            buscar_id_pedido=buscar_id_pedido,
            buscar_por_id=buscar_por_id,
            listar_por_pedido=listar_por_pedido,
        )


@pytest.fixture
def pedidos():
    with patch(f"{PEDIDO}.buscar_por_id") as buscar_por_id:
        yield SimpleNamespace(buscar_por_id=buscar_por_id)


@pytest.fixture
def bitacora():
    with patch(f"{BITACORA}.registrar") as registrar:
        yield SimpleNamespace(registrar=registrar)


@pytest.fixture
def parametros():
    with patch(f"{PARAM}.valor") as valor:
        yield SimpleNamespace(valor=valor)


@pytest.fixture
def codigo_duplicado(productos):
    def preparar(codigo: str):
        actual = producto(id_producto=7, codigo_barras=None)
        productos.buscar_por_id_bloqueado.return_value = actual
        productos.buscar_por_codigo_barras.return_value = producto(
            id_producto=8, codigo_barras=codigo
        )
        return actual

    return preparar


@pytest.fixture
def conflicto_codigo_barras(sesion, productos):
    sesion.flush.side_effect = integrity("producto.codigo_barras")
    actual = producto(id_producto=7, codigo_barras=None)
    productos.buscar_por_id_bloqueado.return_value = actual
    productos.buscar_por_codigo_barras.return_value = None
    return actual
