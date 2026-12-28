from decimal import Decimal

import pytest

from app.services import venta_integraciones
from app.services.errores import Conflicto
from tests.apoyo_ventas import RUTA, crear_producto, poner_stock, stock, venta
from tests.conftest import CONTRASENA, autorizacion, crear_usuario, iniciar_sesion

pytestmark = pytest.mark.anyio


# --- Ficha 01: importes, vuelto e idempotencia ---------------------------------------------


async def test_cobro_en_efectivo_y_vuelto(cliente, cajero, motor, queso):
    respuesta = await cliente.post(
        RUTA, headers=cajero, json=venta("caja01-0007", [(queso["id"], 2)])
    )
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
    respuesta = await cliente.post(
        RUTA, headers=cajero, json=venta("c-1", [(queso["id"], 1), (queso["id"], 1)])
    )
    assert len(respuesta.json()["detalles"]) == 1
    assert Decimal(respuesta.json()["total"]) == Decimal("13.40")
    assert stock(motor, queso["id"]) == 8


async def test_efectivo_insuficiente(cliente, cajero, motor, queso):
    respuesta = await cliente.post(
        RUTA, headers=cajero, json=venta("c-2", [(queso["id"], 2)], recibido="10.00")
    )
    assert respuesta.status_code == 422
    assert "no cubre" in respuesta.json()["detail"]
    assert stock(motor, queso["id"]) == 10


async def test_efectivo_sin_monto_recibido(cliente, cajero, queso):
    respuesta = await cliente.post(
        RUTA, headers=cajero, json=venta("c-3", [(queso["id"], 1)], recibido=None)
    )
    assert respuesta.status_code == 422
    assert "monto_recibido" in respuesta.json()["detail"]


async def test_bodeguero_y_anonimo_no_venden(cliente, admin, queso):
    bodeguero = await crear_usuario(cliente, admin, "BODEGUERO", "1700000003")
    assert (
        await cliente.post(RUTA, headers=bodeguero, json=venta("c-4", [(queso["id"], 1)]))
    ).status_code == 403
    assert (await cliente.post(RUTA, json=venta("c-4", [(queso["id"], 1)]))).status_code == 401


# --- Stock y productos ----------------------------------------------------------------------


async def test_stock_insuficiente_no_deja_cambios(cliente, admin, cajero, motor, queso):
    pan = await crear_producto(cliente, admin, "P10", "0.15")
    poner_stock(motor, pan["id"], 3)
    respuesta = await cliente.post(
        RUTA,
        headers=cajero,
        json=venta("c-5", [(pan["id"], 2), (queso["id"], 11)], recibido="100.00"),
    )
    assert respuesta.status_code == 409
    assert "Queso: stock insuficiente" in respuesta.json()["detail"]
    assert stock(motor, pan["id"]) == 3 and stock(motor, queso["id"]) == 10
    assert (await cliente.get(RUTA, headers=cajero)).json() == []


async def test_producto_inexistente_o_desactivado(cliente, admin, cajero, queso):
    assert (
        await cliente.post(RUTA, headers=cajero, json=venta("c-6", [(99, 1)]))
    ).status_code == 404
    await cliente.patch(f"/api/productos/{queso['id']}/desactivar", headers=admin)
    respuesta = await cliente.post(RUTA, headers=cajero, json=venta("c-7", [(queso["id"], 1)]))
    assert respuesta.status_code == 422


@pytest.mark.parametrize(
    "detalles", [[], [{"id_producto": 1, "cantidad": 0}], [{"id_producto": 1, "cantidad": -1}]]
)
async def test_carrito_invalido(cliente, cajero, queso, detalles):
    datos = {
        "id_origen": "c-8",
        "id_turno": 1,
        "medio_pago": "EFECTIVO",
        "monto_recibido": "5",
        "detalles": detalles,
    }
    assert (await cliente.post(RUTA, headers=cajero, json=datos)).status_code == 422


# --- Ficha 02: medios de pago ----------------------------------------------------------------


async def test_transferencia_y_qr_requieren_verificacion(cliente, cajero, queso):
    sin_verificar = venta(
        "t-1", [(queso["id"], 1)], medio="TRANSFERENCIA", recibido=None, referencia_pago="BP-123"
    )
    assert (await cliente.post(RUTA, headers=cajero, json=sin_verificar)).status_code == 422
    sin_referencia = venta(
        "t-1", [(queso["id"], 1)], medio="QR", recibido=None, pago_verificado=True
    )
    assert (await cliente.post(RUTA, headers=cajero, json=sin_referencia)).status_code == 422


@pytest.mark.parametrize("medio", ["TRANSFERENCIA", "QR"])
async def test_transferencia_o_qr_verificado(cliente, cajero, medio, queso):
    datos = venta(
        "t-2",
        [(queso["id"], 1)],
        medio=medio,
        recibido=None,
        referencia_pago="REF-9",
        pago_verificado=True,
    )
    cuerpo = (await cliente.post(RUTA, headers=cajero, json=datos)).json()
    assert cuerpo["medio_pago"] == medio
    assert Decimal(cuerpo["monto_recibido"]) == Decimal("6.70") and Decimal(cuerpo["vuelto"]) == 0


async def test_fiado_requiere_cliente(cliente, cajero, queso):
    datos = venta("f-1", [(queso["id"], 1)], medio="FIADO", recibido=None)
    assert (await cliente.post(RUTA, headers=cajero, json=datos)).status_code == 422


async def test_fiado_sin_credito_no_cambia_venta_ni_stock_ni_deuda(
    comprador, cliente, cajero, motor, queso, monkeypatch
):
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
    monkeypatch.setattr(
        venta_integraciones,
        "registrar_fiado",
        lambda sesion, id_cliente, id_venta, monto, usuario: deudas.append((id_cliente, monto)),
    )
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
    await cliente.post(
        RUTA,
        headers=cajero,
        json=venta(
            "cj-2",
            [(queso["id"], 1)],
            medio="TRANSFERENCIA",
            recibido=None,
            referencia_pago="BP-1",
            pago_verificado=True,
        ),
    )
    await cliente.post(RUTA, headers=cajero, json=venta("cj-1", [(queso["id"], 2)]))  # reenvío
    resumen = (await cliente.get(f"/api/caja/turnos/{turno['id']}", headers=cajero)).json()
    assert Decimal(resumen["ventas_efectivo"]) == Decimal("13.40")  # el vuelto no entra en caja
    assert Decimal(resumen["ventas_transferencia"]) == Decimal("6.70")  # no suma efectivo
    assert Decimal(resumen["efectivo_esperado"]) == Decimal("63.40")


async def test_turno_cerrado_no_admite_ventas(cliente, cajero, motor, queso, turno):
    cierre = await cliente.post(
        f"/api/caja/turnos/{turno['id']}/cierre",
        headers=cajero,
        json={"efectivo_contado": "50.00", "transferencias_verificadas": "0.00"},
    )
    assert cierre.status_code == 200, cierre.text
    respuesta = await cliente.post(RUTA, headers=cajero, json=venta("cj-3", [(queso["id"], 1)]))
    assert respuesta.status_code == 409
    assert stock(motor, queso["id"]) == 10


async def test_turno_de_otro_cajero_o_inexistente(cliente, admin, motor, queso):
    await cliente.post(
        "/api/usuarios",
        headers=admin,
        json={
            "nombre_completo": "Otro Cajero",
            "cedula": "1700000004",
            "correo": "otro@example.org",
            "contrasena": CONTRASENA,
            "rol": "CAJERO",
        },
    )
    otro = autorizacion((await iniciar_sesion(cliente, "otro@example.org")).json()["access_token"])
    assert (
        await cliente.post(RUTA, headers=otro, json=venta("cj-4", [(queso["id"], 1)]))
    ).status_code == 403
    datos = {**venta("cj-5", [(queso["id"], 1)]), "id_turno": 99}
    assert (await cliente.post(RUTA, headers=otro, json=datos)).status_code == 404
    assert stock(motor, queso["id"]) == 10
