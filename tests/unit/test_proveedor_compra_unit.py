"""Reglas compartidas entre proveedores, pedidos, compras y auditoría."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.repositories import (
    bitacora_repository,
    compra_repository,
    pedido_repository,
    proveedor_repository,
)
from app.schemas.proveedor_schema import (
    PedidoEntrada,
    PedidoEstadoEntrada,
    ProveedorCambios,
    ProveedorEntrada,
)
from app.services import compra_service, pedido_service, proveedor_service
from app.services.errores import Conflicto
from tests.unit.compras.helpers import ACTOR, entrada


@pytest.fixture
def sesion():
    return MagicMock()


def test_editar_solo_plazo_conserva_datos_registrados(sesion):
    datos = ProveedorEntrada(
        ruc="1790000000001",
        razon_social="Distribuidora Andina",
        telefono="0990000000",
        correo="ventas@example.org",
        plazo_pago_dias=30,
    )
    with patch.object(proveedor_repository, "guardar") as guardar:
        proveedor = proveedor_service.registrar(sesion, datos)
    guardar.assert_called_once_with(sesion, proveedor)
    with patch.object(proveedor_repository, "buscar_por_id", return_value=proveedor):
        editado = proveedor_service.editar(sesion, 1, ProveedorCambios(plazo_pago_dias=15))
    assert editado.plazo_pago_dias == 15
    assert (editado.ruc, editado.telefono, editado.correo, editado.razon_social) == (
        datos.ruc,
        datos.telefono,
        datos.correo,
        datos.razon_social,
    )


@pytest.mark.parametrize(
    "servicio,repo", [(pedido_service, pedido_repository), (compra_service, compra_repository)]
)
def test_desactivar_proveedor_impide_nuevas_operaciones(sesion, servicio, repo):
    proveedor = SimpleNamespace(id=1, activo=True)
    datos = entrada()
    if servicio is pedido_service:
        datos = PedidoEntrada(id_proveedor=1, detalles=[d.model_dump() for d in datos.detalles])
    with patch.object(proveedor_repository, "buscar_por_id", return_value=proveedor):
        proveedor_service.editar(sesion, 1, ProveedorCambios(activo=False))
        sesion.reset_mock()
        with patch.object(repo, "guardar") as guardar, pytest.raises(Conflicto, match="inactivo"):
            servicio.registrar(sesion, datos, ACTOR)
    guardar.assert_not_called()
    sesion.rollback.assert_called_once()
    sesion.commit.assert_not_called()


@pytest.mark.parametrize("repo", [pedido_repository, compra_repository])
def test_fallo_de_bitacora_solicita_rollback_sin_commit(sesion, repo):
    registro = SimpleNamespace(estado="PENDIENTE", estado_pago="PENDIENTE")
    with (
        patch.object(repo, "buscar_por_id", return_value=registro) as buscar,
        patch.object(bitacora_repository, "agregar", side_effect=RuntimeError("sin auditoría")),
        pytest.raises(RuntimeError, match="sin auditoría"),
    ):
        if repo is pedido_repository:
            pedido_service.cambiar_estado(sesion, 8, PedidoEstadoEntrada(estado="CANCELADO"), ACTOR)
        else:
            compra_service.pagar(sesion, 8, ACTOR)
    buscar.assert_called_once_with(sesion, 8, bloquear=True)
    sesion.flush.assert_called_once()
    sesion.rollback.assert_called_once()
    sesion.commit.assert_not_called()
    sesion.refresh.assert_not_called()
