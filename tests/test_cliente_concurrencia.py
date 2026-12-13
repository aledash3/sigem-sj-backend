"""Dos cajas no pueden superar juntas el límite. Requiere PostgreSQL exclusivo de pruebas."""

import asyncio
import os
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.schema import CreateSchema, DropSchema

from app.esquema import preparar_base_datos
from tests.apoyo_ventas import RUTA, abrir_turno, crear_producto, poner_stock, venta
from tests.conftest import CONTRASENA, autorizacion, iniciar_sesion

URL = os.getenv("PRUEBAS_POSTGRESQL_URL")
pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(not URL, reason="Requiere PRUEBAS_POSTGRESQL_URL"),
]


@pytest.fixture
def motor():
    esquema = "clientes_" + uuid4().hex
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


async def test_limite_compartido_entre_cajas(cliente, admin, cajero, comprador, motor):
    correo = "caja2@example.org"
    r = await cliente.post(
        "/api/usuarios",
        headers=admin,
        json={
            "nombre_completo": "Segundo Cajero",
            "cedula": "1700000004",
            "correo": correo,
            "contrasena": CONTRASENA,
            "rol": "CAJERO",
        },
    )
    assert r.status_code == 201, r.text
    otro = autorizacion((await iniciar_sesion(cliente, correo)).json()["access_token"])
    ficha = f"/api/clientes/{comprador['id']}"
    assert (
        await cliente.put(ficha + "/limite", headers=admin, json={"limite": 50})
    ).status_code == 200
    tareas = []
    for i, actor in enumerate([cajero, otro]):
        turno = await abrir_turno(cliente, actor)
        producto = await crear_producto(cliente, admin, f"SIM{i}", "35.00")
        poner_stock(motor, producto["id"], 1)
        datos = venta(
            f"credito-{i}",
            [(producto["id"], 1)],
            medio="FIADO",
            recibido=None,
            id_cliente=comprador["id"],
            id_turno=turno["id"],
        )
        tareas.append(cliente.post(RUTA, headers=actor, json=datos))
    respuestas = await asyncio.gather(*tareas)
    assert sorted(r.status_code for r in respuestas) == [201, 409]
    assert Decimal((await cliente.get(ficha, headers=admin)).json()["saldo"]) == 35
