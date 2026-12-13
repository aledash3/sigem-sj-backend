"""Concurrencia de recepciones de un pedido y su factura en PostgreSQL real."""

import asyncio
import os
from datetime import datetime, timedelta
from decimal import Decimal
from threading import Barrier
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema, DropSchema

from app.esquema import preparar_base_datos
from app.main import app
from app.models.inventario import LoteCaducidad, MovimientoInventario
from app.models.producto import Producto

URL = os.getenv("PRUEBAS_POSTGRESQL_URL")
pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(not URL, reason="Requiere PRUEBAS_POSTGRESQL_URL"),
]


@pytest.fixture
def motor():
    esquema = "inventario_" + uuid4().hex
    motor = create_engine(URL, connect_args={"options": f"-csearch_path={esquema}"})
    with motor.begin() as conexion:
        conexion.execute(CreateSchema(esquema))
    try:
        preparar_base_datos(motor)
        yield motor
    finally:
        with motor.begin() as conexion:
            conexion.execute(DropSchema(esquema, cascade=True))
        motor.dispose()


async def test_recepciones_concurrentes_pedido_y_factura_solo_aplican_una_vez(
    cliente, admin, producto, motor
):
    proveedor_respuesta = await cliente.post(
        "/api/proveedores",
        headers=admin,
        json={
            "ruc": "1790000000001",
            "razon_social": "Distribuidora Andina",
            "telefono": "0990000000",
            "correo": "ventas@example.org",
            "plazo_pago_dias": 30,
        },
    )
    assert proveedor_respuesta.status_code == 201, proveedor_respuesta.text
    proveedor = proveedor_respuesta.json()
    cantidad = "10"

    pedido_respuesta = await cliente.post(
        "/api/pedidos",
        headers=admin,
        json={
            "id_proveedor": proveedor["id"],
            "detalles": [{"id_producto": producto["id"], "cantidad": cantidad}],
        },
    )
    assert pedido_respuesta.status_code == 201, pedido_respuesta.text
    pedido = pedido_respuesta.json()

    compra_respuesta = await cliente.post(
        "/api/compras",
        headers=admin,
        json={
            "id_proveedor": proveedor["id"],
            "id_pedido": pedido["id"],
            "numero": "F-CONCURRENCIA",
            "detalles": [
                {
                    "id_producto": producto["id"],
                    "cantidad": cantidad,
                    "costo_unitario": "0.80",
                }
            ],
        },
    )
    assert compra_respuesta.status_code == 201, compra_respuesta.text
    compra = compra_respuesta.json()

    fecha = (
        datetime.now(ZoneInfo("America/Guayaquil")).date() + timedelta(days=30)
    ).isoformat()
    cuerpo_pedido = {
        "id_pedido": pedido["id"],
        "caducidades": [
            {"id_producto": producto["id"], "fecha_caducidad": fecha}
        ],
    }
    cuerpo_factura = {
        "id_compra": compra["id"],
        "caducidades": [
            {"id_producto": producto["id"], "fecha_caducidad": fecha}
        ],
    }
    barrera = Barrier(2)

    def enviar(cuerpo):
        barrera.wait(timeout=15)

        async def solicitud():
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://prueba"
            ) as http:
                return await http.post(
                    "/api/inventario/recepciones", headers=admin, json=cuerpo
                )

        return asyncio.run(solicitud())

    respuestas = await asyncio.gather(
        asyncio.to_thread(enviar, cuerpo_pedido),
        asyncio.to_thread(enviar, cuerpo_factura),
    )
    assert sorted(respuesta.status_code for respuesta in respuestas) == [201, 409], [
        (respuesta.status_code, respuesta.text) for respuesta in respuestas
    ]

    with Session(motor) as sesion:
        producto_recibido = sesion.get(Producto, producto["id"])
        lotes = list(
            sesion.scalars(
                select(LoteCaducidad).where(
                    LoteCaducidad.id_producto == producto["id"]
                )
            )
        )
        movimientos = list(
            sesion.scalars(
                select(MovimientoInventario).where(
                    MovimientoInventario.id_producto == producto["id"],
                    MovimientoInventario.tipo == "ENTRADA",
                )
            )
        )

    assert producto_recibido.stock_actual == 10
    assert len(lotes) == 1
    assert lotes[0].cantidad_inicial == 10
    assert lotes[0].cantidad_disponible == 10
    assert lotes[0].costo_unitario == Decimal("0.80")
    assert len(movimientos) == 1
    assert movimientos[0].cantidad == 10
