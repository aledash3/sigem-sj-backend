from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError

from app.services import compra_service, proveedor_service

pytestmark = pytest.mark.anyio

PROVEEDORES = "/api/proveedores"
PEDIDOS = "/api/pedidos"
COMPRAS = "/api/compras"

PROVEEDOR = {
    "ruc": "1790000000001",
    "razon_social": "Distribuidora Andina",
    "telefono": "0990000000",
    "correo": "ventas@example.org",
    "plazo_pago_dias": 30,
}


async def crear_proveedor(cliente, encabezado, **cambios):
    respuesta = await cliente.post(
        PROVEEDORES, headers=encabezado, json=PROVEEDOR | cambios
    )
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()


async def crear_producto(cliente, admin, codigo: str, nombre: str) -> dict:
    respuesta = await cliente.post(
        "/api/productos",
        headers=admin,
        json={
            "codigo_interno": codigo,
            "nombre": nombre,
            "id_categoria": 1,
            "costo_unitario": "1.00",
            "precio_venta": "2.00",
            "unidad_medida": "unidad",
        },
    )
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()


def detalle(producto: dict, cantidad: str, costo: str) -> dict:
    return {
        "id_producto": producto["id"],
        "cantidad": cantidad,
        "costo_unitario": costo,
    }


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
    assert (
        await cliente.get(f"{PROVEEDORES}?activo=true", headers=admin)
    ).json() == []
    assert len(
        (await cliente.get(f"{PROVEEDORES}?activo=false", headers=admin)).json()
    ) == 1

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
    respuesta = await cliente.post(
        PROVEEDORES, headers=admin, json=PROVEEDOR | cambio
    )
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
    assert (
        await cliente.get(PEDIDOS, headers=admin, params=rango)
    ).status_code == 422
    assert (
        await cliente.get(COMPRAS, headers=admin, params=rango)
    ).status_code == 422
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
        assert (
            await cliente.post(PEDIDOS, headers=admin, json=pedido | cambio)
        ).status_code == 422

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
        assert (
            await cliente.post(COMPRAS, headers=admin, json=compra | cambio)
        ).status_code == 422


async def test_proveedor_permisos_y_404(cliente, admin, cajero, bodeguero):
    proveedor = await crear_proveedor(cliente, bodeguero)
    assert proveedor["ruc"] == PROVEEDOR["ruc"]

    nuevo = PROVEEDOR | {"ruc": "1790000000002"}
    assert (
        await cliente.post(PROVEEDORES, headers=cajero, json=nuevo)
    ).status_code == 403
    assert (await cliente.get(PROVEEDORES, headers=cajero)).status_code == 200
    assert (await cliente.get(PROVEEDORES)).status_code == 401
    assert (
        await cliente.get(f"{PROVEEDORES}/999", headers=admin)
    ).status_code == 404
    assert (
        await cliente.patch(
            f"{PROVEEDORES}/999", headers=admin, json={"telefono": "1"}
        )
    ).status_code == 404


async def test_pedido_tres_productos_cancelacion_y_filtros(
    cliente, admin, producto
):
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
    assert (
        await cliente.get(f"{PEDIDOS}/{pedido['id']}", headers=admin)
    ).json()["id"] == pedido["id"]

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
    assert (
        await cliente.get(PEDIDOS, headers=admin, params={"estado": "PENDIENTE"})
    ).json() == []


async def test_pedido_invalido_y_proveedor_inactivo(
    cliente, admin, cajero, producto
):
    proveedor = await crear_proveedor(cliente, admin)
    datos = {
        "id_proveedor": proveedor["id"],
        "detalles": [detalle(producto, "1", "0.80")],
    }

    duplicado = datos | {
        "detalles": [detalle(producto, "1", "0.80"), detalle(producto, "2", "0.80")]
    }
    assert (
        await cliente.post(PEDIDOS, headers=admin, json=duplicado)
    ).status_code == 422
    cero = datos | {"detalles": [detalle(producto, "0", "0.80")]}
    assert (await cliente.post(PEDIDOS, headers=admin, json=cero)).status_code == 422
    ajeno = datos | {
        "detalles": [{"id_producto": 999, "cantidad": "1", "costo_unitario": "1"}]
    }
    assert (await cliente.post(PEDIDOS, headers=admin, json=ajeno)).status_code == 404
    sin_proveedor = datos | {"id_proveedor": 999}
    assert (
        await cliente.post(PEDIDOS, headers=admin, json=sin_proveedor)
    ).status_code == 404
    assert (
        await cliente.patch(
            f"{PEDIDOS}/999/estado",
            headers=admin,
            json={"estado": "CANCELADO"},
        )
    ).status_code == 404
    assert (await cliente.post(PEDIDOS, headers=cajero, json=datos)).status_code == 403

    await cliente.patch(
        f"{PROVEEDORES}/{proveedor['id']}", headers=admin, json={"activo": False}
    )
    assert (await cliente.post(PEDIDOS, headers=admin, json=datos)).status_code == 409
    assert (await cliente.get(f"{PEDIDOS}/999", headers=admin)).status_code == 404


async def test_proveedor_correo_hasta_120_caracteres(cliente, admin):
    correo_120 = "a" * 60 + "@" + "b" * 55 + ".com"
    correo_121 = "a" * 61 + "@" + "b" * 55 + ".com"
    assert len(correo_120) == 120 and len(correo_121) == 121

    valido = await cliente.post(
        PROVEEDORES, headers=admin, json=PROVEEDOR | {"correo": correo_120}
    )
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


async def test_compra_calcula_iva_al_15_por_ciento(cliente, admin, producto):
    proveedor = await crear_proveedor(cliente, admin)
    for item in (producto, await crear_producto(cliente, admin, "P02", "Yogur")):
        respuesta = await cliente.patch(
            f"/api/productos/{item['id']}", headers=admin, json={"tarifa_iva": "15"}
        )
        assert respuesta.status_code == 200, respuesta.text

    datos = {
        "id_proveedor": proveedor["id"],
        "numero": "F-IVA-15",
        "detalles": [detalle(producto, "2", "0.80")],
    }
    respuesta = await cliente.post(COMPRAS, headers=admin, json=datos)
    assert respuesta.status_code == 201, respuesta.text
    compra = respuesta.json()
    assert Decimal(compra["subtotal"]) == Decimal("1.60")
    assert Decimal(compra["valor_iva"]) == Decimal("0.24")
    assert Decimal(compra["monto_total"]) == Decimal("1.84")

    incoherente = datos | {"numero": "F-IVA-MAL", "valor_iva": "40.00"}
    rechazada = await cliente.post(COMPRAS, headers=admin, json=incoherente)
    assert rechazada.status_code == 422
    assert "IVA" in rechazada.json()["detail"]

    coherente = datos | {"numero": "F-IVA-BIEN", "valor_iva": "0.24"}
    assert (await cliente.post(COMPRAS, headers=admin, json=coherente)).status_code == 201


async def test_compra_pendiente_pago_y_duplicados(cliente, admin, producto):
    proveedor = await crear_proveedor(cliente, admin)
    yogur = await crear_producto(cliente, admin, "P02", "Yogur")
    for item in (producto, yogur):
        await cliente.patch(
            f"/api/productos/{item['id']}", headers=admin, json={"tarifa_iva": "15"}
        )
    datos = {
        "id_proveedor": proveedor["id"],
        "numero": "001-001-000000123",
        "fecha_compra": "2026-12-10",
        "detalles": [
            detalle(producto, "2", "0.80"),
            detalle(yogur, "3", "1.00"),
        ],
    }

    respuesta = await cliente.post(COMPRAS, headers=admin, json=datos)
    assert respuesta.status_code == 201, respuesta.text
    compra = respuesta.json()
    assert Decimal(compra["subtotal"]) == Decimal("4.60")
    assert Decimal(compra["valor_iva"]) == Decimal("0.69")
    assert Decimal(compra["monto_total"]) == Decimal("5.29")
    assert compra["estado_pago"] == "PENDIENTE"
    assert compra["estado_recepcion"] == "PENDIENTE"
    assert len(compra["detalles"]) == 2
    assert (
        await cliente.get(f"{COMPRAS}/{compra['id']}", headers=admin)
    ).json()["id"] == compra["id"]

    repetida = await cliente.post(COMPRAS, headers=admin, json=datos)
    assert repetida.status_code == 409
    assert "número" in repetida.json()["detail"]

    otro = await crear_proveedor(
        cliente, admin, ruc="1790000000002", razon_social="Otro proveedor"
    )
    assert (
        await cliente.post(COMPRAS, headers=admin, json=datos | {"id_proveedor": otro["id"]})
    ).status_code == 201

    pendientes = await cliente.get(
        COMPRAS,
        headers=admin,
        params={"id_proveedor": proveedor["id"], "estado_pago": "PENDIENTE"},
    )
    assert [c["id"] for c in pendientes.json()] == [compra["id"]]
    fuera_de_rango = await cliente.get(
        COMPRAS,
        headers=admin,
        params={"id_proveedor": proveedor["id"], "desde": "2026-12-11"},
    )
    assert fuera_de_rango.json() == []

    pagada = await cliente.patch(f"{COMPRAS}/{compra['id']}/pago", headers=admin)
    assert pagada.status_code == 200
    assert pagada.json()["estado_pago"] == "PAGADA"
    assert pagada.json()["fecha_pago"] is not None

    pendientes = await cliente.get(
        COMPRAS,
        headers=admin,
        params={"id_proveedor": proveedor["id"], "estado_pago": "PENDIENTE"},
    )
    assert pendientes.json() == []
    pagadas = await cliente.get(
        COMPRAS,
        headers=admin,
        params={"id_proveedor": proveedor["id"], "estado_pago": "PAGADA"},
    )
    assert [c["id"] for c in pagadas.json()] == [compra["id"]]
    assert (
        await cliente.patch(f"{COMPRAS}/{compra['id']}/pago", headers=admin)
    ).status_code == 409

    stock = await cliente.get(f"/api/productos/{producto['id']}", headers=admin)
    assert Decimal(stock.json()["stock_actual"]) == 0
    assert (await cliente.get(f"{COMPRAS}/999", headers=admin)).status_code == 404
    assert (
        await cliente.patch(f"{COMPRAS}/999/pago", headers=admin)
    ).status_code == 404

    sin_producto = datos | {
        "numero": "F-SIN-PRODUCTO",
        "detalles": [
            {"id_producto": 999, "cantidad": "1", "costo_unitario": "1.00"}
        ],
    }
    assert (
        await cliente.post(COMPRAS, headers=admin, json=sin_producto)
    ).status_code == 404
    sin_pedido = datos | {"numero": "F-SIN-PEDIDO", "id_pedido": 999}
    assert (
        await cliente.post(COMPRAS, headers=admin, json=sin_pedido)
    ).status_code == 404

    enorme = datos | {
        "numero": "F-ENORME",
        "detalles": [
            detalle(producto, "50", "9999999999.99"),
            detalle(yogur, "50", "9999999999.99"),
        ],
    }
    excedida = await cliente.post(COMPRAS, headers=admin, json=enorme)
    assert excedida.status_code == 422
    assert "máximo" in excedida.json()["detail"]


async def test_compra_con_pedido_cancelado_o_ajeno(cliente, admin, producto):
    proveedor = await crear_proveedor(cliente, admin)
    otro = await crear_proveedor(
        cliente, admin, ruc="1790000000002", razon_social="Otro proveedor"
    )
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


async def test_pedido_acepta_una_factura_con_detalles_coincidentes(
    cliente, admin, producto
):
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


async def test_compra_permisos_y_pago_solo_administrador(
    cliente, admin, cajero, bodeguero, producto
):
    proveedor = await crear_proveedor(cliente, bodeguero)
    datos = {
        "id_proveedor": proveedor["id"],
        "numero": "F-100",
        "detalles": [detalle(producto, "1", "0.80")],
    }
    assert (await cliente.post(COMPRAS, headers=cajero, json=datos)).status_code == 403
    compra = await cliente.post(COMPRAS, headers=bodeguero, json=datos)
    assert compra.status_code == 201
    compra = compra.json()
    assert (await cliente.get(COMPRAS, headers=cajero)).status_code == 200
    assert (
        await cliente.patch(f"{COMPRAS}/{compra['id']}/pago", headers=bodeguero)
    ).status_code == 403
    assert (
        await cliente.patch(f"{COMPRAS}/{compra['id']}/pago", headers=admin)
    ).status_code == 200


def test_errores_de_unicidad_no_reconocidos_se_repropagan():
    error = IntegrityError("INSERT", {}, Exception("otra restriccion"))
    with pytest.raises(IntegrityError):
        compra_service._duplicado(error)
    with pytest.raises(IntegrityError):
        proveedor_service._duplicado(error)


def test_servicios_rechazan_cantidades_no_positivas():
    from types import SimpleNamespace

    from app.services import pedido_service
    from app.services.errores import ErrorNegocio

    invalido = SimpleNamespace(
        cantidad=Decimal(0), costo_unitario=Decimal(0), id_producto=1
    )
    with pytest.raises(ErrorNegocio):
        compra_service._productos(None, [invalido])
    with pytest.raises(ErrorNegocio):
        pedido_service._validar_productos(None, [invalido])
