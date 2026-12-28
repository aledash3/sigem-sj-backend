from decimal import Decimal

import pytest

from .apoyo import (
    RUTA,
    caducidad,
    crear_compra,
    crear_pedido,
    crear_proveedor,
    stock,
)

pytestmark = pytest.mark.anyio


async def test_recepcion_compra_caducidad_y_doble_recepcion(cliente, admin, producto):
    proveedor = await crear_proveedor(cliente, admin)
    compra = await crear_compra(cliente, admin, proveedor["id"], producto, "20", "F-001")
    ruta = f"{RUTA}/recepciones"

    sin_caducidad = await cliente.post(ruta, headers=admin, json={"id_compra": compra["id"]})
    assert sin_caducidad.status_code == 422
    assert await stock(cliente, admin, producto["id"]) == 0

    pasada = await cliente.post(
        ruta,
        headers=admin,
        json={"id_compra": compra["id"], "caducidades": [caducidad(producto, -2)]},
    )
    assert pasada.status_code == 422
    assert await stock(cliente, admin, producto["id"]) == 0

    ajeno = await cliente.post(
        ruta,
        headers=admin,
        json={
            "id_compra": compra["id"],
            "caducidades": [caducidad({"id": 999}, 10)],
        },
    )
    assert ajeno.status_code == 422

    valida = await cliente.post(
        ruta,
        headers=admin,
        json={
            "id_compra": compra["id"],
            "caducidades": [caducidad(producto, 30, "LOTE-F001")],
        },
    )
    assert valida.status_code == 201, valida.text
    recepcion = valida.json()
    assert recepcion["origen"] == "COMPRA" and recepcion["id_documento"] == compra["id"]
    movimiento = recepcion["movimientos"][0]
    assert movimiento["tipo"] == "ENTRADA"
    assert Decimal(movimiento["cantidad"]) == 20
    assert Decimal(movimiento["saldo"]) == 20
    assert movimiento["id_lote"] is not None

    assert await stock(cliente, admin, producto["id"]) == 20
    lotes = (
        await cliente.get(f"{RUTA}/lotes", headers=admin, params={"id_producto": producto["id"]})
    ).json()
    assert len(lotes) == 1
    assert lotes[0]["codigo_lote"] == "LOTE-F001"
    assert Decimal(lotes[0]["cantidad_disponible"]) == 20

    recibida = await cliente.get(f"/api/compras/{compra['id']}", headers=admin)
    assert recibida.json()["estado_recepcion"] == "RECIBIDA"

    repetida = await cliente.post(
        ruta,
        headers=admin,
        json={
            "id_compra": compra["id"],
            "caducidades": [caducidad(producto, 30, "OTRO")],
        },
    )
    assert repetida.status_code == 409
    assert await stock(cliente, admin, producto["id"]) == 20

    assert (
        await cliente.post(
            ruta,
            headers=admin,
            json={"id_compra": compra["id"], "id_pedido": 1},
        )
    ).status_code == 422
    assert (await cliente.post(ruta, headers=admin, json={})).status_code == 422
    assert (await cliente.get(RUTA + "/lotes")).status_code == 401


async def test_recepcion_pedido_y_doble_ingreso(cliente, admin, producto):
    proveedor = await crear_proveedor(cliente, admin)
    pedido = await crear_pedido(cliente, admin, proveedor["id"], producto, "3")
    ruta = f"{RUTA}/recepciones"

    assert (
        await cliente.post(ruta, headers=admin, json={"id_pedido": pedido["id"]})
    ).status_code == 422

    recibido = await cliente.post(
        ruta,
        headers=admin,
        json={
            "id_pedido": pedido["id"],
            "caducidades": [caducidad(producto, 15)],
        },
    )
    assert recibido.status_code == 201, recibido.text
    assert recibido.json()["origen"] == "PEDIDO"
    assert await stock(cliente, admin, producto["id"]) == 3

    consultado = await cliente.get(f"/api/pedidos/{pedido['id']}", headers=admin)
    assert consultado.json()["estado"] == "RECIBIDO"
    assert consultado.json()["estado_recepcion"] == "RECIBIDA"
    assert (
        await cliente.post(
            ruta,
            headers=admin,
            json={
                "id_pedido": pedido["id"],
                "caducidades": [caducidad(producto, 15)],
            },
        )
    ).status_code == 409

    cancelado = await crear_pedido(cliente, admin, proveedor["id"], producto, "2")
    await cliente.patch(
        f"/api/pedidos/{cancelado['id']}/estado",
        headers=admin,
        json={"estado": "CANCELADO"},
    )
    assert (
        await cliente.post(
            ruta,
            headers=admin,
            json={
                "id_pedido": cancelado["id"],
                "caducidades": [caducidad(producto, 15)],
            },
        )
    ).status_code == 409
    assert await stock(cliente, admin, producto["id"]) == 3


async def test_recepcion_pedido_sincroniza_factura_sin_duplicar_stock(cliente, admin, producto):
    proveedor = await crear_proveedor(cliente, admin)
    pedido = await crear_pedido(cliente, admin, proveedor["id"], producto, "3")
    compra = await crear_compra(
        cliente,
        admin,
        proveedor["id"],
        producto,
        "3",
        "F-SINCRONIZA",
        id_pedido=pedido["id"],
    )
    assert compra["estado_recepcion"] == "PENDIENTE"

    recibido = await cliente.post(
        f"{RUTA}/recepciones",
        headers=admin,
        json={
            "id_pedido": pedido["id"],
            "caducidades": [caducidad(producto, 15)],
        },
    )
    assert recibido.status_code == 201, recibido.text
    assert await stock(cliente, admin, producto["id"]) == 3

    factura = await cliente.get(f"/api/compras/{compra['id']}", headers=admin)
    assert factura.json()["estado_recepcion"] == "RECIBIDA"

    repetida = await cliente.post(
        f"{RUTA}/recepciones",
        headers=admin,
        json={
            "id_compra": compra["id"],
            "caducidades": [caducidad(producto, 15)],
        },
    )
    assert repetida.status_code == 409
    assert await stock(cliente, admin, producto["id"]) == 3
