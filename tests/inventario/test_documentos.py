from decimal import Decimal

import pytest

from .apoyo import (
    RUTA,
    caducidad,
    crear_compra,
    crear_pedido,
    crear_producto,
    crear_proveedor,
)

pytestmark = pytest.mark.anyio


async def test_recepcion_pedido_usa_costo_de_factura_asociada(cliente, admin, producto):
    proveedor = await crear_proveedor(cliente, admin)
    pedido = await cliente.post(
        "/api/pedidos",
        headers=admin,
        json={
            "id_proveedor": proveedor["id"],
            "detalles": [{"id_producto": producto["id"], "cantidad": "10"}],
        },
    )
    assert pedido.status_code == 201, pedido.text
    assert Decimal(pedido.json()["detalles"][0]["costo_unitario"]) == 0
    compra = await crear_compra(
        cliente,
        admin,
        proveedor["id"],
        producto,
        "10",
        "F-COSTO-PEDIDO",
        id_pedido=pedido.json()["id"],
    )

    recibido = await cliente.post(
        f"{RUTA}/recepciones",
        headers=admin,
        json={
            "id_pedido": pedido.json()["id"],
            "caducidades": [caducidad(producto, 15)],
        },
    )

    assert recibido.status_code == 201, recibido.text
    lotes = (
        await cliente.get(f"{RUTA}/lotes", headers=admin, params={"id_producto": producto["id"]})
    ).json()
    assert len(lotes) == 1
    assert Decimal(lotes[0]["costo_unitario"]) == Decimal("0.80")
    assert Decimal(lotes[0]["cantidad_inicial"]) == Decimal(10)
    factura = await cliente.get(f"/api/compras/{compra['id']}", headers=admin)
    assert factura.json()["estado_recepcion"] == "RECIBIDA"


async def test_recepcion_rechaza_documentos_productos_y_lotes_invalidos(cliente, admin, producto):
    ruta = f"{RUTA}/recepciones"
    proveedor = await crear_proveedor(cliente, admin)
    assert (await cliente.post(ruta, headers=admin, json={"id_compra": 999})).status_code == 404
    assert (await cliente.post(ruta, headers=admin, json={"id_pedido": 999})).status_code == 404

    cancelado = await crear_pedido(cliente, admin, proveedor["id"], producto, "1")
    compra_cancelada = await crear_compra(
        cliente,
        admin,
        proveedor["id"],
        producto,
        "1",
        "F-CANCEL",
        id_pedido=cancelado["id"],
    )
    await cliente.patch(
        f"/api/pedidos/{cancelado['id']}/estado",
        headers=admin,
        json={"estado": "CANCELADO"},
    )
    respuesta = await cliente.post(
        ruta,
        headers=admin,
        json={
            "id_compra": compra_cancelada["id"],
            "caducidades": [caducidad(producto, 10)],
        },
    )
    assert respuesta.status_code == 409

    enlazado = await crear_pedido(cliente, admin, proveedor["id"], producto, "2")
    compra_enlazada = await crear_compra(
        cliente,
        admin,
        proveedor["id"],
        producto,
        "2",
        "F-ENLACE",
        id_pedido=enlazado["id"],
    )
    recibida = await cliente.post(
        ruta,
        headers=admin,
        json={
            "id_compra": compra_enlazada["id"],
            "caducidades": [caducidad(producto, 10)],
        },
    )
    assert recibida.status_code == 201, recibida.text
    consultado = await cliente.get(f"/api/pedidos/{enlazado['id']}", headers=admin)
    assert consultado.json()["estado"] == "RECIBIDO"
    assert consultado.json()["estado_recepcion"] == "RECIBIDA"

    inactivo = await crear_producto(
        cliente, admin, producto, "P-INACT-REC", "Inactivo", perecedero=False
    )
    compra_inactivo = await crear_compra(cliente, admin, proveedor["id"], inactivo, "1", "F-INACT")
    await cliente.patch(f"/api/productos/{inactivo['id']}/desactivar", headers=admin)
    assert (
        await cliente.post(ruta, headers=admin, json={"id_compra": compra_inactivo["id"]})
    ).status_code == 409

    lleno = await crear_producto(cliente, admin, producto, "P-LLENO", "Lleno", perecedero=False)
    assert (
        await cliente.post(
            f"{RUTA}/ajustes",
            headers=admin,
            json={
                "id_producto": lleno["id"],
                "tipo": "ENTRADA",
                "cantidad": "999999999.999",
                "motivo": "Conteo físico",
            },
        )
    ).status_code == 201
    compra_lleno = await crear_compra(cliente, admin, proveedor["id"], lleno, "1", "F-LLENO")
    assert (
        await cliente.post(ruta, headers=admin, json={"id_compra": compra_lleno["id"]})
    ).status_code == 422

    duplicado = await crear_producto(
        cliente, admin, producto, "P-DUP-LOTE", "Duplicado", perecedero=False
    )
    primera = await crear_compra(cliente, admin, proveedor["id"], duplicado, "1", "F-DUP-1")
    assert (
        await cliente.post(
            ruta,
            headers=admin,
            json={
                "id_compra": primera["id"],
                "caducidades": [caducidad(duplicado, 10, "LOTE-REPE")],
            },
        )
    ).status_code == 201
    segunda = await crear_compra(cliente, admin, proveedor["id"], duplicado, "1", "F-DUP-2")
    repeat = await cliente.post(
        ruta,
        headers=admin,
        json={
            "id_compra": segunda["id"],
            "caducidades": [caducidad(duplicado, 10, "LOTE-REPE")],
        },
    )
    assert repeat.status_code == 409
