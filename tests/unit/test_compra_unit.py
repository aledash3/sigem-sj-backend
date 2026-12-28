"""Pruebas unitarias aisladas de compras a proveedores (sin base de datos)."""

from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.proveedor import CompraProveedor, DetalleCompraProveedor
from app.schemas.proveedor_schema import CompraEntrada
from app.services import compra_service
from app.services.errores import Conflicto, ErrorNegocio, NoEncontrado

COMPRAS = "app.services.compra_service.compra_repository"
PEDIDOS = "app.services.compra_service.pedido_repository"
PRODUCTOS = "app.services.compra_service.producto_repository"
PROVEEDOR = "app.services.compra_service.proveedor_service"
BITACORA = "app.services.compra_service.bitacora_service"
ACTOR = SimpleNamespace(id=5)
MOMENTO = datetime(2026, 12, 27, 15, 0, tzinfo=UTC)


def _integrity(mensaje: str = "uq_compra_numero") -> IntegrityError:
    return IntegrityError("INSERT", {}, Exception(mensaje))


def _producto(id_producto: int = 1, tarifa_iva: str = "15") -> SimpleNamespace:
    return SimpleNamespace(id=id_producto, tarifa_iva=Decimal(tarifa_iva))


def _buscar_producto(tarifa_iva: str = "15"):
    return lambda _sesion, id_producto: _producto(id_producto, tarifa_iva)


def _entrada(**cambios) -> CompraEntrada:
    datos = {
        "id_proveedor": 1,
        "numero": "001-001-000000123",
        "fecha_compra": date(2026, 12, 10),
        "detalles": [
            {"id_producto": 1, "cantidad": "2", "costo_unitario": "0.80"},
            {"id_producto": 2, "cantidad": "3", "costo_unitario": "1.00"},
        ],
    }
    return CompraEntrada(**(datos | cambios))


def _pedido(
    id_proveedor: int = 1,
    estado: str = "PENDIENTE",
    estado_recepcion: str = "PENDIENTE",
    detalles: list[SimpleNamespace] | None = None,
) -> SimpleNamespace:
    if detalles is None:
        detalles = [
            SimpleNamespace(id_producto=1, cantidad=Decimal(2)),
            SimpleNamespace(id_producto=2, cantidad=Decimal(3)),
        ]
    return SimpleNamespace(
        id=20,
        id_proveedor=id_proveedor,
        estado=estado,
        estado_recepcion=estado_recepcion,
        detalles=detalles,
    )


def _compra(estado_pago: str = "PENDIENTE") -> SimpleNamespace:
    return SimpleNamespace(id=9, estado_pago=estado_pago, fecha_pago=None)


def test_dinero_redondea_mitad_hacia_arriba():
    assert compra_service._dinero(Decimal("0.005")) == Decimal("0.01")
    assert compra_service._dinero(Decimal("0.004")) == Decimal("0.00")


def test_duplicado_factura():
    for mensaje in ("uq_compra_numero", "numero"):
        error = compra_service._duplicado(_integrity(mensaje))
        assert isinstance(error, Conflicto)
        assert str(error) == "Ya existe una factura con ese número para el proveedor."

    with pytest.raises(IntegrityError):
        compra_service._duplicado(_integrity("otra_restriccion"))


def test_productos_ok():
    sesion = MagicMock()
    detalles = [
        SimpleNamespace(id_producto=1, cantidad=Decimal(2), costo_unitario=Decimal("0.80")),
        SimpleNamespace(id_producto=2, cantidad=Decimal(3), costo_unitario=Decimal("1.00")),
    ]
    productos = {1: _producto(1), 2: _producto(2)}
    with patch(
        f"{PRODUCTOS}.buscar_por_id",
        side_effect=lambda _sesion, id_producto: productos[id_producto],
    ) as buscar:
        resultado = compra_service._productos(sesion, detalles)

    assert resultado == productos
    assert buscar.call_args_list == [call(sesion, 1), call(sesion, 2)]
    assert resultado[1].tarifa_iva == Decimal(15)
    assert resultado[2].tarifa_iva == Decimal(15)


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
        compra_service._productos(MagicMock(), [detalle])

    buscar.assert_not_called()


def test_producto_inexistente():
    detalle = SimpleNamespace(id_producto=9, cantidad=Decimal(1), costo_unitario=Decimal("0.80"))
    with (
        patch(f"{PRODUCTOS}.buscar_por_id", return_value=None),
        pytest.raises(NoEncontrado, match="producto 9 no existe"),
    ):
        compra_service._productos(MagicMock(), [detalle])


def test_obtener_compra():
    sesion = MagicMock()
    compra = _compra()
    with patch(f"{COMPRAS}.buscar_por_id", return_value=compra) as buscar:
        assert compra_service.obtener(sesion, 9) is compra
    buscar.assert_called_once_with(sesion, 9)

    with (
        patch(f"{COMPRAS}.buscar_por_id", return_value=None),
        pytest.raises(NoEncontrado, match="factura de compra no existe"),
    ):
        compra_service.obtener(sesion, 99)


def test_buscar_compras():
    sesion = MagicMock()
    with patch(f"{COMPRAS}.buscar", return_value=["compra"]) as buscar:
        resultado = compra_service.buscar(
            sesion, 1, date(2026, 12, 1), date(2026, 12, 31), "PENDIENTE"
        )

    assert resultado == ["compra"]
    buscar.assert_called_once_with(
        sesion, 1, date(2026, 12, 1), date(2026, 12, 31), "PENDIENTE"
    )


def test_buscar_compras_rango_invalido():
    sesion = MagicMock()
    with (
        patch(f"{COMPRAS}.buscar") as buscar,
        pytest.raises(ErrorNegocio, match="fecha inicial debe ser anterior o igual"),
    ):
        compra_service.buscar(sesion, None, date(2026, 12, 31), date(2026, 12, 1), None)

    buscar.assert_not_called()


def test_totales_factura():
    sesion = MagicMock()
    with (
        patch(f"{PROVEEDOR}.obtener_activo", return_value=SimpleNamespace(id=1)) as proveedor,
        patch(f"{PRODUCTOS}.buscar_por_id", side_effect=_buscar_producto()),
        patch(f"{COMPRAS}.guardar") as guardar,
    ):
        compra = compra_service.registrar(sesion, _entrada(valor_iva="0.69"), ACTOR)

    assert isinstance(compra, CompraProveedor)
    assert compra.id_proveedor == 1
    assert compra.id_pedido is None
    assert compra.id_usuario == 5
    assert compra.numero == "001-001-000000123"
    assert compra.fecha_compra == date(2026, 12, 10)
    assert compra.subtotal == Decimal("4.60")
    assert compra.valor_iva == Decimal("0.69")
    assert compra.monto_total == Decimal("5.29")
    assert len(compra.detalles) == 2
    assert all(isinstance(detalle, DetalleCompraProveedor) for detalle in compra.detalles)
    lineas = [
        (detalle.id_producto, detalle.cantidad, detalle.costo_unitario, detalle.subtotal_linea)
        for detalle in compra.detalles
    ]
    assert lineas == [
        (1, Decimal(2), Decimal("0.80"), Decimal("1.60")),
        (2, Decimal(3), Decimal("1.00"), Decimal("3.00")),
    ]
    proveedor.assert_called_once_with(sesion, 1)
    guardar.assert_called_once_with(sesion, compra)
    sesion.commit.assert_called_once_with()
    sesion.refresh.assert_called_once_with(compra)
    sesion.rollback.assert_not_called()


def test_iva_se_redondea_por_linea():
    sesion = MagicMock()
    datos = _entrada(
        detalles=[
            {"id_producto": 1, "cantidad": "1", "costo_unitario": "0.10"},
            {"id_producto": 2, "cantidad": "1", "costo_unitario": "0.10"},
            {"id_producto": 3, "cantidad": "1", "costo_unitario": "0.10"},
        ]
    )
    with (
        patch(f"{PROVEEDOR}.obtener_activo", return_value=SimpleNamespace(id=1)),
        patch(f"{PRODUCTOS}.buscar_por_id", side_effect=_buscar_producto()),
        patch(f"{COMPRAS}.guardar"),
    ):
        compra = compra_service.registrar(sesion, datos, ACTOR)

    assert compra.subtotal == Decimal("0.30")
    assert compra.valor_iva == Decimal("0.06")
    assert compra.monto_total == Decimal("0.36")


def test_iva_enviado_no_coincide():
    sesion = MagicMock()
    with (
        patch(f"{PROVEEDOR}.obtener_activo", return_value=SimpleNamespace(id=1)),
        patch(f"{PRODUCTOS}.buscar_por_id", side_effect=_buscar_producto()),
        patch(f"{COMPRAS}.guardar") as guardar,
        pytest.raises(ErrorNegocio, match="IVA enviado no coincide"),
    ):
        compra_service.registrar(sesion, _entrada(valor_iva="0.40"), ACTOR)

    guardar.assert_not_called()
    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()


def test_linea_excede_limite():
    sesion = MagicMock()
    datos = _entrada(
        detalles=[
            {
                "id_producto": 1,
                "cantidad": "999999999.999",
                "costo_unitario": "9999999999.99",
            }
        ]
    )
    with (
        patch(f"{PROVEEDOR}.obtener_activo", return_value=SimpleNamespace(id=1)),
        patch(f"{PRODUCTOS}.buscar_por_id", return_value=_producto(1)),
        patch(f"{COMPRAS}.guardar") as guardar,
        pytest.raises(ErrorNegocio, match="subtotal de una línea excede el máximo permitido"),
    ):
        compra_service.registrar(sesion, datos, ACTOR)

    guardar.assert_not_called()
    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()


def test_total_excede_limite():
    sesion = MagicMock()
    datos = _entrada(
        detalles=[
            {"id_producto": 1, "cantidad": "100", "costo_unitario": "5000000000.00"},
            {"id_producto": 2, "cantidad": "100", "costo_unitario": "5000000000.00"},
        ]
    )
    with (
        patch(f"{PROVEEDOR}.obtener_activo", return_value=SimpleNamespace(id=1)),
        patch(f"{PRODUCTOS}.buscar_por_id", side_effect=_buscar_producto("0")),
        patch(f"{COMPRAS}.guardar") as guardar,
        pytest.raises(ErrorNegocio, match="total de la factura excede el máximo permitido"),
    ):
        compra_service.registrar(sesion, datos, ACTOR)

    guardar.assert_not_called()
    sesion.rollback.assert_called_once_with()


def test_compra_proveedor_inactivo():
    sesion = MagicMock()
    with (
        patch(
            f"{PROVEEDOR}.obtener_activo",
            side_effect=Conflicto("El proveedor está inactivo."),
        ),
        patch(f"{PRODUCTOS}.buscar_por_id") as buscar_producto,
        patch(f"{COMPRAS}.guardar") as guardar,
        pytest.raises(Conflicto, match="proveedor está inactivo"),
    ):
        compra_service.registrar(sesion, _entrada(), ACTOR)

    buscar_producto.assert_not_called()
    guardar.assert_not_called()
    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()


def test_compra_producto_inexistente():
    sesion = MagicMock()
    with (
        patch(f"{PROVEEDOR}.obtener_activo", return_value=SimpleNamespace(id=1)),
        patch(f"{PRODUCTOS}.buscar_por_id", return_value=None),
        patch(f"{COMPRAS}.guardar") as guardar,
        pytest.raises(NoEncontrado, match="producto 1 no existe"),
    ):
        compra_service.registrar(sesion, _entrada(), ACTOR)

    guardar.assert_not_called()
    sesion.rollback.assert_called_once_with()


def test_numero_duplicado():
    sesion = MagicMock()
    with (
        patch(f"{PROVEEDOR}.obtener_activo", return_value=SimpleNamespace(id=1)),
        patch(f"{PRODUCTOS}.buscar_por_id", side_effect=_buscar_producto()),
        patch(f"{COMPRAS}.guardar", side_effect=_integrity("uq_compra_numero")),
        pytest.raises(Conflicto, match="Ya existe una factura con ese número"),
    ):
        compra_service.registrar(sesion, _entrada(), ACTOR)

    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()


def test_error_integridad():
    sesion = MagicMock()
    with (
        patch(f"{PROVEEDOR}.obtener_activo", return_value=SimpleNamespace(id=1)),
        patch(f"{PRODUCTOS}.buscar_por_id", side_effect=_buscar_producto()),
        patch(f"{COMPRAS}.guardar", side_effect=_integrity("otra_restriccion")),
        pytest.raises(IntegrityError),
    ):
        compra_service.registrar(sesion, _entrada(), ACTOR)

    sesion.rollback.assert_called_once_with()
    sesion.commit.assert_not_called()
    sesion.refresh.assert_not_called()


def test_pedido_inexistente():
    sesion = MagicMock()
    with (
        patch(f"{PROVEEDOR}.obtener_activo", return_value=SimpleNamespace(id=1)),
        patch(f"{PEDIDOS}.buscar_por_id", return_value=None) as buscar,
        patch(f"{PRODUCTOS}.buscar_por_id") as buscar_producto,
        patch(f"{COMPRAS}.guardar") as guardar,
        pytest.raises(NoEncontrado, match="pedido no existe"),
    ):
        compra_service.registrar(sesion, _entrada(id_pedido=20), ACTOR)

    buscar.assert_called_once_with(sesion, 20, bloquear=True)
    buscar_producto.assert_not_called()
    guardar.assert_not_called()
    sesion.rollback.assert_called_once_with()


def test_pedido_de_otro_proveedor():
    sesion = MagicMock()
    with (
        patch(f"{PROVEEDOR}.obtener_activo", return_value=SimpleNamespace(id=1)),
        patch(f"{PEDIDOS}.buscar_por_id", return_value=_pedido(id_proveedor=2)),
        patch(f"{COMPRAS}.listar_por_pedido") as listar,
        patch(f"{PRODUCTOS}.buscar_por_id") as buscar_producto,
        patch(f"{COMPRAS}.guardar") as guardar,
        pytest.raises(Conflicto, match="pedido pertenece a otro proveedor"),
    ):
        compra_service.registrar(sesion, _entrada(id_pedido=20), ACTOR)

    listar.assert_not_called()
    buscar_producto.assert_not_called()
    guardar.assert_not_called()
    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()


def test_pedido_cancelado():
    sesion = MagicMock()
    with (
        patch(f"{PROVEEDOR}.obtener_activo", return_value=SimpleNamespace(id=1)),
        patch(f"{PEDIDOS}.buscar_por_id", return_value=_pedido(estado="CANCELADO")),
        patch(f"{COMPRAS}.listar_por_pedido") as listar,
        patch(f"{COMPRAS}.guardar") as guardar,
        pytest.raises(Conflicto, match="No se puede facturar un pedido cancelado"),
    ):
        compra_service.registrar(sesion, _entrada(id_pedido=20), ACTOR)

    listar.assert_not_called()
    guardar.assert_not_called()
    sesion.rollback.assert_called_once_with()


@pytest.mark.parametrize(
    "pedido",
    [_pedido(estado="RECIBIDO"), _pedido(estado_recepcion="RECIBIDA")],
)
def test_pedido_ya_recibido(pedido):
    sesion = MagicMock()
    with (
        patch(f"{PROVEEDOR}.obtener_activo", return_value=SimpleNamespace(id=1)),
        patch(f"{PEDIDOS}.buscar_por_id", return_value=pedido),
        patch(f"{COMPRAS}.listar_por_pedido") as listar,
        patch(f"{COMPRAS}.guardar") as guardar,
        pytest.raises(Conflicto, match="ya fue recibido; no admite otra factura"),
    ):
        compra_service.registrar(sesion, _entrada(id_pedido=20), ACTOR)

    listar.assert_not_called()
    guardar.assert_not_called()
    sesion.rollback.assert_called_once_with()


def test_pedido_con_factura():
    sesion = MagicMock()
    with (
        patch(f"{PROVEEDOR}.obtener_activo", return_value=SimpleNamespace(id=1)),
        patch(f"{PEDIDOS}.buscar_por_id", return_value=_pedido()),
        patch(f"{COMPRAS}.listar_por_pedido", return_value=[_compra()]) as listar,
        patch(f"{PRODUCTOS}.buscar_por_id") as buscar_producto,
        patch(f"{COMPRAS}.guardar") as guardar,
        pytest.raises(Conflicto, match="pedido ya tiene una factura asociada"),
    ):
        compra_service.registrar(sesion, _entrada(id_pedido=20), ACTOR)

    listar.assert_called_once_with(sesion, 20)
    buscar_producto.assert_not_called()
    guardar.assert_not_called()
    sesion.rollback.assert_called_once_with()


def test_pedido_no_coincide():
    sesion = MagicMock()
    detalles = [SimpleNamespace(id_producto=1, cantidad=Decimal(2))]
    with (
        patch(f"{PROVEEDOR}.obtener_activo", return_value=SimpleNamespace(id=1)),
        patch(f"{PEDIDOS}.buscar_por_id", return_value=_pedido(detalles=detalles)),
        patch(f"{COMPRAS}.listar_por_pedido", return_value=[]),
        patch(f"{PRODUCTOS}.buscar_por_id") as buscar_producto,
        patch(f"{COMPRAS}.guardar") as guardar,
        pytest.raises(Conflicto, match="deben coincidir con el pedido"),
    ):
        compra_service.registrar(sesion, _entrada(id_pedido=20), ACTOR)

    buscar_producto.assert_not_called()
    guardar.assert_not_called()
    sesion.rollback.assert_called_once_with()


def test_compra_pedido_valido():
    sesion = MagicMock()
    pedido = _pedido(
        detalles=[
            SimpleNamespace(id_producto=2, cantidad=Decimal(3)),
            SimpleNamespace(id_producto=1, cantidad=Decimal(2)),
        ]
    )
    with (
        patch(f"{PROVEEDOR}.obtener_activo", return_value=SimpleNamespace(id=1)),
        patch(f"{PEDIDOS}.buscar_por_id", return_value=pedido) as buscar_pedido,
        patch(f"{COMPRAS}.listar_por_pedido", return_value=[]) as listar,
        patch(f"{PRODUCTOS}.buscar_por_id", side_effect=_buscar_producto()),
        patch(f"{COMPRAS}.guardar") as guardar,
    ):
        compra = compra_service.registrar(sesion, _entrada(id_pedido=20), ACTOR)

    assert compra.id_pedido == 20
    assert compra.subtotal == Decimal("4.60")
    assert compra.valor_iva == Decimal("0.69")
    assert compra.monto_total == Decimal("5.29")
    buscar_pedido.assert_called_once_with(sesion, 20, bloquear=True)
    listar.assert_called_once_with(sesion, 20)
    guardar.assert_called_once_with(sesion, compra)
    sesion.commit.assert_called_once_with()
    sesion.refresh.assert_called_once_with(compra)
    sesion.rollback.assert_not_called()


def test_pagar_factura():
    sesion = MagicMock()
    compra = _compra()
    with (
        patch(f"{COMPRAS}.buscar_por_id", return_value=compra) as buscar,
        patch(f"{BITACORA}.registrar") as registrar,
        patch("app.services.compra_service.datetime") as reloj,
    ):
        reloj.now.return_value = MOMENTO
        resultado = compra_service.pagar(sesion, 9, ACTOR)

    assert resultado is compra
    assert compra.estado_pago == "PAGADA"
    assert compra.fecha_pago == MOMENTO
    buscar.assert_called_once_with(sesion, 9, bloquear=True)
    reloj.now.assert_called_once_with(UTC)
    sesion.flush.assert_called_once_with()
    registrar.assert_called_once_with(
        sesion,
        5,
        "compra_proveedor",
        "PAGAR",
        {"estado_pago": "PENDIENTE"},
        {"estado_pago": "PAGADA"},
    )
    sesion.commit.assert_called_once_with()
    sesion.refresh.assert_called_once_with(compra)
    sesion.rollback.assert_not_called()


def test_pago_dos_veces_falla():
    sesion = MagicMock()
    compra = _compra()
    with (
        patch(f"{COMPRAS}.buscar_por_id", return_value=compra) as buscar,
        patch(f"{BITACORA}.registrar") as registrar,
        patch("app.services.compra_service.datetime") as reloj,
    ):
        reloj.now.return_value = MOMENTO
        compra_service.pagar(sesion, 9, ACTOR)
        with pytest.raises(Conflicto, match="factura ya está pagada"):
            compra_service.pagar(sesion, 9, ACTOR)

    assert buscar.call_count == 2
    assert compra.estado_pago == "PAGADA"
    assert compra.fecha_pago == MOMENTO
    sesion.flush.assert_called_once_with()
    registrar.assert_called_once()
    sesion.commit.assert_called_once_with()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_called_once_with(compra)


def test_pagar_factura_inexistente():
    sesion = MagicMock()
    with (
        patch(f"{COMPRAS}.buscar_por_id", return_value=None) as buscar,
        patch(f"{BITACORA}.registrar") as registrar,
        pytest.raises(NoEncontrado, match="factura de compra no existe"),
    ):
        compra_service.pagar(sesion, 99, ACTOR)

    buscar.assert_called_once_with(sesion, 99, bloquear=True)
    sesion.flush.assert_not_called()
    registrar.assert_not_called()
    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()
