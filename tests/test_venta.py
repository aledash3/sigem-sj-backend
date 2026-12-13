"""Casos de la ficha del issue #4 (guía, página 7) y del caso común de aceptación (página 11)."""

from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from app.services import venta_integraciones
from app.services.errores import Conflicto
from tests.apoyo_ventas import RUTA, abrir_turno, crear_producto, poner_stock, stock, venta
from tests.conftest import CONTRASENA, autorizacion, crear_usuario, iniciar_sesion

pytestmark = pytest.mark.anyio
HOY_ECUADOR = datetime.now(ZoneInfo("America/Guayaquil")).date()


@pytest.fixture(autouse=True)
async def turno(cliente, cajero):
    """Caja (#5) exige un turno abierto del cajero; es el turno 1 de cada prueba."""
    return await abrir_turno(cliente, cajero)


@pytest.fixture
async def queso(cliente, admin, motor):
    """$6,70 finales con IVA 15 % (precio de la ficha) y 10 unidades."""
    producto = await crear_producto(cliente, admin, "Q01", "6.70", "15", "Queso")
    poner_stock(motor, producto["id"], 10)
    return producto


# --- Ficha 01: importes, vuelto e idempotencia ---------------------------------------------

async def test_cobro_en_efectivo_y_vuelto(cliente, cajero, motor, queso):
    respuesta = await cliente.post(RUTA, headers=cajero, json=venta("caja01-0007", [(queso["id"], 2)]))
    assert respuesta.status_code == 201, respuesta.text
    cuerpo = respuesta.json()
    assert Decimal(cuerpo["total"]) == Decimal("13.40")
    assert Decimal(cuerpo["vuelto"]) == Decimal("6.60")
    assert Decimal(cuerpo["subtotal_gravado"]) == Decimal("11.65")
    assert Decimal(cuerpo["iva"]) == Decimal("1.75")
    assert cuerpo["tipo_comprobante"] == "TICKET" and cuerpo["estado"] == "CONFIRMADA"
    assert cuerpo["id_usuario"] == 2 and cuerpo["fecha_hora"]
    assert stock(motor, queso["id"]) == 8


async def test_reenvio_del_mismo_id_no_duplica_cobro_ni_stock(cliente, cajero, motor, queso):
    datos = venta("caja01-0008", [(queso["id"], 2)])
    primera = await cliente.post(RUTA, headers=cajero, json=datos)
    segunda = await cliente.post(RUTA, headers=cajero, json=datos)
    assert segunda.status_code == 200
    assert segunda.json()["id"] == primera.json()["id"]
    assert len((await cliente.get(RUTA, headers=cajero)).json()) == 1
    assert stock(motor, queso["id"]) == 8


async def test_mismo_id_de_origen_con_otro_contenido(cliente, cajero, queso):
    await cliente.post(RUTA, headers=cajero, json=venta("caja01-0009", [(queso["id"], 2)]))
    otra = await cliente.post(RUTA, headers=cajero, json=venta("caja01-0009", [(queso["id"], 1)]))
    assert otra.status_code == 409


async def test_lineas_repetidas_se_suman(cliente, cajero, motor, queso):
    respuesta = await cliente.post(RUTA, headers=cajero, json=venta("c-1", [(queso["id"], 1), (queso["id"], 1)]))
    assert len(respuesta.json()["detalles"]) == 1
    assert Decimal(respuesta.json()["total"]) == Decimal("13.40")
    assert stock(motor, queso["id"]) == 8


async def test_efectivo_insuficiente(cliente, cajero, motor, queso):
    respuesta = await cliente.post(RUTA, headers=cajero, json=venta("c-2", [(queso["id"], 2)], recibido="10.00"))
    assert respuesta.status_code == 422
    assert "no cubre" in respuesta.json()["detail"]
    assert stock(motor, queso["id"]) == 10


async def test_efectivo_sin_monto_recibido(cliente, cajero, queso):
    respuesta = await cliente.post(RUTA, headers=cajero, json=venta("c-3", [(queso["id"], 1)], recibido=None))
    assert respuesta.status_code == 422
    assert "monto_recibido" in respuesta.json()["detail"]


async def test_bodeguero_y_anonimo_no_venden(cliente, admin, queso):
    bodeguero = await crear_usuario(cliente, admin, "BODEGUERO", "1700000003")
    assert (await cliente.post(RUTA, headers=bodeguero, json=venta("c-4", [(queso["id"], 1)]))).status_code == 403
    assert (await cliente.post(RUTA, json=venta("c-4", [(queso["id"], 1)]))).status_code == 401


# --- Stock y productos ----------------------------------------------------------------------

async def test_stock_insuficiente_no_deja_cambios(cliente, admin, cajero, motor, queso):
    pan = await crear_producto(cliente, admin, "P10", "0.15")
    poner_stock(motor, pan["id"], 3)
    respuesta = await cliente.post(RUTA, headers=cajero, json=venta("c-5", [(pan["id"], 2), (queso["id"], 11)],
                                                                     recibido="100.00"))
    assert respuesta.status_code == 409
    assert "Queso: stock insuficiente" in respuesta.json()["detail"]
    assert stock(motor, pan["id"]) == 3 and stock(motor, queso["id"]) == 10
    assert (await cliente.get(RUTA, headers=cajero)).json() == []


async def test_producto_inexistente_o_desactivado(cliente, admin, cajero, queso):
    assert (await cliente.post(RUTA, headers=cajero, json=venta("c-6", [(99, 1)]))).status_code == 404
    await cliente.patch(f"/api/productos/{queso['id']}/desactivar", headers=admin)
    respuesta = await cliente.post(RUTA, headers=cajero, json=venta("c-7", [(queso["id"], 1)]))
    assert respuesta.status_code == 422


@pytest.mark.parametrize("detalles", [[], [{"id_producto": 1, "cantidad": 0}], [{"id_producto": 1, "cantidad": -1}]])
async def test_carrito_invalido(cliente, cajero, queso, detalles):
    datos = {"id_origen": "c-8", "id_turno": 1, "medio_pago": "EFECTIVO", "monto_recibido": "5", "detalles": detalles}
    assert (await cliente.post(RUTA, headers=cajero, json=datos)).status_code == 422


# --- Ficha 02: medios de pago ----------------------------------------------------------------

async def test_transferencia_y_qr_requieren_verificacion(cliente, cajero, queso):
    sin_verificar = venta("t-1", [(queso["id"], 1)], medio="TRANSFERENCIA", recibido=None, referencia_pago="BP-123")
    assert (await cliente.post(RUTA, headers=cajero, json=sin_verificar)).status_code == 422
    sin_referencia = venta("t-1", [(queso["id"], 1)], medio="QR", recibido=None, pago_verificado=True)
    assert (await cliente.post(RUTA, headers=cajero, json=sin_referencia)).status_code == 422


@pytest.mark.parametrize("medio", ["TRANSFERENCIA", "QR"])
async def test_transferencia_o_qr_verificado(cliente, cajero, medio, queso):
    datos = venta("t-2", [(queso["id"], 1)], medio=medio, recibido=None, referencia_pago="REF-9",
                  pago_verificado=True)
    cuerpo = (await cliente.post(RUTA, headers=cajero, json=datos)).json()
    assert cuerpo["medio_pago"] == medio
    assert Decimal(cuerpo["monto_recibido"]) == Decimal("6.70") and Decimal(cuerpo["vuelto"]) == 0


async def test_fiado_requiere_cliente(cliente, cajero, queso):
    datos = venta("f-1", [(queso["id"], 1)], medio="FIADO", recibido=None)
    assert (await cliente.post(RUTA, headers=cajero, json=datos)).status_code == 422


async def test_fiado_sin_credito_no_cambia_venta_ni_stock_ni_deuda(comprador, cliente, cajero, motor, queso, monkeypatch):
    deudas = []

    def credito_insuficiente(sesion, id_cliente, id_venta, monto, usuario):
        deudas.append(monto)  # simula que Clientes alcanzó a escribir antes de fallar
        raise Conflicto("El cliente no tiene crédito disponible.")

    monkeypatch.setattr(venta_integraciones, "registrar_fiado", credito_insuficiente)
    datos = venta("f-2", [(queso["id"], 2)], medio="FIADO", recibido=None, id_cliente=1)
    respuesta = await cliente.post(RUTA, headers=cajero, json=datos)
    assert respuesta.status_code == 409
    assert stock(motor, queso["id"]) == 10
    assert (await cliente.get(RUTA, headers=cajero)).json() == []


async def test_fiado_con_credito(comprador, cliente, cajero, motor, queso, monkeypatch):
    deudas = []
    monkeypatch.setattr(venta_integraciones, "registrar_fiado",
                        lambda sesion, id_cliente, id_venta, monto, usuario: deudas.append((id_cliente, monto)))
    datos = venta("f-3", [(queso["id"], 1)], medio="FIADO", recibido=None, id_cliente=1)
    cuerpo = (await cliente.post(RUTA, headers=cajero, json=datos)).json()
    assert cuerpo["medio_pago"] == "FIADO" and cuerpo["id_cliente"] == 1
    assert deudas == [(1, Decimal("6.70"))]
    assert stock(motor, queso["id"]) == 9


async def test_fiado_sin_registro_se_rechaza(cliente, cajero, queso):
    datos = venta("f-4", [(queso["id"], 1)], medio="FIADO", recibido=None, id_cliente=1)
    respuesta = await cliente.post(RUTA, headers=cajero, json=datos)
    assert respuesta.status_code == 409 and "cliente registrado" in respuesta.json()["detail"]


# --- Caja (#5) --------------------------------------------------------------------------------

async def test_venta_queda_en_el_turno_de_caja(cliente, cajero, queso, turno):
    await cliente.post(RUTA, headers=cajero, json=venta("cj-1", [(queso["id"], 2)]))
    await cliente.post(RUTA, headers=cajero, json=venta("cj-2", [(queso["id"], 1)], medio="TRANSFERENCIA",
                                                         recibido=None, referencia_pago="BP-1",
                                                         pago_verificado=True))
    await cliente.post(RUTA, headers=cajero, json=venta("cj-1", [(queso["id"], 2)]))  # reenvío
    resumen = (await cliente.get(f"/api/caja/turnos/{turno['id']}", headers=cajero)).json()
    assert Decimal(resumen["ventas_efectivo"]) == Decimal("13.40")  # el vuelto no entra en caja
    assert Decimal(resumen["ventas_transferencia"]) == Decimal("6.70")  # no suma efectivo
    assert Decimal(resumen["efectivo_esperado"]) == Decimal("63.40")


async def test_turno_cerrado_no_admite_ventas(cliente, cajero, motor, queso, turno):
    cierre = await cliente.post(f"/api/caja/turnos/{turno['id']}/cierre", headers=cajero,
                                json={"efectivo_contado": "50.00", "transferencias_verificadas": "0.00"})
    assert cierre.status_code == 200, cierre.text
    respuesta = await cliente.post(RUTA, headers=cajero, json=venta("cj-3", [(queso["id"], 1)]))
    assert respuesta.status_code == 409
    assert stock(motor, queso["id"]) == 10


async def test_turno_de_otro_cajero_o_inexistente(cliente, admin, motor, queso):
    await cliente.post("/api/usuarios", headers=admin, json={
        "nombre_completo": "Otro Cajero", "cedula": "1700000004", "correo": "otro@example.org",
        "contrasena": CONTRASENA, "rol": "CAJERO"})
    otro = autorizacion((await iniciar_sesion(cliente, "otro@example.org")).json()["access_token"])
    assert (await cliente.post(RUTA, headers=otro, json=venta("cj-4", [(queso["id"], 1)]))).status_code == 403
    datos = {**venta("cj-5", [(queso["id"], 1)]), "id_turno": 99}
    assert (await cliente.post(RUTA, headers=otro, json=datos)).status_code == 404
    assert stock(motor, queso["id"]) == 10


# --- Cotización y promociones (RF-VEN-02 a 05) ------------------------------------------------

async def test_cotizacion_no_guarda_ni_descuenta(cliente, cajero, motor, queso):
    respuesta = await cliente.post(f"{RUTA}/cotizacion", headers=cajero,
                                   json={"detalles": [{"id_producto": queso["id"], "cantidad": 3}]})
    assert Decimal(respuesta.json()["total"]) == Decimal("20.10")
    assert stock(motor, queso["id"]) == 10
    assert (await cliente.get(RUTA, headers=cajero)).json() == []


async def test_promocion_vigente_se_aplica(cliente, admin, cajero, queso):
    promo = {"nombre": "Queso 10 %", "id_producto": queso["id"], "porcentaje": "10",
             "fecha_inicio": "2020-01-01", "fecha_fin": "2099-12-31", "cantidad_minima": 2}
    assert (await cliente.post("/api/promociones", headers=cajero, json=promo)).status_code == 403
    creada = await cliente.post("/api/promociones", headers=admin, json=promo)
    assert creada.status_code == 201

    una = await cliente.post(f"{RUTA}/cotizacion", headers=cajero,
                             json={"detalles": [{"id_producto": queso["id"], "cantidad": 1}]})
    assert Decimal(una.json()["descuento"]) == 0  # no alcanza la cantidad mínima
    dos = (await cliente.post(f"{RUTA}/cotizacion", headers=cajero,
                              json={"detalles": [{"id_producto": queso["id"], "cantidad": 2}]})).json()
    assert Decimal(dos["descuento"]) == Decimal("1.34")
    assert Decimal(dos["total"]) == Decimal("12.06")
    assert dos["detalles"][0]["id_promocion"] == creada.json()["id"]


async def test_promocion_vencida_o_desactivada_no_aplica(cliente, admin, cajero, queso):
    vencida = {"nombre": "Vieja", "id_producto": queso["id"], "porcentaje": "50",
               "fecha_inicio": "2020-01-01", "fecha_fin": "2020-01-31"}
    await cliente.post("/api/promociones", headers=admin, json=vencida)
    vigente = (await cliente.post("/api/promociones", headers=admin, json={
        **vencida, "nombre": "Categoría", "id_producto": None, "id_categoria": queso["categoria"]["id"],
        "fecha_fin": "2099-01-01"})).json()
    await cliente.patch(f"/api/promociones/{vigente['id']}/desactivar", headers=admin)
    cotizacion = (await cliente.post(f"{RUTA}/cotizacion", headers=cajero,
                                     json={"detalles": [{"id_producto": queso["id"], "cantidad": 1}]})).json()
    assert Decimal(cotizacion["descuento"]) == 0
    assert (await cliente.get("/api/promociones", headers=cajero)).json() == []


@pytest.mark.parametrize("cambio", [{"id_categoria": 1}, {"id_producto": None}, {"fecha_fin": "2019-01-01"},
                                    {"porcentaje": "0"}, {"porcentaje": "101"}])
async def test_promocion_invalida(cliente, admin, queso, cambio):
    datos = {"nombre": "X", "id_producto": queso["id"], "porcentaje": "10",
             "fecha_inicio": "2020-01-01", "fecha_fin": "2020-12-31", **cambio}
    assert (await cliente.post("/api/promociones", headers=admin, json=datos)).status_code == 422


# --- Anulación (RF-VEN-12 y 13) ----------------------------------------------------------------

async def test_anulacion_repone_una_sola_vez(cliente, admin, cajero, motor, queso):
    poner_stock(motor, queso["id"], 20)
    creada = (await cliente.post(RUTA, headers=cajero, json=venta("a-1", [(queso["id"], 4)], recibido="30"))).json()
    assert stock(motor, queso["id"]) == 16
    url = f"{RUTA}/{creada['id']}/anulacion"

    assert (await cliente.post(url, headers=cajero, json={"motivo": "Error de digitación"})).status_code == 403
    assert (await cliente.post(url, headers=admin, json={})).status_code == 422
    assert (await cliente.post(url, headers=admin, json={"motivo": "no"})).status_code == 422

    anulada = await cliente.post(url, headers=admin, json={"motivo": "Error de digitación"})
    assert anulada.status_code == 200
    assert anulada.json()["estado"] == "ANULADA"
    assert anulada.json()["motivo_anulacion"] == "Error de digitación"
    assert stock(motor, queso["id"]) == 20

    assert (await cliente.post(url, headers=admin, json={"motivo": "Error de digitación"})).status_code == 409
    assert stock(motor, queso["id"]) == 20
    bitacora = (await cliente.get("/api/bitacora?entidad=venta", headers=admin)).json()
    assert [r["accion"] for r in bitacora] == ["ANULAR"]


async def test_anular_inexistente(cliente, admin):
    assert (await cliente.post(f"{RUTA}/99/anulacion", headers=admin, json={"motivo": "Prueba"})).status_code == 404


async def test_totales_del_turno_excluyen_anuladas(cliente, admin, cajero, queso):
    await cliente.post(RUTA, headers=cajero, json=venta("tt-1", [(queso["id"], 1)]))
    await cliente.post(RUTA, headers=cajero, json=venta("tt-2", [(queso["id"], 1)], medio="QR", recibido=None,
                                                          referencia_pago="QR-1", pago_verificado=True))
    anulada = (await cliente.post(RUTA, headers=cajero, json=venta("tt-3", [(queso["id"], 2)]))).json()
    await cliente.post(f"{RUTA}/{anulada['id']}/anulacion", headers=admin, json={"motivo": "Devolución"})

    totales = (await cliente.get(f"{RUTA}/turnos/1/totales", headers=cajero)).json()
    assert Decimal(totales["por_medio_pago"]["EFECTIVO"]) == Decimal("6.70")
    assert Decimal(totales["por_medio_pago"]["QR"]) == Decimal("6.70")
    assert Decimal(totales["total"]) == Decimal("13.40")
    assert totales["ventas_confirmadas"] == 2
    assert totales["ventas_anuladas"] == 1 and Decimal(totales["total_anulado"]) == Decimal("13.40")
    assert len((await cliente.get(f"{RUTA}?estado=ANULADA", headers=cajero)).json()) == 1
    assert len((await cliente.get(f"{RUTA}?id_turno=2", headers=cajero)).json()) == 0
    assert len((await cliente.get(f"{RUTA}?desde=2020-01-01&hasta=2099-01-01", headers=cajero)).json()) == 3


async def test_ticket(cliente, admin, cajero, queso):
    creada = (await cliente.post(RUTA, headers=cajero, json=venta("tk-1", [(queso["id"], 2)]))).json()
    ticket = await cliente.get(f"{RUTA}/{creada['id']}/ticket", headers=cajero)
    assert ticket.headers["content-type"].startswith("text/plain")
    texto = ticket.text
    assert "Queso" in texto and "13.40" in texto and "6.60" in texto
    assert (await cliente.get(f"{RUTA}/{creada['id']}", headers=cajero)).json()["id_origen"] == "tk-1"
    assert (await cliente.get(f"{RUTA}/99", headers=cajero)).status_code == 404


# --- Caso común de aceptación (página 11) ------------------------------------------------------

async def test_caso_comun_tres_unidades_de_diez_dolares(cliente, admin, cajero, motor):
    producto = await crear_producto(cliente, admin, "A10", "10.00")
    poner_stock(motor, producto["id"], 10)
    datos = venta("caja01-aceptacion", [(producto["id"], 3)], recibido="40.00")
    primera = (await cliente.post(RUTA, headers=cajero, json=datos)).json()
    assert Decimal(primera["total"]) == Decimal("30.00") and Decimal(primera["vuelto"]) == Decimal("10.00")
    assert (await cliente.post(RUTA, headers=cajero, json=datos)).status_code == 200
    assert stock(motor, producto["id"]) == 7
    totales = (await cliente.get(f"{RUTA}/turnos/1/totales", headers=cajero)).json()
    assert Decimal(totales["por_medio_pago"]["EFECTIVO"]) == Decimal("30.00")
    resumen = (await cliente.get("/api/caja/turnos/1", headers=cajero)).json()
    assert Decimal(resumen["efectivo_esperado"]) == Decimal("80.00")  # $50 iniciales + $30


async def test_integracion_inventario_venta_y_anulacion(
    cliente, admin, cajero, motor
):
    producto = await crear_producto(cliente, admin, "L-FEFO", "6.70", "15", "Lácteo")
    for codigo, cantidad, dias in (("PRONTO", "10", 5), ("TARDE", "20", 30)):
        alta = await cliente.post(
            "/api/inventario/ajustes",
            headers=admin,
            json={
                "id_producto": producto["id"],
                "tipo": "ENTRADA",
                "cantidad": cantidad,
                "motivo": "Recepción de prueba",
                "codigo_lote": codigo,
                "fecha_caducidad": str(HOY_ECUADOR + timedelta(days=dias)),
            },
        )
        assert alta.status_code == 201, alta.text

    creada = await cliente.post(
        RUTA,
        headers=cajero,
        json=venta("flujo-inventario-venta", [(producto["id"], 12)], recibido="100"),
    )
    assert creada.status_code == 201, creada.text
    id_venta = creada.json()["id"]
    lotes = (
        await cliente.get(
            "/api/inventario/lotes",
            headers=admin,
            params={"id_producto": producto["id"], "solo_disponibles": False},
        )
    ).json()
    por_codigo = {lote["codigo_lote"]: lote for lote in lotes}
    assert stock(motor, producto["id"]) == 18
    assert Decimal(por_codigo["PRONTO"]["cantidad_inicial"]) == 10
    assert Decimal(por_codigo["PRONTO"]["cantidad_disponible"]) == 0
    assert Decimal(por_codigo["TARDE"]["cantidad_inicial"]) == 20
    assert Decimal(por_codigo["TARDE"]["cantidad_disponible"]) == 18

    anulada = await cliente.post(
        f"{RUTA}/{id_venta}/anulacion",
        headers=admin,
        json={"motivo": "Prueba de reintegro"},
    )
    assert anulada.status_code == 200, anulada.text
    lotes = (
        await cliente.get(
            "/api/inventario/lotes",
            headers=admin,
            params={"id_producto": producto["id"], "solo_disponibles": False},
        )
    ).json()
    por_codigo = {lote["codigo_lote"]: lote for lote in lotes}
    assert stock(motor, producto["id"]) == 30
    assert Decimal(por_codigo["PRONTO"]["cantidad_inicial"]) == 10
    assert Decimal(por_codigo["PRONTO"]["cantidad_disponible"]) == 10
    assert por_codigo["PRONTO"]["fecha_caducidad"] == str(
        HOY_ECUADOR + timedelta(days=5)
    )
    assert Decimal(por_codigo["TARDE"]["cantidad_inicial"]) == 20
    assert Decimal(por_codigo["TARDE"]["cantidad_disponible"]) == 20
    assert por_codigo["TARDE"]["fecha_caducidad"] == str(
        HOY_ECUADOR + timedelta(days=30)
    )

    kardex = (
        await cliente.get(
            "/api/inventario/kardex",
            headers=admin,
            params={"id_producto": producto["id"]},
        )
    ).json()
    salida = next(m for m in kardex if m["tipo"] == "SALIDA")
    reintegro = next(m for m in kardex if m["tipo"] == "REINTEGRO")
    assert salida["referencia"] == reintegro["referencia"] == f"VENTA-{id_venta}"
    assert Decimal(salida["cantidad"]) == -12
    assert Decimal(reintegro["cantidad"]) == 12


# --- Revisión del PR: DA-01 y RF-VEN-12/13 -----------------------------------------------------

@pytest.mark.parametrize("cambio", [
    {"monto_recibido": "25.00"},
    {"id_turno": 2},
    {"solicita_factura": True, "cliente_factura": {
        "identificacion": "1710034065", "razon_social": "Ana", "correo": "ana@example.org"}},
])
async def test_reenvio_con_otro_contenido_es_conflicto(cliente, cajero, motor, queso, cambio):
    datos = venta("dup-1", [(queso["id"], 2)])
    assert (await cliente.post(RUTA, headers=cajero, json=datos)).status_code == 201
    respuesta = await cliente.post(RUTA, headers=cajero, json={**datos, **cambio})
    assert respuesta.status_code == 409
    assert "otro contenido" in respuesta.json()["detail"]
    assert stock(motor, queso["id"]) == 8
    assert len((await cliente.get(RUTA, headers=cajero)).json()) == 1


async def test_reenvio_con_otra_referencia_o_cliente_es_conflicto(comprador, cliente, cajero, queso, monkeypatch):
    monkeypatch.setattr(venta_integraciones, "registrar_fiado", lambda *args: None)
    qr = venta("dup-2", [(queso["id"], 1)], medio="QR", recibido=None, referencia_pago="QR-1",
               pago_verificado=True)
    await cliente.post(RUTA, headers=cajero, json=qr)
    assert (await cliente.post(RUTA, headers=cajero, json={**qr, "referencia_pago": "QR-2"})).status_code == 409
    fiado = venta("dup-3", [(queso["id"], 1)], medio="FIADO", recibido=None, id_cliente=1)
    await cliente.post(RUTA, headers=cajero, json=fiado)
    assert (await cliente.post(RUTA, headers=cajero, json={**fiado, "id_cliente": 2})).status_code == 409
    assert (await cliente.post(RUTA, headers=cajero, json=fiado)).status_code == 200


async def test_anular_venta_en_efectivo_devuelve_el_dinero_en_caja(cliente, admin, cajero, queso, turno):
    creada = (await cliente.post(RUTA, headers=cajero, json=venta("ac-1", [(queso["id"], 2)]))).json()
    url_turno = f"/api/caja/turnos/{turno['id']}"
    assert Decimal((await cliente.get(url_turno, headers=cajero)).json()["efectivo_esperado"]) == Decimal("63.40")

    await cliente.post(f"{RUTA}/{creada['id']}/anulacion", headers=admin, json={"motivo": "Devolución"})
    resumen = (await cliente.get(url_turno, headers=cajero)).json()
    assert Decimal(resumen["egresos"]) == Decimal("13.40")
    assert Decimal(resumen["efectivo_esperado"]) == Decimal("50.00")
    cierre = await cliente.post(f"{url_turno}/cierre", headers=cajero,
                                json={"efectivo_contado": "50.00", "transferencias_verificadas": "0.00"})
    assert Decimal(cierre.json()["diferencia"]) == 0  # el arqueo cuadra sin observación


async def test_anular_qr_no_mueve_efectivo(cliente, admin, cajero, queso, turno):
    qr = venta("ac-2", [(queso["id"], 1)], medio="QR", recibido=None, referencia_pago="QR-9",
               pago_verificado=True)
    creada = (await cliente.post(RUTA, headers=cajero, json=qr)).json()
    await cliente.post(f"{RUTA}/{creada['id']}/anulacion", headers=admin, json={"motivo": "Devolución"})
    resumen = (await cliente.get(f"/api/caja/turnos/{turno['id']}", headers=cajero)).json()
    assert Decimal(resumen["egresos"]) == 0 and Decimal(resumen["efectivo_esperado"]) == Decimal("50.00")


async def test_anular_con_turno_cerrado_no_altera_el_arqueo(cliente, admin, cajero, motor, queso, turno):
    creada = (await cliente.post(RUTA, headers=cajero, json=venta("ac-3", [(queso["id"], 2)]))).json()
    url_turno = f"/api/caja/turnos/{turno['id']}"
    await cliente.post(f"{url_turno}/cierre", headers=cajero,
                       json={"efectivo_contado": "63.40", "transferencias_verificadas": "0.00"})
    anulada = await cliente.post(f"{RUTA}/{creada['id']}/anulacion", headers=admin, json={"motivo": "Devolución"})
    assert anulada.status_code == 200 and stock(motor, queso["id"]) == 10
    resumen = (await cliente.get(url_turno, headers=admin)).json()
    assert Decimal(resumen["egresos"]) == 0 and Decimal(resumen["diferencia"]) == 0
    registro = (await cliente.get("/api/bitacora?entidad=venta", headers=admin)).json()[0]
    assert '"egreso_en_caja": false' in registro["detalle_nuevo"]


# --- Revisión del PR: DA-02, orden único de bloqueos -------------------------------------------

async def test_registrar_y_anular_bloquean_turno_antes_que_productos(cliente, admin, cajero, queso,
                                                                     monkeypatch):
    """Si una operación tomara los productos antes que el turno, podría interbloquearse con otra
    que los tome al revés (40P01 en PostgreSQL). Ver el orden documentado en venta_service."""
    orden: list[str] = []
    for nombre, recurso in (("validar_turno", "turno"), ("revertir_cobro_caja", "turno"),
                            ("bloquear_productos", "productos")):
        original = getattr(venta_integraciones, nombre)

        def espia(*args, _original=original, _recurso=recurso):
            orden.append(_recurso)
            return _original(*args)

        monkeypatch.setattr(venta_integraciones, nombre, espia)

    creada = (await cliente.post(RUTA, headers=cajero, json=venta("lk-1", [(queso["id"], 1)]))).json()
    assert orden == ["turno", "productos"]
    orden.clear()
    await cliente.post(f"{RUTA}/{creada['id']}/anulacion", headers=admin, json={"motivo": "Devolución"})
    assert orden == ["turno", "productos"]
