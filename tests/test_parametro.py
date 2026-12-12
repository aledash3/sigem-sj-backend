from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.models.bitacora_auditoria import BitacoraAuditoria

pytestmark = pytest.mark.anyio


async def test_configurar_parametros_del_negocio(cliente, admin, cajero):
    datos = {"parametros": [{"clave": "dias_mora", "valor": "30"},
                            {"clave": "dias_aviso_caducidad", "valor": "7", "descripcion": "Alerta"}]}
    assert (await cliente.patch("/api/parametros", headers=cajero, json=datos)).status_code == 403
    respuesta = await cliente.patch("/api/parametros", headers=admin, json=datos)
    assert {p["clave"]: p["valor"] for p in respuesta.json()} == {"dias_aviso_caducidad": "7", "dias_mora": "30"}

    await cliente.patch("/api/parametros", headers=admin, json={"parametros": [{"clave": "dias_mora", "valor": "45"}]})
    parametros = (await cliente.get("/api/parametros", headers=cajero)).json()
    assert next(p["valor"] for p in parametros if p["clave"] == "dias_mora") == "45"
    registro = (await cliente.get("/api/bitacora?entidad=parametro_sistema", headers=admin)).json()[0]
    assert '"30"' in registro["detalle_anterior"] and '"45"' in registro["detalle_nuevo"]


@pytest.mark.parametrize("datos", [{"parametros": []}, {"parametros": [{"clave": "Mal Nombre", "valor": "1"}]}])
async def test_parametros_invalidos(cliente, admin, datos):
    assert (await cliente.patch("/api/parametros", headers=admin, json=datos)).status_code == 422


async def test_iva_por_categoria(cliente, admin, producto):
    respuesta = await cliente.patch("/api/categorias/1/iva", headers=admin, json={"tarifa_iva": "15"})
    assert respuesta.json()["productos_actualizados"] == 1
    actualizado = (await cliente.get(f"/api/productos/{producto['id']}", headers=admin)).json()
    assert Decimal(actualizado["tarifa_iva"]) == Decimal("15")
    assert (await cliente.patch("/api/categorias/99/iva", headers=admin, json={"tarifa_iva": "15"})).status_code == 404


async def test_bitacora_es_inmutable(cliente, admin, producto, motor):
    await cliente.patch(f"/api/productos/{producto['id']}/precio", headers=admin, json={"precio_venta": "2"})
    with Session(motor) as sesion:
        registro = sesion.scalar(select(BitacoraAuditoria))
        registro.accion = "MODIFICADA"
        with pytest.raises(PermissionError):
            sesion.flush()
        sesion.rollback()
        sesion.delete(sesion.scalar(select(BitacoraAuditoria)))
        with pytest.raises(PermissionError):
            sesion.flush()


async def test_datos_del_negocio_y_numeracion(cliente, admin):
    datos = {"parametros": [{"clave": "razon_social", "valor": "Minimarket San José"},
                            {"clave": "ruc", "valor": "1790000000001"},
                            {"clave": "establecimiento", "valor": "001"},
                            {"clave": "secuencial_factura", "valor": "0015"}]}
    respuesta = await cliente.patch("/api/parametros", headers=admin, json=datos)
    assert respuesta.status_code == 200
    valores = {p["clave"]: p["valor"] for p in respuesta.json()}
    assert valores["establecimiento"] == "001" and valores["secuencial_factura"] == "15"


@pytest.mark.parametrize(("clave", "valor"), [
    ("dias_mora", "treinta"), ("dias_mora", "0"), ("dias_aviso_caducidad", "-3"),
    ("compras_cliente_frecuente", "8.5"), ("ruc", "123"), ("establecimiento", "1"),
    ("clave_inventada", "1"),
])
async def test_tipos_y_rangos_de_parametros(cliente, admin, clave, valor):
    # El parámetro válido del mismo lote tampoco se guarda
    datos = {"parametros": [{"clave": "dias_mora", "valor": "30"}, {"clave": clave, "valor": valor}]}
    respuesta = await cliente.patch("/api/parametros", headers=admin, json=datos)
    assert respuesta.status_code == 422
    assert respuesta.json()["detail"].startswith(f"{clave}:")
    assert (await cliente.get("/api/parametros", headers=admin)).json() == []


async def test_productos_nuevos_heredan_el_iva_de_la_categoria(cliente, admin):
    lacteos = (await cliente.post("/api/categorias", headers=admin, json={"nombre": "Lácteos"})).json()
    otra = (await cliente.post("/api/categorias", headers=admin, json={"nombre": "Pan"})).json()
    await cliente.patch(f"/api/categorias/{lacteos['id']}/iva", headers=admin, json={"tarifa_iva": "15"})
    base = {"nombre": "Yogur", "precio_venta": "1", "unidad_medida": "unidad"}

    nuevo = (await cliente.post("/api/productos", headers=admin,
                                json={**base, "codigo_interno": "P10", "id_categoria": lacteos["id"]})).json()
    assert Decimal(nuevo["tarifa_iva"]) == 15
    assert Decimal(nuevo["categoria"]["tarifa_iva"]) == 15
    exento = (await cliente.post("/api/productos", headers=admin, json={
        **base, "codigo_interno": "P11", "id_categoria": lacteos["id"], "tarifa_iva": "0"})).json()
    assert Decimal(exento["tarifa_iva"]) == 0

    # Al pasar a otra categoría hereda la tarifa de la nueva
    movido = await cliente.patch(f"/api/productos/{nuevo['id']}", headers=admin, json={"id_categoria": otra["id"]})
    assert Decimal(movido.json()["tarifa_iva"]) == 0
    registro = (await cliente.get("/api/bitacora?entidad=categoria", headers=admin)).json()[0]
    assert '"0' in registro["detalle_anterior"] and '"15' in registro["detalle_nuevo"]


@pytest.mark.parametrize("sentencia", ["UPDATE bitacora_auditoria SET accion = 'MODIFICADA'",
                                       "DELETE FROM bitacora_auditoria"])
async def test_bitacora_es_inmutable_en_la_base_de_datos(cliente, admin, producto, motor, sentencia):
    """RNF-11: la regla la aplica la base de datos, no solo el ORM."""
    await cliente.patch(f"/api/productos/{producto['id']}/precio", headers=admin, json={"precio_venta": "2"})
    with motor.connect() as conexion:
        with pytest.raises(DBAPIError, match="no admite cambios"):
            conexion.execute(text(sentencia))
        conexion.rollback()
        assert conexion.scalar(text("SELECT accion FROM bitacora_auditoria")) == "CAMBIAR_PRECIO"
