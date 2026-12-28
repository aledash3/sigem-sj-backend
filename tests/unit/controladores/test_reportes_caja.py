"""Permisos, exportaciones y atribución del turno, sin HTTP ni base de datos."""

from datetime import date
from types import SimpleNamespace
from unittest.mock import patch, sentinel

import pytest

from app.controllers import caja_controller as caja
from app.controllers import reporte_controller as reportes
from app.models.rol import ADMINISTRADOR, CAJERO
from app.services.errores import SinPermiso

DB, ACTOR, DATOS = sentinel.db, sentinel.actor, sentinel.datos
INICIO, FIN = date(2026, 2, 1), date(2026, 2, 28)


@pytest.mark.parametrize(
    "rol,filtro,esperado",
    [(CAJERO, None, 4), (CAJERO, 4, 4), (ADMINISTRADOR, 7, 7), (ADMINISTRADOR, None, None)],
)
def test_cierres_limita_el_alcance_segun_rol(rol, filtro, esperado):
    actor = SimpleNamespace(id=4, rol=SimpleNamespace(nombre=rol))
    with patch.object(reportes.reporte_service, "cierres", autospec=True) as servicio:
        salida = reportes.cierres(INICIO, FIN, DB, actor, filtro, "json")
    servicio.assert_called_once_with(DB, INICIO, FIN, esperado)
    assert salida is servicio.return_value


def test_cajero_no_puede_consultar_cierres_ajenos():
    actor = SimpleNamespace(id=4, rol=SimpleNamespace(nombre=CAJERO))
    with (
        patch.object(reportes.reporte_service, "cierres") as servicio,
        pytest.raises(SinPermiso),
    ):
        reportes.cierres(INICIO, FIN, DB, actor, 7, "json")
    servicio.assert_not_called()


@pytest.mark.parametrize(
    "formato,metodo,mime",
    [
        ("pdf", "pdf", "application/pdf"),
        ("xlsx", "excel", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    ],
)
def test_reporte_mensual_conserva_periodo_contenido_y_nombre(formato, metodo, mime):
    with (
        patch.object(reportes.reporte_service, "mensual", autospec=True) as mensual,
        patch.object(reportes.exportacion_service, metodo, return_value=b"informe") as generar,
    ):
        salida = reportes.mensual(2026, 2, DB, ACTOR, formato)
    mensual.assert_called_once_with(DB, 2026, 2)
    generar.assert_called_once_with(mensual.return_value)
    assert salida.body == b"informe"
    assert salida.media_type == mime
    assert salida.headers["content-disposition"] == f'attachment; filename="mensual.{formato}"'


@pytest.mark.parametrize(
    "accion,entrada,metodo,filtros",
    [
        (reportes.diario, (DB, ACTOR, FIN), "diario", (FIN,)),
        (reportes.inventario, (DB, ACTOR, 7), "inventario", (7,)),
        (reportes.sin_movimiento, (DB, ACTOR, 30, FIN), "sin_movimiento", (30, FIN)),
        (reportes.ventas, (INICIO, FIN, DB, ACTOR), "ventas_producto", (INICIO, FIN)),
        (reportes.horarios, (INICIO, FIN, DB, ACTOR), "horarios", (INICIO, FIN)),
        (reportes.clientes, (INICIO, FIN, DB, ACTOR, 3), "frecuentes", (INICIO, FIN, 3)),
    ],
)
def test_consulta_json_respeta_filtros_sin_exportar(accion, entrada, metodo, filtros):
    with (
        patch.object(reportes.reporte_service, metodo, autospec=True) as consulta,
        patch.object(reportes, "exportacion_service") as exportador,
    ):
        salida = accion(*entrada, formato="json")
    consulta.assert_called_once_with(DB, *filtros)
    assert salida is consulta.return_value
    assert not exportador.mock_calls


@pytest.mark.parametrize(
    "accion,entrada,argumentos",
    [
        (caja.abrir, (DATOS, DB, ACTOR), (DB, DATOS, ACTOR)),
        (caja.consultar, (9, DB, ACTOR), (DB, 9, ACTOR)),
        (caja.mover, (9, DATOS, DB, ACTOR), (DB, 9, ACTOR, DATOS)),
        (caja.cerrar, (9, DATOS, DB, ACTOR), (DB, 9, ACTOR, DATOS)),
    ],
)
def test_caja_conserva_operador_turno_y_datos(accion, entrada, argumentos):
    with patch.object(caja.caja_service, accion.__name__, autospec=True) as servicio:
        resultado = accion(*entrada)
    servicio.assert_called_once_with(*argumentos)
    assert resultado is servicio.return_value
