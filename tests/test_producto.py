from decimal import Decimal

import pytest

pytestmark = pytest.mark.anyio
RUTA = "/api/productos"


async def test_registrar_devuelve_id_y_datos(producto):
    assert producto["id"] == 1
    assert producto["categoria"]["nombre"] == "Lácteos"
    assert Decimal(producto["precio_venta"]) == Decimal("1.10")
    assert Decimal(producto["stock_actual"]) == 0


async def test_codigo_repetido_no_inserta_otra_fila(cliente, admin, producto):
    datos = {"codigo_interno": "P01", "nombre": "Otra leche", "id_categoria": 1,
             "precio_venta": "1.00", "unidad_medida": "unidad"}
    respuesta = await cliente.post(RUTA, headers=admin, json=datos)
    assert respuesta.status_code == 409
    assert "código interno" in respuesta.json()["detail"]
    assert len((await cliente.get(RUTA, headers=admin)).json()) == 1


@pytest.mark.parametrize("cambio", [{"precio_venta": "-1"}, {"costo_unitario": "-0.01"},
                                    {"codigo_interno": ""}, {"tarifa_iva": "120"}])
async def test_montos_y_codigos_invalidos(cliente, admin, producto, cambio):
    datos = {"codigo_interno": "P02", "nombre": "Yogur", "id_categoria": 1,
             "precio_venta": "0.90", "unidad_medida": "unidad", **cambio}
    assert (await cliente.post(RUTA, headers=admin, json=datos)).status_code == 422


async def test_categoria_inexistente(cliente, admin):
    datos = {"codigo_interno": "P09", "nombre": "Pan", "id_categoria": 99,
             "precio_venta": "0.15", "unidad_medida": "unidad"}
    assert (await cliente.post(RUTA, headers=admin, json=datos)).status_code == 404


async def test_cajero_no_cambia_el_precio(cliente, cajero, producto):
    url = f"{RUTA}/{producto['id']}"
    respuesta = await cliente.patch(f"{url}/precio", headers=cajero, json={"precio_venta": "0.50"})
    assert respuesta.status_code == 403
    assert Decimal((await cliente.get(url, headers=cajero)).json()["precio_venta"]) == Decimal("1.10")


async def test_administrador_cambia_precio_y_bitacora_guarda_ambos(cliente, admin, producto):
    respuesta = await cliente.patch(f"{RUTA}/{producto['id']}/precio", headers=admin,
                                    json={"precio_venta": "1.25"})
    assert Decimal(respuesta.json()["precio_venta"]) == Decimal("1.25")
    registro = (await cliente.get("/api/bitacora?entidad=producto", headers=admin)).json()[0]
    assert registro["accion"] == "CAMBIAR_PRECIO"
    assert "1.1" in registro["detalle_anterior"] and "1.25" in registro["detalle_nuevo"]


async def test_editar_no_permite_cambiar_precio(cliente, admin, producto):
    url = f"{RUTA}/{producto['id']}"
    assert (await cliente.patch(url, headers=admin, json={"precio_venta": "9"})).status_code == 422
    editado = await cliente.patch(url, headers=admin, json={"nombre": "Leche entera", "stock_minimo": 8})
    assert editado.json()["nombre"] == "Leche entera"


async def test_desactivar_producto(cliente, admin, cajero, producto):
    url = f"{RUTA}/{producto['id']}"
    assert (await cliente.patch(f"{url}/desactivar", headers=cajero)).status_code == 403
    assert (await cliente.patch(f"{url}/desactivar", headers=admin)).json()["activo"] is False
    assert (await cliente.get(RUTA, headers=admin)).json() == []
    assert (await cliente.patch(f"{url}/precio", headers=admin, json={"precio_venta": "2"})).status_code == 422


async def test_buscar_por_nombre_y_codigo_de_barras(cliente, cajero, producto):
    assert [p["codigo_interno"] for p in (await cliente.get(f"{RUTA}?texto=lech", headers=cajero)).json()] == ["P01"]
    por_codigo = await cliente.get(f"{RUTA}/codigo-barras/7861234567890", headers=cajero)
    assert por_codigo.json()["nombre"] == "Leche"
    assert (await cliente.get(f"{RUTA}/codigo-barras/000", headers=cajero)).status_code == 404


@pytest.mark.parametrize("campo", ["nombre", "id_categoria", "costo_unitario", "unidad_medida",
                                   "tarifa_iva", "stock_minimo", "es_perecible"])
async def test_editar_con_null_responde_422(cliente, admin, producto, campo):
    url = f"{RUTA}/{producto['id']}"
    respuesta = await cliente.patch(url, headers=admin, json={campo: None})
    assert respuesta.status_code == 422
    assert respuesta.json()["detail"] == f"{campo}: No puede ser nulo"
    assert (await cliente.get(url, headers=admin)).json() == producto


async def test_editar_permite_quitar_el_codigo_de_barras(cliente, admin, producto):
    respuesta = await cliente.patch(f"{RUTA}/{producto['id']}", headers=admin, json={"codigo_barras": None})
    assert respuesta.status_code == 200 and respuesta.json()["codigo_barras"] is None
