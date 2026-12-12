import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base, obtener_sesion
from app.main import app

pytestmark = pytest.mark.anyio
RUTA = "/api/categorias"


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def cliente():
    # Cada prueba usa una base en memoria, independiente de PostgreSQL.
    motor = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(motor)

    def sesion_de_prueba():
        with Session(motor) as sesion:
            yield sesion

    app.dependency_overrides[obtener_sesion] = sesion_de_prueba
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://prueba"
        ) as cliente:
            yield cliente
    finally:
        del app.dependency_overrides[obtener_sesion]
        motor.dispose()


async def test_registro_y_consulta(cliente):
    assert (await cliente.get(RUTA)).json() == []
    respuesta = await cliente.post(RUTA, json={"nombre": "  Lácteos  "})
    assert respuesta.status_code == 201
    assert respuesta.json() == {"id": 1, "nombre": "Lácteos", "descripcion": None}
    assert (await cliente.get(RUTA)).json() == [respuesta.json()]


async def test_nombre_repetido(cliente):
    datos = {"nombre": "Bebidas", "descripcion": "Agua y jugos"}
    creada = await cliente.post(RUTA, json=datos)
    assert creada.json()["descripcion"] == datos["descripcion"]
    repetida = await cliente.post(RUTA, json={"nombre": " bebidas "})
    assert repetida.status_code == 409
    assert len((await cliente.get(RUTA)).json()) == 1


@pytest.mark.parametrize("datos", [{}, {"nombre": " "}, {"nombre": "a" * 81}])
async def test_datos_invalidos(cliente, datos):
    assert (await cliente.post(RUTA, json=datos)).status_code == 422
    assert (await cliente.get(RUTA)).json() == []
