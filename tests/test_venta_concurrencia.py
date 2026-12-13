"""DA-02: registrar y anular a la vez sobre el mismo producto y turno, en PostgreSQL real.

SQLite no bloquea filas, así que esta prueba solo se ejecuta si se define PRUEBAS_POSTGRESQL_URL.
La prueba crea y elimina un esquema temporal propio. Por ejemplo:

    docker compose exec db createdb -U sigem sigem_pruebas
    docker compose exec -e PRUEBAS_POSTGRESQL_URL=postgresql+psycopg://sigem:CLAVE@db/sigem_pruebas \
        api python -m pytest -q tests/test_venta_concurrencia.py
"""

import asyncio
import os
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.schema import CreateSchema, DropSchema

from app.esquema import preparar_base_datos
from tests.apoyo_ventas import RUTA, abrir_turno, crear_producto, poner_stock, stock, venta

URL = os.environ.get("PRUEBAS_POSTGRESQL_URL")
pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(not URL, reason="Requiere PRUEBAS_POSTGRESQL_URL"),
]
PARES = 30
SIMULTANEAS = 8  # por debajo del tamaño del grupo de conexiones


@pytest.fixture
def motor():
    """Usa un esquema PostgreSQL temporal independiente para esta prueba."""
    esquema = "ventas_" + uuid4().hex
    motor = create_engine(
        URL,
        connect_args={"options": f"-csearch_path={esquema}"},
        pool_size=SIMULTANEAS + 2,
        max_overflow=0,
    )
    with motor.begin() as conexion:
        conexion.execute(CreateSchema(esquema))
    try:
        preparar_base_datos(motor)
        yield motor
    finally:
        with motor.begin() as conexion:
            conexion.execute(DropSchema(esquema, cascade=True))
        motor.dispose()


async def test_registrar_y_anular_a_la_vez_no_produce_interbloqueos(cliente, admin, cajero, motor):
    turno = await abrir_turno(cliente, cajero)
    producto = await crear_producto(cliente, admin, "C01", "1.00")
    poner_stock(motor, producto["id"], 1000)

    def cobro(origen: str) -> dict:
        return {**venta(origen, [(producto["id"], 1)], recibido="5.00"), "id_turno": turno["id"]}

    previas = [(await cliente.post(RUTA, headers=cajero, json=cobro(f"base-{i}"))).json()["id"]
               for i in range(PARES)]

    limite = asyncio.Semaphore(SIMULTANEAS)

    async def enviar(*args, **kwargs):
        async with limite:
            return await cliente.post(*args, **kwargs)

    tareas = []
    for i, id_venta in enumerate(previas):
        tareas.append(enviar(RUTA, headers=cajero, json=cobro(f"nueva-{i}")))
        tareas.append(enviar(f"{RUTA}/{id_venta}/anulacion", headers=admin,
                             json={"motivo": "Prueba de concurrencia"}))
    respuestas = await asyncio.gather(*tareas)

    assert sorted(r.status_code for r in respuestas) == [200] * PARES + [201] * PARES
    assert stock(motor, producto["id"]) == 1000 - PARES
    resumen = (await cliente.get(f"/api/caja/turnos/{turno['id']}", headers=cajero)).json()
    assert Decimal(resumen["efectivo_esperado"]) == Decimal(50 + PARES)
