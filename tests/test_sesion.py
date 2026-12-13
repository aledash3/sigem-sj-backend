import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.usuario import Usuario
from tests.conftest import ADMIN, CONTRASENA, iniciar_sesion

pytestmark = pytest.mark.anyio


async def test_administrador_inicial_solo_una_vez(cliente):
    primero = await cliente.post("/api/sesiones/administrador-inicial", json=ADMIN)
    assert primero.status_code == 201
    assert primero.json()["rol"]["nombre"] == "ADMINISTRADOR"
    assert "hash_contrasena" not in primero.json()

    otro = {**ADMIN, "cedula": "1700000009", "correo": "otro@example.org"}
    assert (await cliente.post("/api/sesiones/administrador-inicial", json=otro)).status_code == 409


async def test_sesion_valida_identifica_al_usuario(cliente, admin):
    respuesta = await cliente.get("/api/sesiones/actual", headers=admin)
    assert respuesta.json()["correo"] == ADMIN["correo"]


async def test_token_invalido(cliente):
    respuesta = await cliente.get("/api/sesiones/actual", headers={"Authorization": "Bearer falso"})
    assert respuesta.status_code == 401


async def test_bloqueo_tras_cinco_fallos(cliente, admin):
    for _ in range(5):
        assert (await iniciar_sesion(cliente, ADMIN["correo"], "incorrecta")).status_code == 401
    # RNF-10: aun con la contraseña correcta, la cuenta queda bloqueada
    assert (await iniciar_sesion(cliente, ADMIN["correo"])).status_code == 423


async def test_cuatro_fallos_no_bloquean(cliente, admin):
    for _ in range(4):
        await iniciar_sesion(cliente, ADMIN["correo"], "incorrecta")
    assert (await iniciar_sesion(cliente, ADMIN["correo"])).status_code == 200


async def test_contrasena_cifrada_con_bcrypt(cliente, admin, motor):
    with Session(motor) as sesion:
        usuario = sesion.scalar(select(Usuario).where(Usuario.correo == ADMIN["correo"]))
    assert usuario.hash_contrasena.startswith("$2b$12$")
    assert CONTRASENA not in usuario.hash_contrasena
