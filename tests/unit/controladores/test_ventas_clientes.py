"""Contratos de reenvío, filtros de cliente y comprobantes descargables."""

from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import call, patch, sentinel

import pytest
from fastapi import Response

from app.controllers import cliente_controller as clientes
from app.controllers import comprobante_controller as comprobantes
from app.controllers import venta_controller as ventas

DB, ACTOR, DATOS = sentinel.db, sentinel.actor, sentinel.datos
DESDE, HASTA = date(2026, 1, 1), date(2026, 1, 31)


@pytest.mark.parametrize("creada,estado", [(True, 201), (False, 200)])
def test_registrar_distingue_venta_nueva_de_reenvio(creada, estado):
    respuesta = Response(status_code=201)
    with patch.object(ventas.venta_service, "registrar", autospec=True) as guardar:
        guardar.return_value = (sentinel.venta, creada)
        venta = ventas.registrar(DATOS, DB, ACTOR, respuesta)
    guardar.assert_called_once_with(DB, DATOS, ACTOR)
    assert venta is sentinel.venta
    assert respuesta.status_code == estado


def test_ticket_preserva_acentos_y_saltos_de_linea():
    texto = "Café\nTotal $1.20"
    with patch.object(ventas.venta_service, "ticket", return_value=texto) as leer:
        respuesta = ventas.ticket(12, DB, ACTOR)
    leer.assert_called_once_with(DB, 12)
    assert respuesta.body.decode() == texto
    assert respuesta.media_type == "text/plain"


def test_xml_descarga_el_documento_del_comprobante_solicitado():
    with patch.object(comprobantes.comprobante_service, "obtener") as obtener:
        obtener.return_value.xml = "<factura>001</factura>"
        salida = comprobantes.xml(12, DB, ACTOR)
    obtener.assert_called_once_with(DB, 12)
    assert salida.body == b"<factura>001</factura>"
    assert salida.media_type == "application/xml"


def test_abono_devuelve_la_ficha_actualizada_despues_del_cobro():
    with patch.object(clientes, "cliente_service", autospec=True) as servicio:
        ficha = clientes.abonar(8, DATOS, DB, ACTOR)
    assert servicio.method_calls == [call.abonar(DB, 8, DATOS, ACTOR), call.ficha(DB, 8)]
    assert ficha is servicio.ficha.return_value


def test_abono_rechazado_no_lee_ficha():
    with patch.object(clientes, "cliente_service", autospec=True) as servicio:
        servicio.abonar.side_effect = ValueError("sin saldo")
        with pytest.raises(ValueError, match="sin saldo"):
            clientes.abonar(8, DATOS, DB, ACTOR)
    servicio.ficha.assert_not_called()


@pytest.mark.parametrize(
    "accion,entrada,metodo,argumentos",
    [
        (clientes.crear, (DATOS, DB, ACTOR), "registrar", (DB, DATOS)),
        (clientes.buscar, (DB, ACTOR, "Pérez"), "buscar", (DB, "Pérez")),
        (clientes.ficha, (8, DB, ACTOR), "ficha", (DB, 8)),
        (
            clientes.limite,
            (8, SimpleNamespace(limite=Decimal(0)), DB, ACTOR),
            "cambiar_limite",
            (DB, 8, Decimal(0), ACTOR),
        ),
        (clientes.historial, (8, DB, ACTOR, DESDE, HASTA), "historial", (DB, 8, DESDE, HASTA)),
    ],
)
def test_clientes_conserva_identidad_filtros_y_limite_cero(accion, entrada, metodo, argumentos):
    with patch.object(clientes.cliente_service, metodo, autospec=True) as servicio:
        salida = accion(*entrada)
    servicio.assert_called_once_with(*argumentos)
    assert salida is servicio.return_value


@pytest.mark.parametrize(
    "accion,entrada,argumentos",
    [
        (ventas.cotizar, (DATOS, DB, ACTOR), (DB, DATOS)),
        (
            ventas.listar,
            (DB, ACTOR, DESDE, HASTA, 9, "ANULADA", 3),
            (DB, DESDE, HASTA, 9, "ANULADA", 3),
        ),
        (ventas.totales_turno, (9, DB, ACTOR), (DB, 9)),
        (ventas.obtener, (12, DB, ACTOR), (DB, 12)),
        (ventas.anular, (12, SimpleNamespace(motivo="Error"), DB, ACTOR), (DB, 12, "Error", ACTOR)),
    ],
)
def test_ventas_preserva_turno_filtros_y_autor_de_anulacion(accion, entrada, argumentos):
    with patch.object(ventas.venta_service, accion.__name__, autospec=True) as servicio:
        salida = accion(*entrada)
    servicio.assert_called_once_with(*argumentos)
    assert salida is servicio.return_value
