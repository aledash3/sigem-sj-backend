from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.caja import MovimientoCaja
from app.models.cliente import AplicacionAbono, Fiado
from app.models.venta import ahora_ecuador
from tests.apoyo_ventas import RUTA, abrir_turno, crear_producto, poner_stock, stock, venta

pytestmark = pytest.mark.anyio
BASE = "/api/clientes"
FICHA = BASE + "/1"


async def test_registro_busqueda_y_permisos(cliente, comprador, cajero, bodeguero):
    datos = {k: v for k, v in comprador.items() if k not in ("id", "limite")}
    assert (await cliente.post(BASE, headers=cajero, json=datos)).status_code == 409
    for numero in ("012345678", "123456789012", "abcdef1234", "1712345678", "1710034065000"):
        assert (
            await cliente.post(BASE, headers=cajero, json={**datos, "identificacion": numero})
        ).status_code == 422
    assert (
        await cliente.post(BASE, headers=cajero, json={**datos, "identificacion": "1710034065001"})
    ).status_code == 201
    assert len((await cliente.get(BASE + "?q=ana", headers=cajero)).json()) == 2
    busqueda = await cliente.get(BASE, params={"q": "  Ana  "}, headers=cajero)
    assert busqueda.status_code == 200
    assert len(busqueda.json()) == 2
    assert (await cliente.get(FICHA, headers=bodeguero)).status_code == 403
    assert (
        await cliente.put(FICHA + "/limite", headers=cajero, json={"limite": 50})
    ).status_code == 403
    assert (
        await cliente.get(FICHA + "/compras?desde=2026-02-01&hasta=2026-01-01", headers=cajero)
    ).status_code == 422


@pytest.fixture
async def tienda(cliente, admin, cajero, comprador, motor):
    await abrir_turno(cliente, cajero)
    producto = await crear_producto(cliente, admin, "CAFE", "5.00", nombre="Café")
    poner_stock(motor, producto["id"], 50)
    respuesta = await cliente.put(FICHA + "/limite", headers=admin, json={"limite": 50})
    assert respuesta.status_code == 200, respuesta.text
    return producto["id"]


async def fiar(cliente, cajero, producto, origen, cantidad, estado=201):
    datos = venta(origen, [(producto, cantidad)], medio="FIADO", recibido=None, id_cliente=1)
    r = await cliente.post(RUTA, headers=cajero, json=datos)
    assert r.status_code == estado, r.text
    return r.json()


async def test_aceptacion_credito_fifo_y_caja(cliente, cajero, admin, motor, tienda):
    await fiar(cliente, cajero, tienda, "cli-01", 7)
    await fiar(cliente, cajero, tienda, "cli-02", 4, 409)
    assert stock(motor, tienda) == 43
    await fiar(cliente, cajero, tienda, "cli-03", 2)
    abonos = FICHA + "/abonos"
    for turno, monto, codigo in [(1, 46, 409), (99, 10, 404), (1, 0, 422)]:
        assert (
            await cliente.post(abonos, headers=cajero, json={"id_turno": turno, "monto": monto})
        ).status_code == codigo
    r = await cliente.post(abonos, headers=cajero, json={"id_turno": 1, "monto": 20})
    assert r.status_code == 201, r.text
    assert Decimal(r.json()["saldo"]) == 25
    assert [Decimal(m["pendiente"]) for m in r.json()["movimientos"] if m["tipo"] == "FIADO"] == [
        15,
        10,
    ]
    assert (
        await cliente.post(
            RUTA + "/1/anulacion", headers=admin, json={"motivo": "Error de registro"}
        )
    ).status_code == 409
    r = await cliente.post(abonos, headers=cajero, json={"id_turno": 1, "monto": 20})
    assert Decimal(r.json()["saldo"]) == 5
    with Session(motor) as s:
        assert list(
            s.scalars(select(MovimientoCaja.monto).where(MovimientoCaja.tipo == "ABONO"))
        ) == [20, 20]
        assert list(
            s.scalars(
                select(AplicacionAbono.monto).order_by(
                    AplicacionAbono.id_abono, AplicacionAbono.id_venta
                )
            )
        ) == [20, 15, 5]


async def test_mora_anulacion_y_preferencias(cliente, cajero, admin, motor, tienda):
    await fiar(cliente, cajero, tienda, "cli-mora", 1)
    with Session(motor) as s:
        s.get(Fiado, 1).fecha = ahora_ecuador() - timedelta(days=35)
        s.commit()
    assert (await cliente.get(FICHA, headers=cajero)).json()["en_mora"]
    assert (
        await cliente.post(
            RUTA + "/1/anulacion", headers=admin, json={"motivo": "Error de registro"}
        )
    ).status_code == 200
    for i in range(8):
        datos = venta(f"cli-ef-{i}", [(tienda, 1)], id_cliente=1)
        r = await cliente.post(RUTA, headers=cajero, json=datos)
        assert r.status_code == 201, r.text
        if i == 6:
            assert not (await cliente.get(FICHA, headers=cajero)).json()["frecuente"]
    ficha = (await cliente.get(FICHA, headers=cajero)).json()
    assert not ficha["en_mora"] and Decimal(ficha["saldo"]) == 0
    assert ficha["frecuente"] and ficha["medio_habitual"] == "EFECTIVO"
    assert ficha["productos_preferidos"] == ["Café"]
    hoy = ahora_ecuador().date()
    assert (
        len((await cliente.get(f"{FICHA}/compras?desde={hoy}&hasta={hoy}", headers=cajero)).json())
        == 8
    )
    assert (
        await cliente.get(f"{FICHA}/compras?hasta={hoy - timedelta(days=1)}", headers=cajero)
    ).json() == []


@pytest.mark.parametrize(("longitud", "estado"), [(120, 201), (121, 422)])
async def test_limite_correo_facturacion(cliente, cajero, longitud, estado):
    dominio = "@" + "a" * 50 + ".example.org"
    correo = "b" * (longitud - len(dominio)) + dominio
    datos = {
        "identificacion": "1710034065",
        "nombre_completo": "Ana Paz",
        "telefono": "0991112222",
        "correo": correo,
    }
    respuesta = await cliente.post(BASE, headers=cajero, json=datos)
    assert respuesta.status_code == estado, respuesta.text
    if estado == 201:
        assert respuesta.json()["correo"] == correo
    else:
        assert "correo" in respuesta.json()["detail"]


@pytest.mark.parametrize("cerrar_antes", [False, True])
async def test_anular_fiado_conserva_movimiento_y_arqueo(
    cliente, admin, cajero, tienda, motor, cerrar_antes
):
    creada = await fiar(cliente, cajero, tienda, "anular-35", 7)
    turno = "/api/caja/turnos/1"
    arqueo = {"efectivo_contado": "50.00", "transferencias_verificadas": "0.00"}
    inicial = (await cliente.get(turno, headers=cajero)).json()
    assert Decimal(inicial["ventas_fiado"]) == 35
    if cerrar_antes:
        cierre = await cliente.post(f"{turno}/cierre", headers=cajero, json=arqueo)
        assert cierre.is_success, cierre.text

    respuesta = await cliente.post(
        f"{RUTA}/{creada['id']}/anulacion", headers=admin, json={"motivo": "Venta duplicada"}
    )
    assert respuesta.status_code == 200, respuesta.text
    ventas = (await cliente.get(f"{RUTA}/turnos/1/totales", headers=cajero)).json()
    caja = (await cliente.get(turno, headers=cajero)).json()
    assert Decimal(ventas["por_medio_pago"]["FIADO"]) == 0
    assert Decimal((await cliente.get(FICHA, headers=cajero)).json()["saldo"]) == 0
    assert Decimal(caja["efectivo_esperado"]) == 50
    assert Decimal(caja["egresos"]) == 0
    if cerrar_antes:
        assert caja == cierre.json()
    else:
        assert Decimal(caja["ventas_fiado"]) == 0
        cierre = await cliente.post(f"{turno}/cierre", headers=cajero, json=arqueo)
        assert cierre.is_success, cierre.text
        assert Decimal(cierre.json()["ventas_fiado"]) == 0

    with Session(motor) as sesion:
        movimiento = sesion.scalars(select(MovimientoCaja)).one()
        assert movimiento.id_origen == str(creada["id"])
        assert movimiento.tipo == "VENTA" and movimiento.medio_pago == "FIADO"
        assert movimiento.monto == 35
