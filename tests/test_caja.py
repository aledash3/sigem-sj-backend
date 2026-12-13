import json
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.usuario import Usuario
from app.services import caja_service
from app.services.errores import Conflicto, ErrorNegocio
from tests.conftest import crear_usuario

pytestmark = pytest.mark.anyio
RUTA = "/api/caja/turnos"
APERTURA = {"monto_inicial": "50.00"}
CIERRE = {"efectivo_contado": "50.00", "transferencias_verificadas": "0"}


async def abrir(cliente, usuario):
    respuesta = await cliente.post(RUTA, headers=usuario, json=APERTURA)
    assert respuesta.status_code == 201, respuesta.text
    turno = respuesta.json()
    assert turno["estado"] == "ABIERTO" and turno["fecha_apertura"]
    return turno


async def test_un_turno_por_usuario_y_permisos(cliente, admin, cajero):
    turno = await abrir(cliente, cajero)
    assert (await cliente.post(RUTA, headers=cajero, json=APERTURA)).status_code == 409
    otro = await abrir(cliente, admin)
    assert otro["id_usuario"] != turno["id_usuario"]
    assert (await cliente.get(f"{RUTA}/{otro['id']}", headers=cajero)).status_code == 403
    assert (await cliente.get(f"{RUTA}/{turno['id']}", headers=admin)).status_code == 200
    assert (await cliente.get(f"{RUTA}/999", headers=admin)).status_code == 404
    assert (await cliente.post(RUTA, json=APERTURA)).status_code == 401
    bodega = await crear_usuario(cliente, admin, "BODEGUERO", "1700000003")
    assert (await cliente.post(RUTA, headers=bodega, json=APERTURA)).status_code == 403


async def test_aceptacion_cierre_y_auditoria(cliente, cajero, admin, motor):
    turno = await abrir(cliente, cajero)
    turno_id = turno["id"]
    ruta = f"{RUTA}/{turno_id}"
    # Ventas y Clientes llaman a Caja dentro de sus propias transacciones.
    with Session(motor) as sesion, sesion.begin():
        usuario = sesion.get(Usuario, turno["id_usuario"])
        for medio, monto in [("EFECTIVO", "30"), ("QR", "15"), ("FIADO", "10")]:
            caja_service.registrar_venta(sesion, turno_id, usuario, medio, Decimal(monto), medio)
        caja_service.registrar_abono(sesion, turno_id, usuario, "A1", Decimal(10))

    with pytest.raises(Conflicto), Session(motor) as sesion, sesion.begin():
        usuario = sesion.get(Usuario, turno["id_usuario"])
        caja_service.registrar_abono(sesion, turno_id, usuario, "A1", Decimal(10))

    salida = {"tipo": "EGRESO", "monto": "15", "concepto": "Pago al panadero"}
    mov = await cliente.post(f"{ruta}/movimientos", headers=cajero, json=salida)
    assert mov.status_code == 201
    assert mov.json()["id_usuario"] == turno["id_usuario"]
    assert mov.json()["concepto"] == salida["concepto"]
    saldo = (await cliente.get(ruta, headers=cajero)).json()
    assert Decimal(saldo["ventas_efectivo"]) == 30
    assert Decimal(saldo["ventas_transferencia"]) == 15
    assert Decimal(saldo["ventas_fiado"]) == 10
    assert Decimal(saldo["ingresos"]) == 10
    assert Decimal(saldo["efectivo_esperado"]) == 75

    conteo = {"efectivo_contado": "73", "transferencias_verificadas": "15", "observacion": "  "}
    cierre = f"{ruta}/cierre"
    assert (await cliente.post(cierre, headers=cajero, json=conteo)).status_code == 422
    conteo["observacion"] = "Faltan dos dólares"
    respuesta = await cliente.post(cierre, headers=cajero, json=conteo)
    assert respuesta.status_code == 200
    resumen = (await cliente.get(ruta, headers=cajero)).json()
    assert resumen == respuesta.json()
    assert resumen["estado"] == "CERRADO" and resumen["fecha_cierre"]
    assert Decimal(resumen["diferencia"]) == -2
    assert Decimal(resumen["transferencias_verificadas"]) == 15
    registro = (await cliente.get("/api/bitacora?entidad=turno_caja", headers=admin)).json()
    assert len(registro) == 1 and registro[0]["id_usuario"] == turno["id_usuario"]
    assert Decimal(json.loads(registro[0]["detalle_nuevo"])["diferencia"]) == -2
    assert (await cliente.post(cierre, headers=cajero, json=CIERRE)).status_code == 409
    assert (await cliente.post(cierre, headers=admin, json=CIERRE)).status_code == 403
    assert (
        await cliente.post(f"{ruta}/movimientos", headers=cajero, json=salida)
    ).status_code == 409
    with pytest.raises(Conflicto), Session(motor) as sesion, sesion.begin():
        usuario = sesion.get(Usuario, turno["id_usuario"])
        caja_service.registrar_venta(sesion, turno_id, usuario, "otra", Decimal(1), "EFECTIVO")
    for sql in (
        "UPDATE turno_caja SET diferencia = 0",
        "DELETE FROM movimiento_caja",
        "UPDATE movimiento_caja SET monto = 1",
        (
            "INSERT INTO movimiento_caja (id_turno, id_usuario, tipo, concepto, monto, medio_pago) "
            "SELECT id, id_usuario, 'INGRESO', 'Extra', 1, 'EFECTIVO' FROM turno_caja"
        ),
    ):
        with pytest.raises(IntegrityError, match="cerrado"), motor.begin() as conexion:
            conexion.execute(text(sql))
    assert (await abrir(cliente, cajero))["id"] != turno_id


async def test_ingreso_y_cierre_exacto_con_centavos(cliente, cajero):
    turno = await abrir(cliente, cajero)
    ruta = f"{RUTA}/{turno['id']}"
    ingreso = {"tipo": "INGRESO", "monto": "0.15", "concepto": "Fondo extra"}
    for cambio in [{"monto": 0}, {"monto": "0.001"}, {"concepto": " "}, {"tipo": "VENTA"}]:
        r = await cliente.post(f"{ruta}/movimientos", headers=cajero, json=ingreso | cambio)
        assert r.status_code == 422
    assert (
        await cliente.post(f"{ruta}/movimientos", headers=cajero, json=ingreso)
    ).status_code == 201
    r = await cliente.post(
        f"{ruta}/cierre", headers=cajero, json=CIERRE | {"efectivo_contado": "50.15"}
    )
    assert r.status_code == 200
    assert Decimal(r.json()["diferencia"]) == 0


async def test_cobros_invalidos_y_reversion_de_venta(cliente, cajero, motor):
    turno = await abrir(cliente, cajero)
    for origen, monto, medio in [("", "2", "QR"), ("V1", "0.001", "EFECTIVO"), ("V1", "2", "OTRO")]:
        with pytest.raises(ErrorNegocio), Session(motor) as sesion, sesion.begin():
            usuario = sesion.get(Usuario, turno["id_usuario"])
            caja_service.registrar_venta(
                sesion, turno["id"], usuario, origen, Decimal(monto), medio
            )
    with Session(motor) as sesion:
        usuario = sesion.get(Usuario, turno["id_usuario"])
        caja_service.registrar_venta(
            sesion, turno["id"], usuario, "V1", Decimal(15), "TRANSFERENCIA"
        )
        sesion.rollback()
    resumen = (await cliente.get(f"{RUTA}/{turno['id']}", headers=cajero)).json()
    assert Decimal(resumen["ventas_transferencia"]) == 0


async def test_descuadre_positivo_requiere_observacion(cliente, cajero):
    turno = await abrir(cliente, cajero)
    ruta = f"{RUTA}/{turno['id']}/cierre"
    datos = CIERRE | {"efectivo_contado": "50.01"}
    assert (await cliente.post(ruta, headers=cajero, json=datos)).status_code == 422
    respuesta = await cliente.post(ruta, headers=cajero, json=datos | {"observacion": "Sobrante"})
    assert Decimal(respuesta.json()["diferencia"]) == Decimal("0.01")
