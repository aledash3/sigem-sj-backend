"""Registro, cálculo y consulta de facturas de compra."""

from datetime import date
from decimal import Decimal
from unittest.mock import call

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.proveedor import CompraProveedor, DetalleCompraProveedor
from app.services import compra_service
from app.services.errores import Conflicto, ErrorNegocio, NoEncontrado
from tests.unit.compras.helpers import (
    ACTOR,
    buscar_producto,
    compra,
    detalle,
    entrada,
    integrity,
    pedido,
    por_id,
    producto,
)


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [("0.005", "0.01"), ("0.004", "0.00")],
)
def test_dinero_redondea_mitad_hacia_arriba(valor, esperado):
    assert compra_service._dinero(Decimal(valor)) == Decimal(esperado)


@pytest.mark.parametrize("mensaje", ["uq_compra_numero", "numero"])
def test_duplicado_factura(mensaje):
    error = compra_service._duplicado(integrity(mensaje))
    assert isinstance(error, Conflicto)
    assert str(error) == "Ya existe una factura con ese número para el proveedor."


def test_duplicado_otra_restriccion():
    with pytest.raises(IntegrityError):
        compra_service._duplicado(integrity("otra_restriccion"))


def test_productos_ok(sesion, productos):
    catalogo = {1: producto(1), 2: producto(2)}
    productos.buscar_por_id.side_effect = por_id(catalogo)
    detalles = [detalle(1, "2", "0.80"), detalle(2, "3", "1.00")]

    resultado = compra_service._productos(sesion, detalles)

    assert resultado == catalogo
    assert productos.buscar_por_id.call_args_list == [
        call(sesion, 1),
        call(sesion, 2),
    ]
    assert resultado[1].tarifa_iva == Decimal(15)
    assert resultado[2].tarifa_iva == Decimal(15)


@pytest.mark.parametrize(
    "linea",
    [
        detalle(1, "0", "0.80"),
        detalle(1, "-1", "0.80"),
        detalle(1, "1", "-0.01"),
    ],
)
def test_detalle_invalido(sesion, productos, linea):
    with pytest.raises(ErrorNegocio, match="mayor que cero"):
        compra_service._productos(sesion, [linea])

    productos.buscar_por_id.assert_not_called()


def test_producto_inexistente(sesion, productos):
    productos.buscar_por_id.side_effect = None
    productos.buscar_por_id.return_value = None
    with pytest.raises(NoEncontrado, match="producto 9 no existe"):
        compra_service._productos(sesion, [detalle(9, "1", "0.80")])


def test_obtener_compra(sesion, compras):
    compra_actual = compra()
    compras.buscar_por_id.return_value = compra_actual

    assert compra_service.obtener(sesion, 9) is compra_actual
    compras.buscar_por_id.assert_called_once_with(sesion, 9)


def test_obtener_compra_inexistente(sesion, compras):
    compras.buscar_por_id.return_value = None
    with pytest.raises(NoEncontrado, match="factura de compra no existe"):
        compra_service.obtener(sesion, 99)


def test_buscar_compras(sesion, compras):
    compras.buscar.return_value = ["compra"]
    resultado = compra_service.buscar(
        sesion, 1, date(2026, 12, 1), date(2026, 12, 31), "PENDIENTE"
    )

    assert resultado == ["compra"]
    compras.buscar.assert_called_once_with(
        sesion, 1, date(2026, 12, 1), date(2026, 12, 31), "PENDIENTE"
    )


def test_buscar_compras_mismo_dia(sesion, compras):
    compras.buscar.return_value = ["compra"]
    dia = date(2026, 12, 10)

    resultado = compra_service.buscar(sesion, 1, dia, dia, "PENDIENTE")

    assert resultado == ["compra"]
    compras.buscar.assert_called_once_with(sesion, 1, dia, dia, "PENDIENTE")


def test_buscar_compras_rango_invalido(sesion, compras):
    with pytest.raises(ErrorNegocio, match="fecha inicial debe ser anterior o igual"):
        compra_service.buscar(
            sesion, None, date(2026, 12, 31), date(2026, 12, 1), None
        )

    compras.buscar.assert_not_called()


def test_totales_factura(sesion, proveedor, productos, compras):
    compra_registrada = compra_service.registrar(
        sesion, entrada(valor_iva="0.69"), ACTOR
    )

    assert isinstance(compra_registrada, CompraProveedor)
    assert compra_registrada.id_proveedor == 1
    assert compra_registrada.id_pedido is None
    assert compra_registrada.id_usuario == 5
    assert compra_registrada.numero == "001-001-000000123"
    assert compra_registrada.fecha_compra == date(2026, 12, 10)
    assert compra_registrada.subtotal == Decimal("4.60")
    assert compra_registrada.valor_iva == Decimal("0.69")
    assert compra_registrada.monto_total == Decimal("5.29")
    assert len(compra_registrada.detalles) == 2
    assert all(
        isinstance(linea, DetalleCompraProveedor)
        for linea in compra_registrada.detalles
    )
    lineas = [
        (linea.id_producto, linea.cantidad, linea.costo_unitario, linea.subtotal_linea)
        for linea in compra_registrada.detalles
    ]
    assert lineas == [
        (1, Decimal(2), Decimal("0.80"), Decimal("1.60")),
        (2, Decimal(3), Decimal("1.00"), Decimal("3.00")),
    ]
    proveedor.obtener_activo.assert_called_once_with(sesion, 1)
    compras.guardar.assert_called_once_with(sesion, compra_registrada)
    sesion.commit.assert_called_once_with()
    sesion.refresh.assert_called_once_with(compra_registrada)
    sesion.rollback.assert_not_called()


def test_iva_por_linea(sesion, proveedor, productos, compras):
    datos = entrada(
        detalles=[
            {"id_producto": 1, "cantidad": "1", "costo_unitario": "0.10"},
            {"id_producto": 2, "cantidad": "1", "costo_unitario": "0.10"},
            {"id_producto": 3, "cantidad": "1", "costo_unitario": "0.10"},
        ]
    )

    compra_registrada = compra_service.registrar(sesion, datos, ACTOR)

    assert compra_registrada.subtotal == Decimal("0.30")
    assert compra_registrada.valor_iva == Decimal("0.06")
    assert compra_registrada.monto_total == Decimal("0.36")


def test_iva_enviado_no_coincide(sesion, proveedor, productos, compras):
    with pytest.raises(ErrorNegocio, match="IVA enviado no coincide"):
        compra_service.registrar(sesion, entrada(valor_iva="0.40"), ACTOR)

    compras.guardar.assert_not_called()
    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()


def test_linea_excede_limite(sesion, proveedor, productos, compras):
    datos = entrada(
        detalles=[
            {
                "id_producto": 1,
                "cantidad": "999999999.999",
                "costo_unitario": "9999999999.99",
            }
        ]
    )

    with pytest.raises(ErrorNegocio, match="subtotal de una línea excede el máximo permitido"):
        compra_service.registrar(sesion, datos, ACTOR)

    compras.guardar.assert_not_called()
    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()


def test_total_excede_limite(sesion, proveedor, productos, compras):
    productos.buscar_por_id.side_effect = buscar_producto("0")
    datos = entrada(
        detalles=[
            {"id_producto": 1, "cantidad": "100", "costo_unitario": "5000000000.00"},
            {"id_producto": 2, "cantidad": "100", "costo_unitario": "5000000000.00"},
        ]
    )

    with pytest.raises(ErrorNegocio, match="total de la factura excede el máximo permitido"):
        compra_service.registrar(sesion, datos, ACTOR)

    compras.guardar.assert_not_called()
    sesion.rollback.assert_called_once_with()


def test_compra_proveedor_inactivo(sesion, proveedor, productos, compras):
    proveedor.obtener_activo.side_effect = Conflicto("El proveedor está inactivo.")

    with pytest.raises(Conflicto, match="proveedor está inactivo"):
        compra_service.registrar(sesion, entrada(), ACTOR)

    productos.buscar_por_id.assert_not_called()
    compras.guardar.assert_not_called()
    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()


def test_compra_producto_inexistente(sesion, proveedor, productos, compras):
    productos.buscar_por_id.side_effect = None
    productos.buscar_por_id.return_value = None

    with pytest.raises(NoEncontrado, match="producto 1 no existe"):
        compra_service.registrar(sesion, entrada(), ACTOR)

    compras.guardar.assert_not_called()
    sesion.rollback.assert_called_once_with()


def test_numero_duplicado(sesion, proveedor, productos, compras):
    compras.guardar.side_effect = integrity("uq_compra_numero")

    with pytest.raises(Conflicto, match="Ya existe una factura con ese número"):
        compra_service.registrar(sesion, entrada(), ACTOR)

    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()


def test_error_integridad(sesion, proveedor, productos, compras):
    compras.guardar.side_effect = integrity("otra_restriccion")

    with pytest.raises(IntegrityError):
        compra_service.registrar(sesion, entrada(), ACTOR)

    sesion.rollback.assert_called_once_with()
    sesion.commit.assert_not_called()
    sesion.refresh.assert_not_called()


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
