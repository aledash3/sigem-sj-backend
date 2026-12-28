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


def test_registrar_proveedor():
    sesion = MagicMock()
    with patch(f"{REPO}.guardar") as guardar:
        proveedor = proveedor_service.registrar(sesion, _entrada())

    assert isinstance(proveedor, Proveedor)
    assert proveedor.ruc == "1790000000001"
    assert proveedor.razon_social == "Distribuidora Andina"
    assert proveedor.telefono == "0990000000"
    assert proveedor.correo == "ventas@example.org"
    assert proveedor.plazo_pago_dias == 30
    guardar.assert_called_once_with(sesion, proveedor)
    sesion.commit.assert_called_once_with()
    sesion.refresh.assert_called_once_with(proveedor)
    sesion.rollback.assert_not_called()


def test_registrar_ruc_duplicado():
    sesion = MagicMock()
    with (
        patch(f"{REPO}.guardar", side_effect=_integrity("uq_proveedor_ruc")),
        pytest.raises(Conflicto, match="Ya existe un proveedor con ese RUC"),
    ):
        proveedor_service.registrar(sesion, _entrada())

    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()


def test_error_integridad():
    sesion = MagicMock()
    with (
        patch(f"{REPO}.guardar", side_effect=_integrity("otra_restriccion")),
        pytest.raises(IntegrityError),
    ):
        proveedor_service.registrar(sesion, _entrada())

    sesion.rollback.assert_called_once_with()
    sesion.commit.assert_not_called()
    sesion.refresh.assert_not_called()


def test_obtener_proveedor():
    sesion = MagicMock()
    proveedor = _proveedor()
    with patch(f"{REPO}.buscar_por_id", return_value=proveedor) as buscar:
        assert proveedor_service.obtener(sesion, 1) is proveedor
    buscar.assert_called_once_with(sesion, 1)

    with (
        patch(f"{REPO}.buscar_por_id", return_value=None),
        pytest.raises(NoEncontrado, match="proveedor no existe"),
    ):
        proveedor_service.obtener(sesion, 99)


def test_obtener_proveedor_activo():
    sesion = MagicMock()
    activo = _proveedor()
    inactivo = _proveedor(activo=False)
    with patch(f"{REPO}.buscar_por_id", side_effect=[activo, inactivo, None]):
        assert proveedor_service.obtener_activo(sesion, 1) is activo
        with pytest.raises(Conflicto, match="proveedor está inactivo"):
            proveedor_service.obtener_activo(sesion, 1)
        with pytest.raises(NoEncontrado, match="proveedor no existe"):
            proveedor_service.obtener_activo(sesion, 99)


def test_buscar_proveedores():
    sesion = MagicMock()
    with patch(f"{REPO}.buscar", return_value=["proveedor"]) as buscar:
        resultado = proveedor_service.buscar(sesion, "andina", True)

    assert resultado == ["proveedor"]
    buscar.assert_called_once_with(sesion, "andina", True)


def test_editar_proveedor():
    sesion = MagicMock()
    proveedor = _proveedor()
    with patch(f"{REPO}.buscar_por_id", return_value=proveedor):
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


def test_editar_inexistente():
    sesion = MagicMock()
    with (
        patch(f"{REPO}.buscar_por_id", return_value=None),
        pytest.raises(NoEncontrado, match="proveedor no existe"),
    ):
        proveedor_service.editar(sesion, 99, ProveedorCambios(telefono="0980000000"))

    sesion.flush.assert_not_called()
    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()


def test_editar_ruc_duplicado():
    sesion = MagicMock()
    sesion.flush.side_effect = _integrity("uq_proveedor_ruc")
    proveedor = _proveedor()
    with (
        patch(f"{REPO}.buscar_por_id", return_value=proveedor),
        pytest.raises(Conflicto, match="Ya existe un proveedor con ese RUC"),
    ):
        proveedor_service.editar(
            sesion, 1, ProveedorCambios(ruc="1790000000002")
        )

    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()
