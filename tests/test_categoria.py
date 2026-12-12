import pytest

pytestmark = pytest.mark.anyio
RUTA = "/api/categorias"


async def test_registro_y_consulta(cliente, admin):
    assert (await cliente.get(RUTA, headers=admin)).json() == []
    respuesta = await cliente.post(RUTA, headers=admin, json={"nombre": "  Lácteos  "})
    assert respuesta.status_code == 201
    assert respuesta.json() == {"id": 1, "nombre": "Lácteos", "descripcion": None, "tarifa_iva": "0.00"}
    assert (await cliente.get(RUTA, headers=admin)).json() == [respuesta.json()]


async def test_nombre_repetido(cliente, admin):
    datos = {"nombre": "Bebidas", "descripcion": "Agua y jugos"}
    creada = await cliente.post(RUTA, headers=admin, json=datos)
    assert creada.json()["descripcion"] == datos["descripcion"]
    repetida = await cliente.post(RUTA, headers=admin, json={"nombre": " bebidas "})
    assert repetida.status_code == 409
    assert len((await cliente.get(RUTA, headers=admin)).json()) == 1


@pytest.mark.parametrize("datos", [{}, {"nombre": " "}, {"nombre": "a" * 81}])
async def test_datos_invalidos(cliente, admin, datos):
    assert (await cliente.post(RUTA, headers=admin, json=datos)).status_code == 422
    assert (await cliente.get(RUTA, headers=admin)).json() == []


async def test_requiere_sesion_y_rol_administrador(cliente, cajero):
    assert (await cliente.get(RUTA)).status_code == 401
    assert (await cliente.post(RUTA, headers=cajero, json={"nombre": "Limpieza"})).status_code == 403
    assert (await cliente.get(RUTA, headers=cajero)).json() == []
