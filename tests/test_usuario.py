import pytest

from tests.conftest import CONTRASENA, crear_usuario, iniciar_sesion

pytestmark = pytest.mark.anyio
RUTA = "/api/usuarios"


def datos_cajero(**cambios):
    return {"nombre_completo": "Cajera de Prueba", "cedula": "1700000002",
            "correo": "cajera@example.org", "contrasena": CONTRASENA, "rol": "CAJERO", **cambios}


async def test_registrar_usuario_y_rechazar_duplicados(cliente, admin):
    creado = await cliente.post(RUTA, headers=admin, json=datos_cajero())
    assert creado.status_code == 201
    assert creado.json()["rol"]["nombre"] == "CAJERO"

    cedula = await cliente.post(RUTA, headers=admin, json=datos_cajero(correo="otra@example.org"))
    assert cedula.status_code == 409
    assert "cédula" in cedula.json()["detail"]
    correo = await cliente.post(RUTA, headers=admin, json=datos_cajero(cedula="1700000003"))
    assert correo.status_code == 409


@pytest.mark.parametrize("cambio", [{"cedula": "123"}, {"rol": "GERENTE"}, {"contrasena": "corta"},
                                    {"correo": "no-es-correo"}])
async def test_datos_invalidos(cliente, admin, cambio):
    assert (await cliente.post(RUTA, headers=admin, json=datos_cajero(**cambio))).status_code == 422


async def test_solo_el_administrador_gestiona_usuarios(cliente, admin):
    bodeguero = await crear_usuario(cliente, admin, "BODEGUERO", "1700000004")
    assert (await cliente.get(RUTA, headers=bodeguero)).status_code == 403
    assert (await cliente.post(RUTA, headers=bodeguero, json=datos_cajero())).status_code == 403


async def test_editar_rol_y_registrar_en_bitacora(cliente, admin):
    id_usuario = (await cliente.post(RUTA, headers=admin, json=datos_cajero())).json()["id"]
    editado = await cliente.patch(f"{RUTA}/{id_usuario}", headers=admin, json={"rol": "BODEGUERO"})
    assert editado.json()["rol"]["nombre"] == "BODEGUERO"
    registro = (await cliente.get("/api/bitacora?entidad=usuario", headers=admin)).json()[0]
    assert registro["accion"] == "EDITAR"
    assert "CAJERO" in registro["detalle_anterior"] and "BODEGUERO" in registro["detalle_nuevo"]


async def test_desactivar_quita_el_acceso(cliente, admin, cajero):
    usuarios = (await cliente.get(RUTA, headers=admin)).json()
    id_cajero = next(u["id"] for u in usuarios if u["rol"]["nombre"] == "CAJERO")
    respuesta = await cliente.patch(f"{RUTA}/{id_cajero}/desactivar", headers=admin)
    assert respuesta.json()["activo"] is False
    # El token emitido antes deja de servir y no puede iniciar otra sesión
    assert (await cliente.get("/api/productos", headers=cajero)).status_code == 401
    assert (await iniciar_sesion(cliente, "cajero@example.org")).status_code == 403


async def test_administrador_no_se_desactiva_a_si_mismo(cliente, admin):
    assert (await cliente.patch(f"{RUTA}/1/desactivar", headers=admin)).status_code == 422
    assert (await cliente.patch(f"{RUTA}/1", headers=admin, json={"rol": "CAJERO"})).status_code == 422


async def test_usuario_inexistente(cliente, admin):
    assert (await cliente.get(f"{RUTA}/99", headers=admin)).status_code == 404


@pytest.mark.parametrize("campo", ["nombre_completo", "correo", "rol", "contrasena"])
async def test_editar_usuario_con_null_responde_422(cliente, admin, campo):
    id_usuario = (await cliente.post(RUTA, headers=admin, json=datos_cajero())).json()["id"]
    respuesta = await cliente.patch(f"{RUTA}/{id_usuario}", headers=admin, json={campo: None})
    assert respuesta.status_code == 422
    assert respuesta.json()["detail"] == f"{campo}: No puede ser nulo"
