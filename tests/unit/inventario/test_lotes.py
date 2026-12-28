"""Reglas de fecha, caducidad, FEFO y resolución de producto."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest

from app.services import inventario_service
from app.services.errores import ErrorNegocio, NoEncontrado
from tests.unit.inventario.helpers import HOY, lote, producto


@pytest.mark.parametrize(
    ("instante_utc", "fecha_esperada"),
    [
        (datetime(2026, 1, 2, 2, 0, tzinfo=UTC), date(2026, 1, 1)),
        (datetime(2026, 1, 2, 5, 0, tzinfo=UTC), date(2026, 1, 2)),
    ],
)
def test_hoy_ecuador_usa_guayaquil(instante_utc, fecha_esperada):
    with patch.object(inventario_service, "datetime") as reloj:
        reloj.now.side_effect = lambda zona: instante_utc.astimezone(zona)
        assert inventario_service._hoy_ecuador() == fecha_esperada

    reloj.now.assert_called_once_with(ZoneInfo("America/Guayaquil"))


def test_caducidad_perecedero_exige_fecha(hoy):
    with pytest.raises(ErrorNegocio, match="Leche: la fecha de caducidad es obligatoria"):
        inventario_service._validar_caducidad(producto(es_perecible=True, nombre="Leche"), None)


@pytest.mark.parametrize("perecedero", [True, False])
def test_caducidad_pasada_falla(hoy, perecedero):
    with pytest.raises(ErrorNegocio, match="no puede estar en el pasado"):
        inventario_service._validar_caducidad(
            producto(es_perecible=perecedero, nombre="Arroz"),
            HOY - timedelta(days=1),
        )


@pytest.mark.parametrize(
    ("perecedero", "fecha"),
    [
        (True, HOY),
        (True, HOY + timedelta(days=1)),
        (False, None),
        (False, HOY + timedelta(days=10)),
    ],
)
def test_caducidad_valida(hoy, perecedero, fecha):
    inventario_service._validar_caducidad(producto(es_perecible=perecedero), fecha)


def test_descontar_lotes_usa_fefo(sesion, lotes):
    primero = lote(1, disponible="4", inicial="10")
    segundo = lote(2, disponible="6", inicial="10")
    tercero = lote(3, disponible="10", inicial="10")
    lotes.disponibles_fefo.return_value = [primero, segundo, tercero]

    usados = inventario_service._descontar_lotes(sesion, 1, Decimal(7))

    lotes.disponibles_fefo.assert_called_once_with(sesion, 1)
    assert usados == [(primero, Decimal(4)), (segundo, Decimal(3))]
    assert primero.cantidad_disponible == Decimal(0)
    assert segundo.cantidad_disponible == Decimal(3)
    assert tercero.cantidad_disponible == Decimal(10)


def test_descontar_lotes_se_detiene(sesion, lotes):
    primero = lote(1, disponible="5")
    segundo = lote(2, disponible="5")
    lotes.disponibles_fefo.return_value = [primero, segundo]

    usados = inventario_service._descontar_lotes(sesion, 1, Decimal(2))

    assert usados == [(primero, Decimal(2))]
    assert primero.cantidad_disponible == Decimal(3)
    assert segundo.cantidad_disponible == Decimal(5)


def test_descontar_lotes_sin_lotes(sesion, lotes):
    lotes.disponibles_fefo.return_value = []
    assert inventario_service._descontar_lotes(sesion, 1, Decimal(2)) == []


def test_producto_inexistente(sesion, productos):
    productos.buscar_por_id_bloqueado.return_value = None
    with pytest.raises(NoEncontrado, match="producto no existe"):
        inventario_service._producto(sesion, 99)
