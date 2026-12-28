from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError

from app.services import compra_service, proveedor_service

from .apoyo import (
    COMPRAS,
    crear_producto,
    crear_proveedor,
    detalle,
)

pytestmark = pytest.mark.anyio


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


@pytest.fixture
async def factura(cliente, admin, producto):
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
    return datos, yogur


@pytest.fixture
async def registrada(cliente, admin, factura):
    datos, _ = factura
    respuesta = await cliente.post(COMPRAS, headers=admin, json=datos)
    assert respuesta.status_code == 201, respuesta.text
    compra = respuesta.json()
    return compra


async def test_detalle_y_totales_de_compra(cliente, admin, registrada):
    compra = registrada
    assert Decimal(compra["subtotal"]) == Decimal("4.60")
    assert Decimal(compra["valor_iva"]) == Decimal("0.69")
    assert Decimal(compra["monto_total"]) == Decimal("5.29")
    assert compra["estado_pago"] == "PENDIENTE"
    assert compra["estado_recepcion"] == "PENDIENTE"
    assert len(compra["detalles"]) == 2
    assert (await cliente.get(f"{COMPRAS}/{compra['id']}", headers=admin)).json()["id"] == compra[
        "id"
    ]


async def test_numero_unico_por_proveedor(cliente, admin, registrada, factura):
    datos, _ = factura
    repetida = await cliente.post(COMPRAS, headers=admin, json=datos)
    assert repetida.status_code == 409
    assert "número" in repetida.json()["detail"]

    otro = await crear_proveedor(cliente, admin, ruc="1790000000002", razon_social="Otro proveedor")
    assert (
        await cliente.post(COMPRAS, headers=admin, json=datos | {"id_proveedor": otro["id"]})
    ).status_code == 201


async def test_pagar_una_sola_vez_y_filtrar_por_estado(cliente, admin, producto, registrada):
    compra = registrada
    pendientes = await cliente.get(
        COMPRAS,
        headers=admin,
        params={"id_proveedor": compra["id_proveedor"], "estado_pago": "PENDIENTE"},
    )
    assert [c["id"] for c in pendientes.json()] == [compra["id"]]
    fuera_de_rango = await cliente.get(
        COMPRAS,
        headers=admin,
        params={"id_proveedor": compra["id_proveedor"], "desde": "2026-12-11"},
    )
    assert fuera_de_rango.json() == []

    pagada = await cliente.patch(f"{COMPRAS}/{compra['id']}/pago", headers=admin)
    assert pagada.status_code == 200
    assert pagada.json()["estado_pago"] == "PAGADA"
    assert pagada.json()["fecha_pago"] is not None

    pendientes = await cliente.get(
        COMPRAS,
        headers=admin,
        params={"id_proveedor": compra["id_proveedor"], "estado_pago": "PENDIENTE"},
    )
    assert pendientes.json() == []
    pagadas = await cliente.get(
        COMPRAS,
        headers=admin,
        params={"id_proveedor": compra["id_proveedor"], "estado_pago": "PAGADA"},
    )
    assert [c["id"] for c in pagadas.json()] == [compra["id"]]
    assert (await cliente.patch(f"{COMPRAS}/{compra['id']}/pago", headers=admin)).status_code == 409

    stock = await cliente.get(f"/api/productos/{producto['id']}", headers=admin)
    assert Decimal(stock.json()["stock_actual"]) == 0


async def test_factura_inexistente(cliente, admin):
    assert (await cliente.get(f"{COMPRAS}/999", headers=admin)).status_code == 404
    assert (await cliente.patch(f"{COMPRAS}/999/pago", headers=admin)).status_code == 404


async def test_compra_con_referencias_invalidas_o_excedida(cliente, admin, producto, factura):
    datos, yogur = factura
    sin_producto = datos | {
        "numero": "F-SIN-PRODUCTO",
        "detalles": [{"id_producto": 999, "cantidad": "1", "costo_unitario": "1.00"}],
    }
    assert (await cliente.post(COMPRAS, headers=admin, json=sin_producto)).status_code == 404
    sin_pedido = datos | {"numero": "F-SIN-PEDIDO", "id_pedido": 999}
    assert (await cliente.post(COMPRAS, headers=admin, json=sin_pedido)).status_code == 404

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
    assert (await cliente.patch(f"{COMPRAS}/{compra['id']}/pago", headers=admin)).status_code == 200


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

    invalido = SimpleNamespace(cantidad=Decimal(0), costo_unitario=Decimal(0), id_producto=1)
    with pytest.raises(ErrorNegocio):
        compra_service._productos(None, [invalido])
    with pytest.raises(ErrorNegocio):
        pedido_service._validar_productos(None, [invalido])
