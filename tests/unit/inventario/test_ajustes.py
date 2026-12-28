"""Ajustes autorizados de inventario."""

from datetime import timedelta
from decimal import Decimal

import pytest

from app.schemas.inventario_schema import AjusteEntrada
from app.services import inventario_service
from app.services.errores import Conflicto, ErrorNegocio, NoEncontrado
from tests.unit.inventario.helpers import (
    ACTOR,
    HOY,
    LIMITE,
    asignar_id_lote,
    integrity,
    lote,
    producto,
)


def _ajuste(tipo: str = "ENTRADA", cantidad: str = "2", **cambios) -> AjusteEntrada:
    datos = {
        "id_producto": 1,
        "tipo": tipo,
        "cantidad": Decimal(cantidad),
        "motivo": "Conteo físico",
    }
    return AjusteEntrada(**(datos | cambios))


@pytest.mark.parametrize("cantidad", ["0", "-1"])
def test_ajustar_cantidad_invalida(sesion, productos, cantidad):
    datos = AjusteEntrada.model_construct(
        id_producto=1,
        tipo="ENTRADA",
        cantidad=Decimal(cantidad),
        motivo="Conteo físico",
        fecha_caducidad=None,
        codigo_lote=None,
    )
    with pytest.raises(ErrorNegocio, match="mayor que cero"):
        inventario_service.ajustar(sesion, datos, ACTOR)

    productos.buscar_por_id_bloqueado.assert_not_called()
    sesion.commit.assert_not_called()


def test_ajustar_producto_inexistente(sesion, productos):
    productos.buscar_por_id_bloqueado.return_value = None
    with pytest.raises(NoEncontrado, match="producto no existe"):
        inventario_service.ajustar(sesion, _ajuste(), ACTOR)

    sesion.rollback.assert_called_once_with()
    sesion.commit.assert_not_called()
    sesion.refresh.assert_not_called()


def test_ajustar_producto_inactivo(sesion, productos):
    productos.buscar_por_id_bloqueado.return_value = producto(activo=False)
    with pytest.raises(Conflicto, match="producto inactivo"):
        inventario_service.ajustar(sesion, _ajuste(), ACTOR)

    sesion.rollback.assert_called_once_with()
    sesion.commit.assert_not_called()


def test_ajustar_entrada_crea_lote_y_audita(sesion, hoy, productos, lotes, movimientos, bitacora):
    producto_actual = producto(
        es_perecible=True, stock_actual=Decimal(5), costo_unitario=Decimal("0.80")
    )
    vencimiento = HOY + timedelta(days=10)
    datos = _ajuste(fecha_caducidad=vencimiento, codigo_lote="AJ-1")
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    lotes.buscar_por_codigo.return_value = None
    lotes.guardar.side_effect = asignar_id_lote(33)

    movimiento, stock = inventario_service.ajustar(sesion, datos, ACTOR)

    lotes.buscar_por_codigo.assert_called_once_with(sesion, 1, "AJ-1")
    lote_creado = lotes.guardar.call_args.args[1]
    assert lote_creado.id_producto == 1
    assert lote_creado.codigo_lote == "AJ-1"
    assert lote_creado.cantidad_inicial == Decimal(2)
    assert lote_creado.cantidad_disponible == Decimal(2)
    assert lote_creado.costo_unitario == Decimal("0.80")
    assert lote_creado.fecha_ingreso == HOY
    assert lote_creado.fecha_caducidad == vencimiento
    assert lote_creado.id == 33
    assert producto_actual.stock_actual == Decimal(7)
    assert stock == Decimal(7)
    assert movimiento.tipo == "AJUSTE"
    assert movimiento.cantidad == Decimal(2)
    assert movimiento.saldo == Decimal(7)
    assert movimiento.motivo == "Conteo físico"
    assert movimiento.referencia == "AJUSTE"
    assert movimiento.id_lote == 33
    assert movimiento.detalle_lotes is None
    movimientos.guardar.assert_called_once_with(sesion, movimiento)
    bitacora.registrar.assert_called_once_with(
        sesion,
        5,
        "inventario",
        "AJUSTE",
        None,
        {
            "id_producto": 1,
            "tipo": "ENTRADA",
            "cantidad": "2",
            "motivo": "Conteo físico",
        },
    )
    sesion.commit.assert_called_once_with()
    sesion.rollback.assert_not_called()
    sesion.refresh.assert_called_once_with(movimiento)


def test_ajustar_entrada_perecedero_sin_fecha(sesion, hoy, productos, lotes):
    productos.buscar_por_id_bloqueado.return_value = producto(es_perecible=True)
    with pytest.raises(ErrorNegocio, match="fecha de caducidad es obligatoria"):
        inventario_service.ajustar(sesion, _ajuste(), ACTOR)

    lotes.guardar.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.commit.assert_not_called()


def test_ajustar_entrada_stock_maximo(sesion, hoy, productos, lotes):
    productos.buscar_por_id_bloqueado.return_value = producto(stock_actual=LIMITE)
    with pytest.raises(ErrorNegocio, match="stock supera el máximo permitido"):
        inventario_service.ajustar(sesion, _ajuste(cantidad="1"), ACTOR)

    lotes.guardar.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.commit.assert_not_called()


def test_ajustar_entrada_codigo_repetido(sesion, productos, lotes):
    producto_actual = producto(stock_actual=Decimal(1))
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    lotes.buscar_por_codigo.return_value = lote(codigo="DUP")
    with pytest.raises(Conflicto, match="Ya existe un lote con ese código"):
        inventario_service.ajustar(sesion, _ajuste(codigo_lote="DUP"), ACTOR)

    lotes.guardar.assert_not_called()
    assert producto_actual.stock_actual == Decimal(1)
    sesion.rollback.assert_called_once_with()
    sesion.commit.assert_not_called()


def test_ajustar_entrada_integridad(sesion, hoy, productos, lotes, movimientos, bitacora):
    producto_actual = producto(stock_actual=Decimal(1))
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    lotes.buscar_por_codigo.return_value = None
    lotes.guardar.side_effect = integrity("uq_lote_codigo")

    with pytest.raises(Conflicto, match="Ya existe un lote con ese código"):
        inventario_service.ajustar(sesion, _ajuste(), ACTOR)

    movimientos.guardar.assert_not_called()
    bitacora.registrar.assert_not_called()
    assert producto_actual.stock_actual == Decimal(1)
    sesion.rollback.assert_called_once_with()
    sesion.commit.assert_not_called()
    sesion.refresh.assert_not_called()


def test_ajustar_salida_stock_insuficiente(sesion, productos, lotes):
    producto_actual = producto(stock_actual=Decimal(2))
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    with pytest.raises(Conflicto, match="stock insuficiente"):
        inventario_service.ajustar(sesion, _ajuste("SALIDA", "3", motivo="Merma por daño"), ACTOR)

    lotes.disponibles_fefo.assert_not_called()
    assert producto_actual.stock_actual == Decimal(2)
    sesion.rollback.assert_called_once_with()
    sesion.commit.assert_not_called()


def test_ajustar_salida_descuenta_lotes(sesion, productos, lotes, movimientos, bitacora):
    producto_actual = producto(stock_actual=Decimal(10))
    primer_lote = lote(1, disponible="3", inicial="10")
    segundo_lote = lote(2, disponible="7", inicial="10")
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    lotes.disponibles_fefo.return_value = [primer_lote, segundo_lote]

    movimiento, stock = inventario_service.ajustar(
        sesion, _ajuste("SALIDA", "5", motivo="Merma por daño"), ACTOR
    )

    lotes.disponibles_fefo.assert_called_once_with(sesion, 1)
    assert stock == Decimal(5)
    assert producto_actual.stock_actual == Decimal(5)
    assert primer_lote.cantidad_disponible == Decimal(0)
    assert segundo_lote.cantidad_disponible == Decimal(5)
    assert movimiento.tipo == "AJUSTE"
    assert movimiento.cantidad == Decimal(-5)
    assert movimiento.saldo == Decimal(5)
    assert movimiento.motivo == "Merma por daño"
    assert movimiento.referencia == "AJUSTE"
    assert movimiento.id_lote is None
    assert movimiento.detalle_lotes == [
        {"id_lote": 1, "cantidad": "3"},
        {"id_lote": 2, "cantidad": "2"},
    ]
    movimientos.guardar.assert_called_once_with(sesion, movimiento)
    bitacora.registrar.assert_called_once_with(
        sesion,
        5,
        "inventario",
        "AJUSTE",
        None,
        {
            "id_producto": 1,
            "tipo": "SALIDA",
            "cantidad": "5",
            "motivo": "Merma por daño",
        },
    )
    sesion.commit.assert_called_once_with()
    sesion.rollback.assert_not_called()
    sesion.refresh.assert_called_once_with(movimiento)


def test_ajustar_salida_total(sesion, productos, lotes, movimientos, bitacora):
    producto_actual = producto(stock_actual=Decimal(4))
    lote_actual = lote(1, disponible="4", inicial="4")
    productos.buscar_por_id_bloqueado.return_value = producto_actual
    lotes.disponibles_fefo.return_value = [lote_actual]

    movimiento, stock = inventario_service.ajustar(
        sesion, _ajuste("SALIDA", "4", motivo="Merma por daño"), ACTOR
    )

    assert stock == Decimal(0)
    assert producto_actual.stock_actual == Decimal(0)
    assert lote_actual.cantidad_disponible == Decimal(0)
    assert movimiento.tipo == "AJUSTE"
    assert movimiento.cantidad == Decimal(-4)
    assert movimiento.saldo == Decimal(0)
    assert movimiento.id_lote == 1
    assert movimiento.detalle_lotes == [{"id_lote": 1, "cantidad": "4"}]
    movimientos.guardar.assert_called_once_with(sesion, movimiento)
    bitacora.registrar.assert_called_once_with(
        sesion,
        5,
        "inventario",
        "AJUSTE",
        None,
        {
            "id_producto": 1,
            "tipo": "SALIDA",
            "cantidad": "4",
            "motivo": "Merma por daño",
        },
    )
    sesion.commit.assert_called_once_with()
    sesion.rollback.assert_not_called()
    sesion.refresh.assert_called_once_with(movimiento)
