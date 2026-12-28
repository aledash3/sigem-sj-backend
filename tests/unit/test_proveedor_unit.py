"""Pruebas unitarias aisladas de proveedores (sin base de datos)."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.proveedor import Proveedor
from app.schemas.proveedor_schema import ProveedorCambios, ProveedorEntrada
from app.services import proveedor_service
from app.services.errores import Conflicto, NoEncontrado

REPO = "app.services.proveedor_service.proveedor_repository"


@pytest.fixture
def sesion():
    return MagicMock()


@pytest.fixture
def repo():
    with (
        patch(f"{REPO}.guardar") as guardar,
        patch(f"{REPO}.buscar_por_id") as buscar_por_id,
        patch(f"{REPO}.buscar") as buscar,
    ):
        yield SimpleNamespace(
            guardar=guardar,
            buscar_por_id=buscar_por_id,
            buscar=buscar,
        )


def _integrity(mensaje: str) -> IntegrityError:
    return IntegrityError("INSERT", {}, Exception(mensaje))


def _entrada(**cambios) -> ProveedorEntrada:
    datos = {
        "ruc": "1790000000001",
        "razon_social": "Distribuidora Andina",
        "telefono": "0990000000",
        "correo": "ventas@example.org",
        "plazo_pago_dias": 30,
    }
    return ProveedorEntrada(**(datos | cambios))


def _proveedor(activo: bool = True) -> SimpleNamespace:
    return SimpleNamespace(
        id=1,
        ruc="1790000000001",
        razon_social="Distribuidora Andina",
        telefono="0990000000",
        correo="ventas@example.org",
        plazo_pago_dias=30,
        activo=activo,
    )


def test_registrar_proveedor(sesion, repo):
    proveedor = proveedor_service.registrar(sesion, _entrada())

    assert isinstance(proveedor, Proveedor)
    assert proveedor.ruc == "1790000000001"
    assert proveedor.razon_social == "Distribuidora Andina"
    assert proveedor.telefono == "0990000000"
    assert proveedor.correo == "ventas@example.org"
    assert proveedor.plazo_pago_dias == 30
    repo.guardar.assert_called_once_with(sesion, proveedor)
    sesion.commit.assert_called_once_with()
    sesion.refresh.assert_called_once_with(proveedor)
    sesion.rollback.assert_not_called()


def test_registrar_ruc_duplicado(sesion, repo):
    repo.guardar.side_effect = _integrity("uq_proveedor_ruc")

    with pytest.raises(Conflicto, match="Ya existe un proveedor con ese RUC"):
        proveedor_service.registrar(sesion, _entrada())

    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()


def test_registrar_error_integridad(sesion, repo):
    repo.guardar.side_effect = _integrity("otra_restriccion")

    with pytest.raises(IntegrityError):
        proveedor_service.registrar(sesion, _entrada())

    sesion.rollback.assert_called_once_with()
    sesion.commit.assert_not_called()
    sesion.refresh.assert_not_called()


def test_obtener_proveedor(sesion, repo):
    proveedor = _proveedor()
    repo.buscar_por_id.return_value = proveedor

    assert proveedor_service.obtener(sesion, 1) is proveedor
    repo.buscar_por_id.assert_called_once_with(sesion, 1)


def test_obtener_proveedor_inexistente(sesion, repo):
    repo.buscar_por_id.return_value = None

    with pytest.raises(NoEncontrado, match="proveedor no existe"):
        proveedor_service.obtener(sesion, 99)


def test_obtener_proveedor_activo(sesion, repo):
    activo = _proveedor()
    repo.buscar_por_id.return_value = activo

    assert proveedor_service.obtener_activo(sesion, 1) is activo
    repo.buscar_por_id.assert_called_once_with(sesion, 1)


def test_obtener_proveedor_inactivo(sesion, repo):
    repo.buscar_por_id.return_value = _proveedor(activo=False)

    with pytest.raises(Conflicto, match="proveedor está inactivo"):
        proveedor_service.obtener_activo(sesion, 1)


def test_obtener_activo_inexistente(sesion, repo):
    repo.buscar_por_id.return_value = None

    with pytest.raises(NoEncontrado, match="proveedor no existe"):
        proveedor_service.obtener_activo(sesion, 99)


def test_buscar_proveedores(sesion, repo):
    repo.buscar.return_value = ["proveedor"]

    resultado = proveedor_service.buscar(sesion, "andina", True)

    assert resultado == ["proveedor"]
    repo.buscar.assert_called_once_with(sesion, "andina", True)


def test_editar_proveedor(sesion, repo):
    proveedor = _proveedor()
    repo.buscar_por_id.return_value = proveedor

    editado = proveedor_service.editar(
        sesion, 1, ProveedorCambios(telefono="0980000000", activo=False)
    )

    assert editado is proveedor
    assert proveedor.telefono == "0980000000"
    assert proveedor.activo is False
    assert proveedor.razon_social == "Distribuidora Andina"
    assert proveedor.plazo_pago_dias == 30
    sesion.flush.assert_called_once_with()
    sesion.commit.assert_called_once_with()
    sesion.refresh.assert_called_once_with(proveedor)
    sesion.rollback.assert_not_called()


def test_editar_proveedor_inexistente(sesion, repo):
    repo.buscar_por_id.return_value = None

    with pytest.raises(NoEncontrado, match="proveedor no existe"):
        proveedor_service.editar(sesion, 99, ProveedorCambios(telefono="0980000000"))

    sesion.flush.assert_not_called()
    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()


def test_editar_ruc_duplicado(sesion, repo):
    repo.buscar_por_id.return_value = _proveedor()
    sesion.flush.side_effect = _integrity("uq_proveedor_ruc")

    with pytest.raises(Conflicto, match="Ya existe un proveedor con ese RUC"):
        proveedor_service.editar(sesion, 1, ProveedorCambios(ruc="1790000000002"))

    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()
