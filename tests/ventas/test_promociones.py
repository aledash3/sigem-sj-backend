from decimal import Decimal

import pytest

from tests.apoyo_ventas import RUTA, stock

pytestmark = pytest.mark.anyio


# --- Cotización y promociones (RF-VEN-02 a 05) ------------------------------------------------


async def test_cotizacion_no_guarda_ni_descuenta(cliente, cajero, motor, queso):
    respuesta = await cliente.post(
        f"{RUTA}/cotizacion",
        headers=cajero,
        json={"detalles": [{"id_producto": queso["id"], "cantidad": 3}]},
    )
    assert Decimal(respuesta.json()["total"]) == Decimal("20.10")
    assert stock(motor, queso["id"]) == 10
    assert (await cliente.get(RUTA, headers=cajero)).json() == []


async def test_promocion_vigente_se_aplica(cliente, admin, cajero, queso):
    promo = {
        "nombre": "Queso 10 %",
        "id_producto": queso["id"],
        "porcentaje": "10",
        "fecha_inicio": "2020-01-01",
        "fecha_fin": "2099-12-31",
        "cantidad_minima": 2,
    }
    assert (await cliente.post("/api/promociones", headers=cajero, json=promo)).status_code == 403
    creada = await cliente.post("/api/promociones", headers=admin, json=promo)
    assert creada.status_code == 201

    una = await cliente.post(
        f"{RUTA}/cotizacion",
        headers=cajero,
        json={"detalles": [{"id_producto": queso["id"], "cantidad": 1}]},
    )
    assert Decimal(una.json()["descuento"]) == 0  # no alcanza la cantidad mínima
    dos = (
        await cliente.post(
            f"{RUTA}/cotizacion",
            headers=cajero,
            json={"detalles": [{"id_producto": queso["id"], "cantidad": 2}]},
        )
    ).json()
    assert Decimal(dos["descuento"]) == Decimal("1.34")
    assert Decimal(dos["total"]) == Decimal("12.06")
    assert dos["detalles"][0]["id_promocion"] == creada.json()["id"]


async def test_promocion_vencida_o_desactivada_no_aplica(cliente, admin, cajero, queso):
    vencida = {
        "nombre": "Vieja",
        "id_producto": queso["id"],
        "porcentaje": "50",
        "fecha_inicio": "2020-01-01",
        "fecha_fin": "2020-01-31",
    }
    await cliente.post("/api/promociones", headers=admin, json=vencida)
    vigente = (
        await cliente.post(
            "/api/promociones",
            headers=admin,
            json={
                **vencida,
                "nombre": "Categoría",
                "id_producto": None,
                "id_categoria": queso["categoria"]["id"],
                "fecha_fin": "2099-01-01",
            },
        )
    ).json()
    await cliente.patch(f"/api/promociones/{vigente['id']}/desactivar", headers=admin)
    cotizacion = (
        await cliente.post(
            f"{RUTA}/cotizacion",
            headers=cajero,
            json={"detalles": [{"id_producto": queso["id"], "cantidad": 1}]},
        )
    ).json()
    assert Decimal(cotizacion["descuento"]) == 0
    assert (await cliente.get("/api/promociones", headers=cajero)).json() == []


@pytest.mark.parametrize(
    "cambio",
    [
        {"id_categoria": 1},
        {"id_producto": None},
        {"fecha_fin": "2019-01-01"},
        {"porcentaje": "0"},
        {"porcentaje": "101"},
    ],
)
async def test_promocion_invalida(cliente, admin, queso, cambio):
    datos = {
        "nombre": "X",
        "id_producto": queso["id"],
        "porcentaje": "10",
        "fecha_inicio": "2020-01-01",
        "fecha_fin": "2020-12-31",
        **cambio,
    }
    assert (await cliente.post("/api/promociones", headers=admin, json=datos)).status_code == 422
