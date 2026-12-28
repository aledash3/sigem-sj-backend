"""Asignación y generación de códigos de barras."""

import pytest

from app.schemas.inventario_schema import CodigoBarrasEntrada
from app.services import inventario_service
from app.services.errores import Conflicto, NoEncontrado
from tests.unit.inventario.helpers import ACTOR, producto


def test_generar_ean13():
    assert inventario_service._generar_ean13(1) == "2000000000015"
    assert inventario_service._generar_ean13(7) == "2000000000077"
    codigos = [inventario_service._generar_ean13(id_producto) for id_producto in range(1, 6)]
    assert len(set(codigos)) == 5
    assert all(len(codigo) == 13 and codigo.isdigit() for codigo in codigos)


def test_asignar_codigo_explicito(sesion, productos, bitacora):
    producto_actual = producto(id_producto=7, codigo_barras=None)
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    productos.buscar_por_codigo_barras.return_value = None

    resultado = inventario_service.asignar_codigo_barras(
        sesion, 7, CodigoBarrasEntrada(codigo="7861234567890"), ACTOR
    )

    assert resultado is producto_actual
    assert producto_actual.codigo_barras == "7861234567890"
    productos.buscar_por_codigo_barras.assert_called_once_with(sesion, "7861234567890")
    sesion.flush.assert_called_once_with()
    sesion.commit.assert_called_once_with()
    sesion.rollback.assert_not_called()
    sesion.refresh.assert_called_once_with(producto_actual)
    bitacora.registrar.assert_called_once_with(
        sesion,
        5,
        "producto",
        "ASIGNAR_CODIGO_BARRAS",
        {"id": 7, "codigo_barras": None},
        {"id": 7, "codigo_barras": "7861234567890"},
    )


def test_asignar_codigo_genera_interno(sesion, productos, bitacora):
    producto_actual = producto(id_producto=7, codigo_barras=None)
    generado = inventario_service._generar_ean13(7)
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    productos.buscar_por_codigo_barras.return_value = None

    inventario_service.asignar_codigo_barras(
        sesion, 7, CodigoBarrasEntrada(), ACTOR
    )

    assert producto_actual.codigo_barras == generado
    productos.buscar_por_codigo_barras.assert_called_once_with(sesion, generado)
    sesion.flush.assert_called_once_with()
    sesion.commit.assert_called_once_with()
    sesion.refresh.assert_called_once_with(producto_actual)
    bitacora.registrar.assert_called_once_with(
        sesion,
        5,
        "producto",
        "ASIGNAR_CODIGO_BARRAS",
        {"id": 7, "codigo_barras": None},
        {"id": 7, "codigo_barras": generado},
    )


def test_asignar_codigo_existente_sin_regenerar(sesion, productos, bitacora):
    producto_actual = producto(id_producto=7, codigo_barras="1111111111111")
    productos.buscar_por_id_bloqueado.return_value = producto_actual

    with pytest.raises(Conflicto, match="ya tiene un código de barras"):
        inventario_service.asignar_codigo_barras(
            sesion, 7, CodigoBarrasEntrada(), ACTOR
        )

    productos.buscar_por_codigo_barras.assert_not_called()
    bitacora.registrar.assert_not_called()
    sesion.flush.assert_not_called()
    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    assert producto_actual.codigo_barras == "1111111111111"


def test_asignar_codigo_regenera(sesion, productos, bitacora):
    producto_actual = producto(id_producto=7, codigo_barras="1111111111111")
    generado = inventario_service._generar_ean13(7)
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    productos.buscar_por_codigo_barras.return_value = producto_actual

    inventario_service.asignar_codigo_barras(
        sesion, 7, CodigoBarrasEntrada(regenerar=True), ACTOR
    )

    assert producto_actual.codigo_barras == generado
    productos.buscar_por_codigo_barras.assert_called_once_with(sesion, generado)
    bitacora.registrar.assert_called_once_with(
        sesion,
        5,
        "producto",
        "ASIGNAR_CODIGO_BARRAS",
        {"id": 7, "codigo_barras": "1111111111111"},
        {"id": 7, "codigo_barras": generado},
    )
    sesion.commit.assert_called_once_with()
    sesion.refresh.assert_called_once_with(producto_actual)


def test_asignar_codigo_producto_inexistente(sesion, productos):
    productos.buscar_por_id_bloqueado.return_value = None
    with pytest.raises(NoEncontrado, match="producto no existe"):
        inventario_service.asignar_codigo_barras(
            sesion, 99, CodigoBarrasEntrada(codigo="7861234567890"), ACTOR
        )

    sesion.rollback.assert_called_once_with()
    sesion.commit.assert_not_called()


def test_asignar_codigo_producto_inactivo(sesion, productos):
    productos.buscar_por_id_bloqueado.return_value = producto(
        id_producto=7, activo=False
    )
    with pytest.raises(Conflicto, match="producto inactivo"):
        inventario_service.asignar_codigo_barras(
            sesion, 7, CodigoBarrasEntrada(codigo="7861234567890"), ACTOR
        )

    productos.buscar_por_codigo_barras.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.commit.assert_not_called()


def test_asignar_codigo_duplicado(sesion, productos, codigo_duplicado, bitacora):
    producto_actual = codigo_duplicado("7861234567890")

    with pytest.raises(Conflicto, match="Ya existe un producto con ese código de barras"):
        inventario_service.asignar_codigo_barras(
            sesion, 7, CodigoBarrasEntrada(codigo="7861234567890"), ACTOR
        )

    assert producto_actual.codigo_barras is None
    bitacora.registrar.assert_not_called()
    sesion.flush.assert_not_called()
    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()


def test_asignar_codigo_error_integridad(sesion, conflicto_codigo_barras, bitacora):
    with pytest.raises(Conflicto, match="Ya existe un producto con ese código de barras"):
        inventario_service.asignar_codigo_barras(
            sesion, 7, CodigoBarrasEntrada(codigo="7861234567890"), ACTOR
        )

    bitacora.registrar.assert_not_called()
    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()


def test_asignar_codigo_interno_reutiliza(sesion, productos, bitacora):
    producto_actual = producto(id_producto=7, codigo_barras="2000000000077")

    codigo = inventario_service._asignar_codigo_interno(sesion, producto_actual, ACTOR)

    assert codigo == "2000000000077"
    productos.buscar_por_codigo_barras.assert_not_called()
    bitacora.registrar.assert_not_called()
    sesion.flush.assert_not_called()


def test_asignar_codigo_interno_genera(sesion, productos, bitacora):
    producto_actual = producto(id_producto=7, codigo_barras=None)
    generado = inventario_service._generar_ean13(7)
    productos.buscar_por_codigo_barras.return_value = None

    codigo = inventario_service._asignar_codigo_interno(sesion, producto_actual, ACTOR)

    assert codigo == generado
    assert producto_actual.codigo_barras == generado
    productos.buscar_por_codigo_barras.assert_called_once_with(sesion, generado)
    sesion.flush.assert_called_once_with()
    bitacora.registrar.assert_called_once_with(
        sesion,
        5,
        "producto",
        "ASIGNAR_CODIGO_BARRAS",
        {"id": 7, "codigo_barras": None},
        {"id": 7, "codigo_barras": generado},
    )


def test_asignar_codigo_interno_duplicado(sesion, codigo_duplicado, bitacora):
    generado = inventario_service._generar_ean13(7)
    producto_actual = codigo_duplicado(generado)

    with pytest.raises(Conflicto, match="Ya existe un producto con ese código de barras"):
        inventario_service._asignar_codigo_interno(sesion, producto_actual, ACTOR)

    assert producto_actual.codigo_barras is None
    sesion.flush.assert_not_called()
    bitacora.registrar.assert_not_called()
