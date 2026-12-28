from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.models.venta import ahora_ecuador
from tests.apoyo_ventas import abrir_turno, crear_producto, poner_stock, venta

from .apoyo import informe

pytestmark = pytest.mark.anyio


async def test_ventas_con_iva_mixto_conservan_importes_por_linea(
    cliente, admin, cajero, motor, monkeypatch
):
    instante = datetime(2026, 12, 12, 15, tzinfo=UTC)
    monkeypatch.setattr("app.services.venta_service.ahora_ecuador", lambda: instante)
    turno = await abrir_turno(cliente, cajero)
    exento = await crear_producto(cliente, admin, "EX", "5.00")
    gravado = await crear_producto(cliente, admin, "GR", "5.75", "15")
    for producto in (exento, gravado):
        poner_stock(motor, producto["id"], 2)
    datos = venta("iva-mixto", [(exento["id"], 1), (gravado["id"], 1)], id_turno=turno["id"])
    cobro = await cliente.post("/api/ventas", headers=cajero, json=datos)
    assert cobro.status_code == 201, cobro.text

    reporte = await informe(cliente, admin, "ventas")
    filas = {p["código"]: p for p in reporte["secciones"]["Productos"]}
    assert {k: p["venta"] for k, p in filas.items()} == {"EX": "5.00", "GR": "5.75"}
    for fila in filas.values():
        assert fila["base"] == "5.00"
        assert fila["utilidad"] == "4.00"
    assert reporte["secciones"]["Categorías"][0]["venta"] == "10.75"
    assert reporte["totales"]["venta"] == "10.75"


@pytest.mark.parametrize("cerrar_antes", [False, True])
async def test_cierre_con_fiado_anulado(cliente, admin, cajero, comprador, motor, cerrar_antes):
    hoy = ahora_ecuador().date()
    turno = await abrir_turno(cliente, cajero)
    producto = await crear_producto(cliente, admin, "FI", "35.00")
    poner_stock(motor, producto["id"], 1)
    limite = await cliente.put(
        f"/api/clientes/{comprador['id']}/limite", headers=admin, json={"limite": 50}
    )
    assert limite.status_code == 200
    datos = venta(
        "fiado-cierre",
        [(producto["id"], 1)],
        medio="FIADO",
        recibido=None,
        id_cliente=comprador["id"],
        id_turno=turno["id"],
    )
    cobro = await cliente.post("/api/ventas", headers=cajero, json=datos)
    assert cobro.status_code == 201, cobro.text
    id_venta = cobro.json()["id"]

    async def cerrar():
        respuesta = await cliente.post(
            f"/api/caja/turnos/{turno['id']}/cierre",
            headers=cajero,
            json={"efectivo_contado": "50.00", "transferencias_verificadas": "0.00"},
        )
        assert respuesta.is_success, respuesta.text
        return respuesta.json()

    if cerrar_antes:
        cierre = await cerrar()
    anulacion = await cliente.post(
        f"/api/ventas/{id_venta}/anulacion", headers=admin, json={"motivo": "Cobro duplicado"}
    )
    assert anulacion.status_code == 200, anulacion.text
    if not cerrar_antes:
        cierre = await cerrar()

    reporte = await informe(cliente, admin, "cierres", desde=hoy, hasta=ahora_ecuador().date())
    fila = reporte["secciones"]["Turnos"][0]
    assert Decimal(fila["fiado"]) == Decimal(cierre["ventas_fiado"]) == (35 if cerrar_antes else 0)
    assert Decimal(fila["egresos"]) == 0
    assert reporte["secciones"]["Anulaciones"] == [
        {"turno": turno["id"], "venta": str(id_venta), "estado": "Anulada", "monto": "35.00"}
    ]
