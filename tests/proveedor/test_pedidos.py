from decimal import Decimal

import pytest

from .apoyo import (
    COMPRAS,
    PEDIDOS,
    PROVEEDORES,
    crear_producto,
    crear_proveedor,
    detalle,
)

pytestmark = pytest.mark.anyio


async def test_pedido_tres_productos_cancelacion_y_filtros(cliente, admin, producto):
    proveedor = await crear_proveedor(cliente, admin)
    yogur = await crear_producto(cliente, admin, "P02", "Yogur")
    queso = await crear_producto(cliente, admin, "P03", "Queso")
    datos = {
        "id_proveedor": proveedor["id"],
        "fecha": "2026-12-10",
        "detalles": [
            detalle(producto, "2", "0.80"),
            detalle(yogur, "3", "1.00"),
            detalle(queso, "1", "2.50"),
        ],
    }

    respuesta = await cliente.post(PEDIDOS, headers=admin, json=datos)
    assert respuesta.status_code == 201, respuesta.text
    pedido = respuesta.json()
    assert pedido["estado"] == "PENDIENTE"
    assert len(pedido["detalles"]) == 3
    assert pedido["proveedor"]["id"] == proveedor["id"]
    assert pedido["fecha"] == "2026-12-10"
    assert (await cliente.get(f"{PEDIDOS}/{pedido['id']}", headers=admin)).json()["id"] == pedido[
        "id"
    ]

    # Un pedido por sí solo no mueve existencias.
    stock = await cliente.get(f"/api/productos/{producto['id']}", headers=admin)
    assert Decimal(stock.json()["stock_actual"]) == 0

    cancelado = await cliente.patch(
        f"{PEDIDOS}/{pedido['id']}/estado",
        headers=admin,
        json={"estado": "CANCELADO"},
    )
    assert cancelado.status_code == 200
    assert cancelado.json()["estado"] == "CANCELADO"
    assert (
        await cliente.patch(
            f"{PEDIDOS}/{pedido['id']}/estado",
            headers=admin,
            json={"estado": "RECIBIDO"},
        )
    ).status_code == 409

    filtro = await cliente.get(
        PEDIDOS,
        headers=admin,
        params={"id_proveedor": proveedor["id"], "estado": "CANCELADO"},
    )
    assert [p["id"] for p in filtro.json()] == [pedido["id"]]
    assert (await cliente.get(PEDIDOS, headers=admin, params={"estado": "PENDIENTE"})).json() == []


async def test_pedido_invalido_y_proveedor_inactivo(cliente, admin, cajero, producto):
    proveedor = await crear_proveedor(cliente, admin)
    datos = {
        "id_proveedor": proveedor["id"],
        "detalles": [detalle(producto, "1", "0.80")],
    }

    duplicado = datos | {
        "detalles": [detalle(producto, "1", "0.80"), detalle(producto, "2", "0.80")]
    }
    assert (await cliente.post(PEDIDOS, headers=admin, json=duplicado)).status_code == 422
    cero = datos | {"detalles": [detalle(producto, "0", "0.80")]}
    assert (await cliente.post(PEDIDOS, headers=admin, json=cero)).status_code == 422
    ajeno = datos | {"detalles": [{"id_producto": 999, "cantidad": "1", "costo_unitario": "1"}]}
    assert (await cliente.post(PEDIDOS, headers=admin, json=ajeno)).status_code == 404
    sin_proveedor = datos | {"id_proveedor": 999}
    assert (await cliente.post(PEDIDOS, headers=admin, json=sin_proveedor)).status_code == 404
    assert (
        await cliente.patch(
            f"{PEDIDOS}/999/estado",
            headers=admin,
            json={"estado": "CANCELADO"},
        )
    ).status_code == 404
    assert (await cliente.post(PEDIDOS, headers=cajero, json=datos)).status_code == 403

    await cliente.patch(f"{PROVEEDORES}/{proveedor['id']}", headers=admin, json={"activo": False})
    assert (await cliente.post(PEDIDOS, headers=admin, json=datos)).status_code == 409
    assert (await cliente.get(f"{PEDIDOS}/999", headers=admin)).status_code == 404


async def test_compra_con_pedido_cancelado_o_ajeno(cliente, admin, producto):
    proveedor = await crear_proveedor(cliente, admin)
    otro = await crear_proveedor(cliente, admin, ruc="1790000000002", razon_social="Otro proveedor")
    pedido = await cliente.post(
        PEDIDOS,
        headers=admin,
        json={
            "id_proveedor": proveedor["id"],
            "detalles": [detalle(producto, "1", "0.80")],
        },
    )
    pedido = pedido.json()
    datos = {
        "id_proveedor": otro["id"],
        "id_pedido": pedido["id"],
        "numero": "F-001",
        "detalles": [detalle(producto, "1", "0.80")],
    }
    assert (await cliente.post(COMPRAS, headers=admin, json=datos)).status_code == 409

    datos["id_proveedor"] = proveedor["id"]
    assert (await cliente.post(COMPRAS, headers=admin, json=datos)).status_code == 201

    await cliente.patch(
        f"{PEDIDOS}/{pedido['id']}/estado",
        headers=admin,
        json={"estado": "CANCELADO"},
    )
    datos["numero"] = "F-002"
    assert (await cliente.post(COMPRAS, headers=admin, json=datos)).status_code == 409

    recibido = (
        await cliente.post(
            PEDIDOS,
            headers=admin,
            json={
                "id_proveedor": proveedor["id"],
                "detalles": [detalle(producto, "1", "0.80")],
            },
        )
    ).json()
    await cliente.patch(
        f"{PEDIDOS}/{recibido['id']}/estado",
        headers=admin,
        json={"estado": "RECIBIDO"},
    )
    datos |= {"id_pedido": recibido["id"], "numero": "F-003"}
    tardia = await cliente.post(COMPRAS, headers=admin, json=datos)
    assert tardia.status_code == 409
    assert "recibido" in tardia.json()["detail"]


async def test_pedido_acepta_una_factura_con_detalles_coincidentes(cliente, admin, producto):
    proveedor = await crear_proveedor(cliente, admin)
    pedido = (
        await cliente.post(
            PEDIDOS,
            headers=admin,
            json={
                "id_proveedor": proveedor["id"],
                "detalles": [detalle(producto, "10", "0.80")],
            },
        )
    ).json()
    datos = {
        "id_proveedor": proveedor["id"],
        "id_pedido": pedido["id"],
        "numero": "F-PEDIDO-1",
        "detalles": [detalle(producto, "4", "0.80")],
    }
    incoherente = await cliente.post(COMPRAS, headers=admin, json=datos)
    assert incoherente.status_code == 409
    assert "coincidir" in incoherente.json()["detail"]

    datos["detalles"] = [detalle(producto, "10", "0.80")]
    primera = await cliente.post(COMPRAS, headers=admin, json=datos)
    assert primera.status_code == 201, primera.text

    datos["numero"] = "F-PEDIDO-2"
    duplicada = await cliente.post(COMPRAS, headers=admin, json=datos)
    assert duplicada.status_code == 409
    assert "factura" in duplicada.json()["detail"]
