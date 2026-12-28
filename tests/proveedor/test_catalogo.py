import pytest

from .apoyo import (
    COMPRAS,
    PEDIDOS,
    PROVEEDOR,
    PROVEEDORES,
    crear_proveedor,
    detalle,
)

pytestmark = pytest.mark.anyio


async def test_proveedor_alta_edicion_y_ruc_duplicado(cliente, admin):
    proveedor = await crear_proveedor(cliente, admin)
    assert proveedor["activo"] is True
    assert proveedor["plazo_pago_dias"] == 30

    repetido = await cliente.post(
        PROVEEDORES,
        headers=admin,
        json=PROVEEDOR | {"razon_social": "Otro nombre"},
    )
    assert repetido.status_code == 409
    assert "RUC" in repetido.json()["detail"]
    assert len((await cliente.get(PROVEEDORES, headers=admin)).json()) == 1

    editado = await cliente.patch(
        f"{PROVEEDORES}/{proveedor['id']}",
        headers=admin,
        json={"telefono": "0980000000", "activo": False},
    )
    assert editado.status_code == 200
    assert editado.json()["telefono"] == "0980000000"
    assert editado.json()["activo"] is False

    assert (
        await cliente.get(f"{PROVEEDORES}/{proveedor['id']}", headers=admin)
    ).json() == editado.json()
    assert (await cliente.get(f"{PROVEEDORES}?activo=true", headers=admin)).json() == []
    assert len((await cliente.get(f"{PROVEEDORES}?activo=false", headers=admin)).json()) == 1

    segundo = await crear_proveedor(
        cliente, admin, ruc="1790000000002", razon_social="Segundo proveedor"
    )
    duplicado = await cliente.patch(
        f"{PROVEEDORES}/{segundo['id']}",
        headers=admin,
        json={"ruc": PROVEEDOR["ruc"]},
    )
    assert duplicado.status_code == 409
    assert "RUC" in duplicado.json()["detail"]


@pytest.mark.parametrize(
    "cambio",
    [
        {"ruc": "123"},
        {"ruc": "12345678901234"},
        {"ruc": "17900000000A1"},
        {"razon_social": " "},
        {"correo": "sin-arroba"},
        {"plazo_pago_dias": -1},
        {"plazo_pago_dias": 366},
    ],
)
async def test_proveedor_datos_invalidos(cliente, admin, cambio):
    respuesta = await cliente.post(PROVEEDORES, headers=admin, json=PROVEEDOR | cambio)
    assert respuesta.status_code == 422
    assert len((await cliente.get(PROVEEDORES, headers=admin)).json()) == 0


async def test_rechaza_ids_fechas_y_numeros_invalidos(cliente, admin, producto):
    for ruta in (
        f"{PROVEEDORES}/0",
        f"{PROVEEDORES}/-1",
        f"{PEDIDOS}/0",
        f"{COMPRAS}/-1",
    ):
        assert (await cliente.get(ruta, headers=admin)).status_code == 422

    rango = {"desde": "2026-12-31", "hasta": "2026-12-01"}
    assert (await cliente.get(PEDIDOS, headers=admin, params=rango)).status_code == 422
    assert (await cliente.get(COMPRAS, headers=admin, params=rango)).status_code == 422
    assert (
        await cliente.get(PROVEEDORES, headers=admin, params={"texto": "x" * 151})
    ).status_code == 422

    proveedor = await crear_proveedor(cliente, admin)
    pedido = {
        "id_proveedor": proveedor["id"],
        "detalles": [detalle(producto, "1", "0.80")],
    }
    for cambio in (
        {"id_proveedor": 0},
        {"detalles": [detalle(producto, "-1", "0.80")]},
        {"detalles": [detalle(producto, "1", "-0.01")]},
        {"detalles": [detalle(producto, "1", "0.80")] * 101},
    ):
        assert (await cliente.post(PEDIDOS, headers=admin, json=pedido | cambio)).status_code == 422

    compra = {
        "id_proveedor": proveedor["id"],
        "numero": "F-INVALIDA",
        "detalles": [detalle(producto, "1", "0.80")],
    }
    for cambio in (
        {"id_proveedor": -1},
        {"id_pedido": 0},
        {"valor_iva": "-1"},
        {"detalles": [detalle(producto, "-1", "0.80")]},
        {"detalles": [detalle(producto, "1", "-0.01")]},
        {"detalles": [detalle(producto, "999999999.999", "9999999999.99")]},
        {"detalles": [detalle(producto, "1", "0.80")] * 101},
    ):
        assert (await cliente.post(COMPRAS, headers=admin, json=compra | cambio)).status_code == 422


async def test_proveedor_permisos_y_404(cliente, admin, cajero, bodeguero):
    proveedor = await crear_proveedor(cliente, bodeguero)
    assert proveedor["ruc"] == PROVEEDOR["ruc"]

    nuevo = PROVEEDOR | {"ruc": "1790000000002"}
    assert (await cliente.post(PROVEEDORES, headers=cajero, json=nuevo)).status_code == 403
    assert (await cliente.get(PROVEEDORES, headers=cajero)).status_code == 200
    assert (await cliente.get(PROVEEDORES)).status_code == 401
    assert (await cliente.get(f"{PROVEEDORES}/999", headers=admin)).status_code == 404
    assert (
        await cliente.patch(f"{PROVEEDORES}/999", headers=admin, json={"telefono": "1"})
    ).status_code == 404


async def test_proveedor_correo_hasta_120_caracteres(cliente, admin):
    correo_120 = "a" * 60 + "@" + "b" * 55 + ".com"
    correo_121 = "a" * 61 + "@" + "b" * 55 + ".com"
    assert len(correo_120) == 120 and len(correo_121) == 121

    valido = await cliente.post(PROVEEDORES, headers=admin, json=PROVEEDOR | {"correo": correo_120})
    assert valido.status_code == 201, valido.text
    assert valido.json()["correo"] == correo_120

    largo = await cliente.post(
        PROVEEDORES,
        headers=admin,
        json=PROVEEDOR | {"correo": correo_121, "ruc": "1790000000002"},
    )
    assert largo.status_code == 422
    assert "correo" in largo.text

    editado = await cliente.patch(
        f"{PROVEEDORES}/{valido.json()['id']}",
        headers=admin,
        json={"correo": correo_121},
    )
    assert editado.status_code == 422
