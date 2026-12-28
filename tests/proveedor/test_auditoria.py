"""La operación y su auditoría deben persistir juntas."""

from unittest.mock import patch

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.proveedor import CompraProveedor, PedidoProveedor
from app.models.usuario import Usuario
from app.repositories import bitacora_repository
from app.schemas.proveedor_schema import PedidoEstadoEntrada
from app.services import compra_service, pedido_service
from tests.conftest import ADMIN

from .apoyo import COMPRAS, PEDIDOS, crear_proveedor, detalle

pytestmark = pytest.mark.anyio


@pytest.fixture
async def datos(cliente, admin, producto):
    proveedor = await crear_proveedor(cliente, admin)
    return {"id_proveedor": proveedor["id"], "detalles": [detalle(producto, "2", "0.80")]}


async def test_cancelacion_sin_auditoria_conserva_pedido_pendiente(motor, cliente, admin, datos):
    respuesta = await cliente.post(PEDIDOS, headers=admin, json=datos)
    assert respuesta.status_code == 201, respuesta.text
    pedido_id = respuesta.json()["id"]
    assert respuesta.json()["estado"] == "PENDIENTE"

    with Session(motor) as sesion:
        actor = sesion.scalar(select(Usuario).where(Usuario.correo == ADMIN["correo"]))
        cambio = PedidoEstadoEntrada(estado="CANCELADO")
        with (
            patch.object(bitacora_repository, "agregar", side_effect=RuntimeError("sin auditoría")),
            pytest.raises(RuntimeError, match="sin auditoría"),
        ):
            pedido_service.cambiar_estado(sesion, pedido_id, cambio, actor)
        assert not sesion.in_transaction()

    with Session(motor) as verificacion:
        assert verificacion.get(PedidoProveedor, pedido_id).estado == "PENDIENTE"


async def test_pago_sin_auditoria_conserva_factura_pendiente(motor, cliente, admin, datos):
    respuesta = await cliente.post(COMPRAS, headers=admin, json=datos | {"numero": "F-001"})
    assert respuesta.status_code == 201, respuesta.text
    compra_id = respuesta.json()["id"]
    assert respuesta.json()["estado_pago"] == "PENDIENTE"

    with Session(motor) as sesion:
        actor = sesion.scalar(select(Usuario).where(Usuario.correo == ADMIN["correo"]))
        with (
            patch.object(bitacora_repository, "agregar", side_effect=RuntimeError("sin auditoría")),
            pytest.raises(RuntimeError, match="sin auditoría"),
        ):
            compra_service.pagar(sesion, compra_id, actor)
        assert not sesion.in_transaction()

    with Session(motor) as verificacion:
        compra = verificacion.get(CompraProveedor, compra_id)
        assert compra.estado_pago == "PENDIENTE"
        assert compra.fecha_pago is None
