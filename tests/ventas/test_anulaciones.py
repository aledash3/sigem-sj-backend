from decimal import Decimal

import pytest

from tests.apoyo_ventas import RUTA, poner_stock, stock, venta

pytestmark = pytest.mark.anyio


# --- Anulación (RF-VEN-12 y 13) ----------------------------------------------------------------


async def test_anulacion_repone_una_sola_vez(cliente, admin, cajero, motor, queso):
    poner_stock(motor, queso["id"], 20)
    creada = (
        await cliente.post(
            RUTA, headers=cajero, json=venta("a-1", [(queso["id"], 4)], recibido="30")
        )
    ).json()
    assert stock(motor, queso["id"]) == 16
    url = f"{RUTA}/{creada['id']}/anulacion"

    assert (
        await cliente.post(url, headers=cajero, json={"motivo": "Error de digitación"})
    ).status_code == 403
    assert (await cliente.post(url, headers=admin, json={})).status_code == 422
    assert (await cliente.post(url, headers=admin, json={"motivo": "no"})).status_code == 422

    anulada = await cliente.post(url, headers=admin, json={"motivo": "Error de digitación"})
    assert anulada.status_code == 200
    assert anulada.json()["estado"] == "ANULADA"
    assert anulada.json()["motivo_anulacion"] == "Error de digitación"
    assert stock(motor, queso["id"]) == 20

    assert (
        await cliente.post(url, headers=admin, json={"motivo": "Error de digitación"})
    ).status_code == 409
    assert stock(motor, queso["id"]) == 20
    bitacora = (await cliente.get("/api/bitacora?entidad=venta", headers=admin)).json()
    assert [r["accion"] for r in bitacora] == ["ANULAR"]


async def test_anular_inexistente(cliente, admin):
    assert (
        await cliente.post(f"{RUTA}/99/anulacion", headers=admin, json={"motivo": "Prueba"})
    ).status_code == 404


async def test_totales_del_turno_excluyen_anuladas(cliente, admin, cajero, queso):
    await cliente.post(RUTA, headers=cajero, json=venta("tt-1", [(queso["id"], 1)]))
    await cliente.post(
        RUTA,
        headers=cajero,
        json=venta(
            "tt-2",
            [(queso["id"], 1)],
            medio="QR",
            recibido=None,
            referencia_pago="QR-1",
            pago_verificado=True,
        ),
    )
    anulada = (
        await cliente.post(RUTA, headers=cajero, json=venta("tt-3", [(queso["id"], 2)]))
    ).json()
    await cliente.post(
        f"{RUTA}/{anulada['id']}/anulacion", headers=admin, json={"motivo": "Devolución"}
    )

    totales = (await cliente.get(f"{RUTA}/turnos/1/totales", headers=cajero)).json()
    assert Decimal(totales["por_medio_pago"]["EFECTIVO"]) == Decimal("6.70")
    assert Decimal(totales["por_medio_pago"]["QR"]) == Decimal("6.70")
    assert Decimal(totales["total"]) == Decimal("13.40")
    assert totales["ventas_confirmadas"] == 2
    assert totales["ventas_anuladas"] == 1 and Decimal(totales["total_anulado"]) == Decimal("13.40")
    assert len((await cliente.get(f"{RUTA}?estado=ANULADA", headers=cajero)).json()) == 1
    assert len((await cliente.get(f"{RUTA}?id_turno=2", headers=cajero)).json()) == 0
    assert (
        len((await cliente.get(f"{RUTA}?desde=2020-01-01&hasta=2099-01-01", headers=cajero)).json())
        == 3
    )


async def test_ticket(cliente, admin, cajero, queso):
    creada = (
        await cliente.post(RUTA, headers=cajero, json=venta("tk-1", [(queso["id"], 2)]))
    ).json()
    ticket = await cliente.get(f"{RUTA}/{creada['id']}/ticket", headers=cajero)
    assert ticket.headers["content-type"].startswith("text/plain")
    texto = ticket.text
    assert "Queso" in texto and "13.40" in texto and "6.60" in texto
    assert (await cliente.get(f"{RUTA}/{creada['id']}", headers=cajero)).json()[
        "id_origen"
    ] == "tk-1"
    assert (await cliente.get(f"{RUTA}/99", headers=cajero)).status_code == 404
