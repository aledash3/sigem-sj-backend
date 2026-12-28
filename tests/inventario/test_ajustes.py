from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.usuario import Usuario
from app.services import inventario_service

from .apoyo import (
    HOY,
    RUTA,
    caducidad,
    crear_producto,
    stock,
)

pytestmark = pytest.mark.anyio


async def test_ajuste_con_lote_repetido(cliente, admin, producto):
    ajuste = {
        "id_producto": (
            await crear_producto(cliente, admin, producto, "P-DUP-AJ", "Ajuste", perecedero=False)
        )["id"],
        "tipo": "ENTRADA",
        "cantidad": "1",
        "motivo": "Conteo físico",
        "codigo_lote": "REPE",
    }
    assert (await cliente.post(f"{RUTA}/ajustes", headers=admin, json=ajuste)).status_code == 201
    assert (await cliente.post(f"{RUTA}/ajustes", headers=admin, json=ajuste)).status_code == 409


async def test_ajustes_permisos_motivo_y_caducidad(cliente, admin, bodeguero, producto):
    ruta = f"{RUTA}/ajustes"
    base = {
        "id_producto": producto["id"],
        "tipo": "ENTRADA",
        "cantidad": "5",
        "motivo": "Conteo físico",
    }
    assert (await cliente.post(ruta, headers=bodeguero, json=base)).status_code == 403
    assert (await cliente.post(ruta, headers=admin, json=base | {"motivo": "x"})).status_code == 422
    assert (await cliente.post(ruta, headers=admin, json=base)).status_code == 422
    assert (
        await cliente.post(
            ruta,
            headers=admin,
            json=base | {"fecha_caducidad": str(HOY - timedelta(days=2))},
        )
    ).status_code == 422

    alta = await cliente.post(
        ruta,
        headers=admin,
        json=base | {"fecha_caducidad": caducidad(producto, 10)["fecha_caducidad"]},
    )
    assert alta.status_code == 201, alta.text
    assert Decimal(alta.json()["stock_actual"]) == 5
    assert alta.json()["movimiento"]["tipo"] == "AJUSTE"
    assert Decimal(alta.json()["movimiento"]["cantidad"]) == 5
    assert alta.json()["movimiento"]["motivo"] == "Conteo físico"

    salida = await cliente.post(
        ruta,
        headers=admin,
        json={
            "id_producto": producto["id"],
            "tipo": "SALIDA",
            "cantidad": "3",
            "motivo": "Producto dañado",
        },
    )
    assert salida.status_code == 201, salida.text
    assert Decimal(salida.json()["stock_actual"]) == 2
    assert Decimal(salida.json()["movimiento"]["cantidad"]) == -3

    exceso = await cliente.post(
        ruta,
        headers=admin,
        json={
            "id_producto": producto["id"],
            "tipo": "SALIDA",
            "cantidad": "10",
            "motivo": "Producto dañado",
        },
    )
    assert exceso.status_code == 409
    assert await stock(cliente, admin, producto["id"]) == 2
    assert len((await cliente.get(f"{RUTA}/kardex", headers=admin)).json()) == 2

    assert (
        await cliente.post(
            ruta,
            headers=admin,
            json={
                "id_producto": producto["id"],
                "tipo": "SALIDA",
                "cantidad": "1",
                "motivo": "Producto dañado",
                "fecha_caducidad": str(HOY + timedelta(days=5)),
            },
        )
    ).status_code == 422

    no_perecedero = await crear_producto(
        cliente,
        admin,
        producto,
        "P-NO-PERE",
        "Arroz",
        perecedero=False,
    )
    sin_caducidad = await cliente.post(
        ruta,
        headers=admin,
        json={
            "id_producto": no_perecedero["id"],
            "tipo": "ENTRADA",
            "cantidad": "2",
            "motivo": "Sobrante de conteo",
        },
    )
    assert sin_caducidad.status_code == 201
    assert await stock(cliente, admin, no_perecedero["id"]) == 2

    await cliente.patch(f"/api/productos/{no_perecedero['id']}/desactivar", headers=admin)
    inactivo = await cliente.post(
        ruta,
        headers=admin,
        json={
            "id_producto": no_perecedero["id"],
            "tipo": "ENTRADA",
            "cantidad": "1",
            "motivo": "Sobrante de conteo",
        },
    )
    assert inactivo.status_code == 409


async def test_reintegro_despues_de_agotar_stock_maximo(cliente, admin, producto, motor):
    maximo = await crear_producto(
        cliente, admin, producto, "P-LOTE-MAX", "Máximo", perecedero=False
    )
    assert (
        await cliente.post(
            f"{RUTA}/ajustes",
            headers=admin,
            json={
                "id_producto": maximo["id"],
                "tipo": "ENTRADA",
                "cantidad": "999999999.999",
                "motivo": "Conteo físico",
                "codigo_lote": "MAX",
            },
        )
    ).status_code == 201
    lote_max = next(
        lote
        for lote in (
            await cliente.get(
                f"{RUTA}/lotes",
                headers=admin,
                params={"id_producto": maximo["id"]},
            )
        ).json()
        if lote["codigo_lote"] == "MAX"
    )
    with Session(motor) as sesion, sesion.begin():
        usuario = sesion.scalar(select(Usuario).where(Usuario.correo == "admin@example.org"))
        inventario_service.consumir(sesion, maximo["id"], Decimal("999999999.999"), usuario)
    with Session(motor) as sesion, sesion.begin():
        usuario = sesion.scalar(select(Usuario).where(Usuario.correo == "admin@example.org"))
        inventario_service.reintegrar(
            sesion,
            maximo["id"],
            Decimal(1),
            usuario,
            id_lote=lote_max["id"],
        )
    lotes_maximos = (
        await cliente.get(
            f"{RUTA}/lotes",
            headers=admin,
            params={"id_producto": maximo["id"], "solo_disponibles": False},
        )
    ).json()
    assert Decimal(lotes_maximos[0]["cantidad_inicial"]) == Decimal("999999999.999")
    assert Decimal(lotes_maximos[0]["cantidad_disponible"]) == 1
