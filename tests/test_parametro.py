from decimal import Decimal

import pytest
from sqlalchemy import select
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
