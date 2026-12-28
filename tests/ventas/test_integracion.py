from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from tests.apoyo_ventas import RUTA, crear_producto, poner_stock, stock, venta

pytestmark = pytest.mark.anyio
HOY_ECUADOR = datetime.now(ZoneInfo("America/Guayaquil")).date()


# --- Caso común de aceptación (página 11) ------------------------------------------------------


async def test_caso_comun_tres_unidades_de_diez_dolares(cliente, admin, cajero, motor):
    producto = await crear_producto(cliente, admin, "A10", "10.00")
    poner_stock(motor, producto["id"], 10)
    datos = venta("caja01-aceptacion", [(producto["id"], 3)], recibido="40.00")
    primera = (await cliente.post(RUTA, headers=cajero, json=datos)).json()
    assert Decimal(primera["total"]) == Decimal("30.00") and Decimal(primera["vuelto"]) == Decimal(
        "10.00"
    )
    assert (await cliente.post(RUTA, headers=cajero, json=datos)).status_code == 200
    assert stock(motor, producto["id"]) == 7
    totales = (await cliente.get(f"{RUTA}/turnos/1/totales", headers=cajero)).json()
    assert Decimal(totales["por_medio_pago"]["EFECTIVO"]) == Decimal("30.00")
    resumen = (await cliente.get("/api/caja/turnos/1", headers=cajero)).json()
    assert Decimal(resumen["efectivo_esperado"]) == Decimal("80.00")  # $50 iniciales + $30


async def test_integracion_inventario_venta_y_anulacion(cliente, admin, cajero, motor):
    producto = await crear_producto(cliente, admin, "L-FEFO", "6.70", "15", "Lácteo")
    for codigo, cantidad, dias in (("PRONTO", "10", 5), ("TARDE", "20", 30)):
        alta = await cliente.post(
            "/api/inventario/ajustes",
            headers=admin,
            json={
                "id_producto": producto["id"],
                "tipo": "ENTRADA",
                "cantidad": cantidad,
                "motivo": "Recepción de prueba",
                "codigo_lote": codigo,
                "fecha_caducidad": str(HOY_ECUADOR + timedelta(days=dias)),
            },
        )
        assert alta.status_code == 201, alta.text

    creada = await cliente.post(
        RUTA,
        headers=cajero,
        json=venta("flujo-inventario-venta", [(producto["id"], 12)], recibido="100"),
    )
    assert creada.status_code == 201, creada.text
    id_venta = creada.json()["id"]
    lotes = (
        await cliente.get(
            "/api/inventario/lotes",
            headers=admin,
            params={"id_producto": producto["id"], "solo_disponibles": False},
        )
    ).json()
    por_codigo = {lote["codigo_lote"]: lote for lote in lotes}
    assert stock(motor, producto["id"]) == 18
    assert Decimal(por_codigo["PRONTO"]["cantidad_inicial"]) == 10
    assert Decimal(por_codigo["PRONTO"]["cantidad_disponible"]) == 0
    assert Decimal(por_codigo["TARDE"]["cantidad_inicial"]) == 20
    assert Decimal(por_codigo["TARDE"]["cantidad_disponible"]) == 18

    anulada = await cliente.post(
        f"{RUTA}/{id_venta}/anulacion",
        headers=admin,
        json={"motivo": "Prueba de reintegro"},
    )
    assert anulada.status_code == 200, anulada.text
    lotes = (
        await cliente.get(
            "/api/inventario/lotes",
            headers=admin,
            params={"id_producto": producto["id"], "solo_disponibles": False},
        )
    ).json()
    por_codigo = {lote["codigo_lote"]: lote for lote in lotes}
    assert stock(motor, producto["id"]) == 30
    assert Decimal(por_codigo["PRONTO"]["cantidad_inicial"]) == 10
    assert Decimal(por_codigo["PRONTO"]["cantidad_disponible"]) == 10
    assert por_codigo["PRONTO"]["fecha_caducidad"] == str(HOY_ECUADOR + timedelta(days=5))
    assert Decimal(por_codigo["TARDE"]["cantidad_inicial"]) == 20
    assert Decimal(por_codigo["TARDE"]["cantidad_disponible"]) == 20
    assert por_codigo["TARDE"]["fecha_caducidad"] == str(HOY_ECUADOR + timedelta(days=30))

    kardex = (
        await cliente.get(
            "/api/inventario/kardex",
            headers=admin,
            params={"id_producto": producto["id"]},
        )
    ).json()
    salida = next(m for m in kardex if m["tipo"] == "SALIDA")
    reintegro = next(m for m in kardex if m["tipo"] == "REINTEGRO")
    assert salida["referencia"] == reintegro["referencia"] == f"VENTA-{id_venta}"
    assert Decimal(salida["cantidad"]) == -12
    assert Decimal(reintegro["cantidad"]) == 12
