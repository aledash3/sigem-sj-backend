from datetime import timedelta
from decimal import Decimal

import pytest

from .apoyo import (
    HOY,
    RUTA,
    caducidad,
    stock,
)

pytestmark = pytest.mark.anyio


async def test_rechaza_identificadores_y_cantidades_invalidas(cliente, admin, producto):
    ruta_codigo = f"{RUTA}/productos/0/codigo-barras"
    assert (await cliente.patch(ruta_codigo, headers=admin, json={})).status_code == 422
    ruta_negativa = f"{RUTA}/productos/-1/codigo-barras"
    assert (await cliente.patch(ruta_negativa, headers=admin, json={})).status_code == 422

    etiquetas = {"id_productos": [0], "copias": 1}
    assert (
        await cliente.post(f"{RUTA}/etiquetas", headers=admin, json=etiquetas)
    ).status_code == 422
    demasiadas = {"id_productos": [producto["id"]] * 101}
    assert (
        await cliente.post(f"{RUTA}/etiquetas", headers=admin, json=demasiadas)
    ).status_code == 422
    for copias in (0, 51):
        assert (
            await cliente.post(
                f"{RUTA}/etiquetas",
                headers=admin,
                json={"id_productos": [producto["id"]], "copias": copias},
            )
        ).status_code == 422

    base = {
        "id_producto": producto["id"],
        "tipo": "ENTRADA",
        "cantidad": "1",
        "motivo": "Conteo físico",
    }
    for cantidad in ("0", "-5", "1.2345"):
        assert (
            await cliente.post(f"{RUTA}/ajustes", headers=admin, json=base | {"cantidad": cantidad})
        ).status_code == 422
    assert (
        await cliente.post(
            f"{RUTA}/recepciones",
            headers=admin,
            json={"id_compra": 0, "caducidades": []},
        )
    ).status_code == 422
    assert (
        await cliente.post(
            f"{RUTA}/recepciones",
            headers=admin,
            json={
                "id_compra": 1,
                "caducidades": [caducidad(producto, 1) for _ in range(101)],
            },
        )
    ).status_code == 422


async def test_limita_cantidades_y_totales(cliente, admin, producto):
    ruta = f"{RUTA}/ajustes"
    grande = {
        "id_producto": producto["id"],
        "tipo": "ENTRADA",
        "cantidad": "999999999.999",
        "motivo": "Conteo físico",
        "fecha_caducidad": caducidad(producto, 10)["fecha_caducidad"],
    }
    assert (await cliente.post(ruta, headers=admin, json=grande)).status_code == 201
    assert (
        await cliente.post(ruta, headers=admin, json=grande | {"cantidad": "1"})
    ).status_code == 422
    assert await stock(cliente, admin, producto["id"]) == Decimal("999999999.999")


async def test_alertas_umbral_y_permisos(cliente, admin, cajero, producto):
    alertas = (await cliente.get(f"{RUTA}/alertas", headers=cajero)).json()
    assert alertas["dias_aviso"] == 7
    assert [a["producto"]["id"] for a in alertas["stock_minimo"]] == [producto["id"]]

    await cliente.post(
        f"{RUTA}/ajustes",
        headers=admin,
        json={
            "id_producto": producto["id"],
            "tipo": "ENTRADA",
            "cantidad": "3",
            "motivo": "Conteo físico",
            "fecha_caducidad": caducidad(producto, 3)["fecha_caducidad"],
        },
    )
    alertas = (await cliente.get(f"{RUTA}/alertas", headers=admin)).json()
    assert len(alertas["por_caducar"]) == 1
    assert alertas["por_caducar"][0]["dias_restantes"] == 3
    assert Decimal(alertas["por_caducar"][0]["cantidad_disponible"]) == 3

    await cliente.patch(
        "/api/parametros",
        headers=admin,
        json={"parametros": [{"clave": "dias_aviso_caducidad", "valor": "1"}]},
    )
    alertas = (await cliente.get(f"{RUTA}/alertas", headers=admin)).json()
    assert alertas["dias_aviso"] == 1
    assert alertas["por_caducar"] == []
    assert (await cliente.get(f"{RUTA}/alertas")).status_code == 401


async def test_kardex_filtros_y_rango_invalido(cliente, admin, producto):
    assert (
        await cliente.get(
            f"{RUTA}/kardex",
            headers=admin,
            params={"desde": "2026-12-31", "hasta": "2026-12-01"},
        )
    ).status_code == 422
    assert (
        await cliente.get(f"{RUTA}/kardex", headers=admin, params={"tipo": "OTRO"})
    ).status_code == 422
    assert (await cliente.get(f"{RUTA}/kardex", headers=admin)).json() == []

    alta = await cliente.post(
        f"{RUTA}/ajustes",
        headers=admin,
        json={
            "id_producto": producto["id"],
            "tipo": "ENTRADA",
            "cantidad": "4",
            "motivo": "Conteo físico",
            "fecha_caducidad": caducidad(producto, 20)["fecha_caducidad"],
        },
    )
    assert alta.status_code == 201, alta.text
    filtrado = await cliente.get(
        f"{RUTA}/kardex",
        headers=admin,
        params={
            "id_producto": producto["id"],
            "tipo": "AJUSTE",
            "desde": "2020-01-01",
            "hasta": str(HOY + timedelta(days=2)),
        },
    )
    assert filtrado.status_code == 200
    assert len(filtrado.json()) == 1
    assert (
        await cliente.get(
            f"{RUTA}/kardex",
            headers=admin,
            params={"id_producto": producto["id"], "tipo": "SALIDA"},
        )
    ).json() == []
