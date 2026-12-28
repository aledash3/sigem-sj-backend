from io import BytesIO

import pytest
from openpyxl import load_workbook
from pypdf import PdfReader

from tests.conftest import crear_usuario

from .apoyo import FECHAS, FILTROS, RUTA, informe

pytestmark = pytest.mark.anyio


async def test_roles_y_fechas(cliente, admin, cajero, fuentes):
    bodega = await crear_usuario(cliente, admin, "BODEGUERO", "1700000003")
    for nombre in ("inventario", "ventas", "sin-movimiento", "mensual"):
        r = await cliente.get(
            RUTA + nombre, headers=cajero, params=FILTROS[nombre] | {"formato": "xlsx"}
        )
        assert r.status_code == 403
    assert (await informe(cliente, cajero, "cierres"))["totales"]["turnos"] == 0
    assert (
        await cliente.get(RUTA + "cierres", headers=cajero, params=FECHAS | {"id_cajero": 1})
    ).status_code == 403
    assert (await cliente.get(RUTA + "cierres", headers=bodega, params=FECHAS)).status_code == 403
    assert (await cliente.get(RUTA + "diario")).status_code == 401
    for nombre, params in [
        ("ventas", FECHAS | {"desde": "2026-12-15"}),
        ("mensual", {"anio": 2026, "mes": 13}),
        ("diario", {"formato": "csv"}),
        ("sin-movimiento", {"dias": 0}),
    ]:
        assert (await cliente.get(RUTA + nombre, headers=admin, params=params)).status_code == 422


async def test_fuentes_pendientes_sin_inventar_totales(cliente, admin, monkeypatch):
    monkeypatch.setattr("app.repositories.reporte_repository.tabla", lambda sesion, nombre: None)
    for nombre in ("ventas", "sin-movimiento", "clientes-frecuentes", "mensual"):
        r = await informe(cliente, admin, nombre)
        assert r["avisos"] and not r["totales"]
    assert (await informe(cliente, admin, "diario"))["avisos"]
    for formato in ("pdf", "xlsx"):
        respuesta = await cliente.get(
            RUTA + "mensual", headers=admin, params=FILTROS["mensual"] | {"formato": formato}
        )
        assert respuesta.status_code == 200
        if formato == "pdf":
            assert (
                "Fuente pendiente" in PdfReader(BytesIO(respuesta.content)).pages[0].extract_text()
            )
        else:
            assert (
                "Fuente pendiente"
                in load_workbook(BytesIO(respuesta.content))["Resumen"]["A3"].value
            )
