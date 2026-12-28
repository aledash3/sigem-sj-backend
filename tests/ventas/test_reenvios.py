from decimal import Decimal

import pytest

from app.services import venta_integraciones
from tests.apoyo_ventas import RUTA, stock, venta

pytestmark = pytest.mark.anyio


# --- Revisión del PR: DA-01 y RF-VEN-12/13 -----------------------------------------------------


@pytest.mark.parametrize(
    "cambio",
    [
        {"monto_recibido": "25.00"},
        {"id_turno": 2},
        {
            "solicita_factura": True,
            "cliente_factura": {
                "identificacion": "1710034065",
                "razon_social": "Ana",
                "correo": "ana@example.org",
            },
        },
    ],
)
async def test_reenvio_con_otro_contenido_es_conflicto(cliente, cajero, motor, queso, cambio):
    datos = venta("dup-1", [(queso["id"], 2)])
    assert (await cliente.post(RUTA, headers=cajero, json=datos)).status_code == 201
    respuesta = await cliente.post(RUTA, headers=cajero, json={**datos, **cambio})
    assert respuesta.status_code == 409
    assert "otro contenido" in respuesta.json()["detail"]
    assert stock(motor, queso["id"]) == 8
    assert len((await cliente.get(RUTA, headers=cajero)).json()) == 1


async def test_reenvio_con_otra_referencia_o_cliente_es_conflicto(
    comprador, cliente, cajero, queso, monkeypatch
):
    monkeypatch.setattr(venta_integraciones, "registrar_fiado", lambda *args: None)
    qr = venta(
        "dup-2",
        [(queso["id"], 1)],
        medio="QR",
        recibido=None,
        referencia_pago="QR-1",
        pago_verificado=True,
    )
    await cliente.post(RUTA, headers=cajero, json=qr)
    assert (
        await cliente.post(RUTA, headers=cajero, json={**qr, "referencia_pago": "QR-2"})
    ).status_code == 409
    fiado = venta("dup-3", [(queso["id"], 1)], medio="FIADO", recibido=None, id_cliente=1)
    await cliente.post(RUTA, headers=cajero, json=fiado)
    assert (
        await cliente.post(RUTA, headers=cajero, json={**fiado, "id_cliente": 2})
    ).status_code == 409
    assert (await cliente.post(RUTA, headers=cajero, json=fiado)).status_code == 200


async def test_anular_venta_en_efectivo_devuelve_el_dinero_en_caja(
    cliente, admin, cajero, queso, turno
):
    creada = (
        await cliente.post(RUTA, headers=cajero, json=venta("ac-1", [(queso["id"], 2)]))
    ).json()
    url_turno = f"/api/caja/turnos/{turno['id']}"
    assert Decimal(
        (await cliente.get(url_turno, headers=cajero)).json()["efectivo_esperado"]
    ) == Decimal("63.40")

    await cliente.post(
        f"{RUTA}/{creada['id']}/anulacion", headers=admin, json={"motivo": "Devolución"}
    )
    resumen = (await cliente.get(url_turno, headers=cajero)).json()
    assert Decimal(resumen["egresos"]) == Decimal("13.40")
    assert Decimal(resumen["efectivo_esperado"]) == Decimal("50.00")
    cierre = await cliente.post(
        f"{url_turno}/cierre",
        headers=cajero,
        json={"efectivo_contado": "50.00", "transferencias_verificadas": "0.00"},
    )
    assert Decimal(cierre.json()["diferencia"]) == 0  # el arqueo cuadra sin observación


async def test_anular_qr_no_mueve_efectivo(cliente, admin, cajero, queso, turno):
    qr = venta(
        "ac-2",
        [(queso["id"], 1)],
        medio="QR",
        recibido=None,
        referencia_pago="QR-9",
        pago_verificado=True,
    )
    creada = (await cliente.post(RUTA, headers=cajero, json=qr)).json()
    await cliente.post(
        f"{RUTA}/{creada['id']}/anulacion", headers=admin, json={"motivo": "Devolución"}
    )
    resumen = (await cliente.get(f"/api/caja/turnos/{turno['id']}", headers=cajero)).json()
    assert Decimal(resumen["egresos"]) == 0 and Decimal(resumen["efectivo_esperado"]) == Decimal(
        "50.00"
    )


async def test_anular_con_turno_cerrado_no_altera_el_arqueo(
    cliente, admin, cajero, motor, queso, turno
):
    creada = (
        await cliente.post(RUTA, headers=cajero, json=venta("ac-3", [(queso["id"], 2)]))
    ).json()
    url_turno = f"/api/caja/turnos/{turno['id']}"
    await cliente.post(
        f"{url_turno}/cierre",
        headers=cajero,
        json={"efectivo_contado": "63.40", "transferencias_verificadas": "0.00"},
    )
    anulada = await cliente.post(
        f"{RUTA}/{creada['id']}/anulacion", headers=admin, json={"motivo": "Devolución"}
    )
    assert anulada.status_code == 200 and stock(motor, queso["id"]) == 10
    resumen = (await cliente.get(url_turno, headers=admin)).json()
    assert Decimal(resumen["egresos"]) == 0 and Decimal(resumen["diferencia"]) == 0
    registro = (await cliente.get("/api/bitacora?entidad=venta", headers=admin)).json()[0]
    assert '"egreso_en_caja": false' in registro["detalle_nuevo"]


# --- Revisión del PR: DA-02, orden único de bloqueos -------------------------------------------


async def test_registrar_y_anular_bloquean_turno_antes_que_productos(
    cliente, admin, cajero, queso, monkeypatch
):
    """Si una operación tomara los productos antes que el turno, podría interbloquearse con otra
    que los tome al revés (40P01 en PostgreSQL). Ver el orden documentado en venta_service."""
    orden: list[str] = []
    for nombre, recurso in (
        ("validar_turno", "turno"),
        ("revertir_cobro_caja", "turno"),
        ("bloquear_productos", "productos"),
    ):
        original = getattr(venta_integraciones, nombre)

        def espia(*args, _original=original, _recurso=recurso):
            orden.append(_recurso)
            return _original(*args)

        monkeypatch.setattr(venta_integraciones, nombre, espia)

    creada = (
        await cliente.post(RUTA, headers=cajero, json=venta("lk-1", [(queso["id"], 1)]))
    ).json()
    assert orden == ["turno", "productos"]
    orden.clear()
    await cliente.post(
        f"{RUTA}/{creada['id']}/anulacion", headers=admin, json={"motivo": "Devolución"}
    )
    assert orden == ["turno", "productos"]
