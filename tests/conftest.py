import os
from uuid import uuid4

os.environ.setdefault("JWT_SECRETO", "secreto-solo-para-pruebas-con-32-caracteres-o-mas")

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from sqlalchemy.schema import CreateSchema, DropSchema

from app.database import obtener_sesion
from app.esquema import preparar_base_datos
from app.main import app

CONTRASENA = "Clave.Segura1"
ADMIN = {"nombre_completo": "Administradora de Prueba", "cedula": "1700000001",
         "correo": "admin@example.org", "contrasena": CONTRASENA}


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def motor():
    url_postgresql_pruebas = os.getenv("TEST_DATABASE_URL")
    if url_postgresql_pruebas:
        # Cada caso usa un esquema aislado; nunca elimina tablas de toda la base.
        esquema = "tests_" + uuid4().hex
        motor = create_engine(
            url_postgresql_pruebas,
            connect_args={"options": f"-csearch_path={esquema}"},
            pool_pre_ping=True,
        )
        with motor.begin() as conexion:
            conexion.execute(CreateSchema(esquema))
    else:
        # Cada prueba local usa una base SQLite en memoria, independiente.
        motor = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    try:
        preparar_base_datos(motor)
        yield motor
    finally:
        if url_postgresql_pruebas:
            with motor.begin() as conexion:
                conexion.execute(DropSchema(esquema, cascade=True))
        motor.dispose()


@pytest.fixture
async def cliente(motor):
    def sesion_de_prueba():
        with Session(motor) as sesion:
            yield sesion

    app.dependency_overrides[obtener_sesion] = sesion_de_prueba
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://prueba") as cliente:
            yield cliente
    finally:
        del app.dependency_overrides[obtener_sesion]


def autorizacion(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def iniciar_sesion(cliente, correo: str, contrasena: str = CONTRASENA):
    return await cliente.post("/api/sesiones", json={"correo": correo, "contrasena": contrasena})


@pytest.fixture
async def admin(cliente):
    await cliente.post("/api/sesiones/administrador-inicial", json=ADMIN)
    respuesta = await iniciar_sesion(cliente, ADMIN["correo"])
    return autorizacion(respuesta.json()["access_token"])


async def crear_usuario(cliente, admin, rol: str, cedula: str) -> dict[str, str]:
    correo = f"{rol.lower()}@example.org"
    await cliente.post("/api/usuarios", headers=admin, json={
        "nombre_completo": f"{rol.title()} de Prueba", "cedula": cedula,
        "correo": correo, "contrasena": CONTRASENA, "rol": rol,
    })
    respuesta = await iniciar_sesion(cliente, correo)
    return autorizacion(respuesta.json()["access_token"])


@pytest.fixture
async def cajero(cliente, admin):
    return await crear_usuario(cliente, admin, "CAJERO", "1700000002")


@pytest.fixture
async def bodeguero(cliente, admin):
    return await crear_usuario(cliente, admin, "BODEGUERO", "1700000003")


@pytest.fixture
async def producto(cliente, admin):
    categoria = await cliente.post("/api/categorias", headers=admin, json={"nombre": "Lácteos"})
    respuesta = await cliente.post("/api/productos", headers=admin, json={
        "codigo_interno": "P01", "codigo_barras": "7861234567890", "nombre": "Leche",
        "id_categoria": categoria.json()["id"], "costo_unitario": "0.80", "precio_venta": "1.10",
        "unidad_medida": "unidad", "stock_minimo": 5, "es_perecible": True,
    })
    return respuesta.json()


@pytest.fixture
async def comprador(cliente, cajero):
    respuesta = await cliente.post("/api/clientes", headers=cajero, json={
        "identificacion": "1710034065", "nombre_completo": "Ana Paz",
        "telefono": "0991112222", "correo": "ana@example.org",
    })
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()
