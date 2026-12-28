from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.inventario import MovimientoInventario
from app.models.usuario import Usuario
from app.services import inventario_service
from app.services.errores import Conflicto, ErrorNegocio, NoEncontrado

from .apoyo import HOY, RUTA, caducidad, crear_compra, crear_proveedor, stock

pytestmark = pytest.mark.anyio


async def test_aceptacion_fefo_sin_stock_negativo_y_reintegro(cliente, admin, motor, producto):
    proveedor = await crear_proveedor(cliente, admin)
    primera = await crear_compra(cliente, admin, proveedor["id"], producto, "10", "F-010")
    segunda = await crear_compra(cliente, admin, proveedor["id"], producto, "20", "F-020")
    for compra, dias, codigo in ((primera, 5, "PRONTO"), (segunda, 30, "TARDE")):
        respuesta = await cliente.post(
            f"{RUTA}/recepciones",
            headers=admin,
            json={
                "id_compra": compra["id"],
                "caducidades": [caducidad(producto, dias, codigo)],
            },
        )
        assert respuesta.status_code == 201, respuesta.text
    assert await stock(cliente, admin, producto["id"]) == 30

    with Session(motor) as sesion, sesion.begin():
        usuario = sesion.scalar(select(Usuario).where(Usuario.correo == "admin@example.org"))
        with pytest.raises(Conflicto):
            inventario_service.consumir(sesion, producto["id"], Decimal(31), usuario, "VENTA-1")
    assert await stock(cliente, admin, producto["id"]) == 30
    kardex = (await cliente.get(f"{RUTA}/kardex", headers=admin)).json()
    assert [movimiento["tipo"] for movimiento in kardex] == ["ENTRADA", "ENTRADA"]

    with Session(motor) as sesion, sesion.begin():
        usuario = sesion.scalar(select(Usuario).where(Usuario.correo == "admin@example.org"))
        inventario_service.consumir(sesion, producto["id"], Decimal(12), usuario, "VENTA-1")

    assert await stock(cliente, admin, producto["id"]) == 18
    lotes = (
        await cliente.get(
            f"{RUTA}/lotes",
            headers=admin,
            params={"id_producto": producto["id"], "solo_disponibles": False},
        )
    ).json()
    assert [Decimal(lote["cantidad_disponible"]) for lote in lotes] == [0, 18]
    kardex = (await cliente.get(f"{RUTA}/kardex", headers=admin)).json()
    salida = kardex[0]
    assert salida["tipo"] == "SALIDA"
    assert Decimal(salida["cantidad"]) == -12
    assert Decimal(salida["saldo"]) == 18
    assert salida["referencia"] == "VENTA-1"

    with Session(motor) as sesion, sesion.begin():
        usuario = sesion.scalar(select(Usuario).where(Usuario.correo == "admin@example.org"))
        with pytest.raises(ErrorNegocio):
            inventario_service.reintegrar(sesion, producto["id"], Decimal(13), usuario, "VENTA-1")

    lotes_por_codigo = {lote["codigo_lote"]: lote for lote in lotes}
    with Session(motor) as sesion, sesion.begin():
        usuario = sesion.scalar(select(Usuario).where(Usuario.correo == "admin@example.org"))
        movimiento = inventario_service.reintegrar(
            sesion, producto["id"], Decimal(12), usuario, "VENTA-1"
        )
        assert movimiento.tipo == "REINTEGRO"
        assert [
            (item["id_lote"], Decimal(item["cantidad"])) for item in movimiento.detalle_lotes
        ] == [
            (lotes_por_codigo["PRONTO"]["id"], Decimal(10)),
            (lotes_por_codigo["TARDE"]["id"], Decimal(2)),
        ]

    assert await stock(cliente, admin, producto["id"]) == 30
    lotes = (
        await cliente.get(
            f"{RUTA}/lotes",
            headers=admin,
            params={"id_producto": producto["id"], "solo_disponibles": True},
        )
    ).json()
    disponibles = {lote["codigo_lote"]: lote for lote in lotes}
    assert Decimal(disponibles["PRONTO"]["cantidad_inicial"]) == 10
    assert Decimal(disponibles["TARDE"]["cantidad_inicial"]) == 20
    assert Decimal(disponibles["PRONTO"]["cantidad_disponible"]) == 10
    assert Decimal(disponibles["TARDE"]["cantidad_disponible"]) == 20
    assert disponibles["PRONTO"]["fecha_caducidad"] == str(HOY + timedelta(days=5))
    assert disponibles["TARDE"]["fecha_caducidad"] == str(HOY + timedelta(days=30))
    assert f"REINTEGRO-{producto['id']}" not in disponibles

    with Session(motor) as sesion, sesion.begin():
        usuario = sesion.scalar(select(Usuario).where(Usuario.correo == "admin@example.org"))
        with pytest.raises(ErrorNegocio):
            inventario_service.reintegrar(sesion, producto["id"], Decimal(1), usuario, "VENTA-1")
    assert await stock(cliente, admin, producto["id"]) == 30

    kardex = (await cliente.get(f"{RUTA}/kardex", headers=admin)).json()
    assert kardex[0]["tipo"] == "REINTEGRO"
    assert Decimal(kardex[0]["cantidad"]) == 12
    assert len(kardex[0]["detalle_lotes"]) == 2
    assert len(kardex[1]["detalle_lotes"]) == 2

    tardio = disponibles["TARDE"]
    with Session(motor) as sesion, sesion.begin():
        usuario = sesion.scalar(select(Usuario).where(Usuario.correo == "admin@example.org"))
        inventario_service.consumir(sesion, producto["id"], Decimal(12), usuario, "VENTA-2")
    with Session(motor) as sesion, sesion.begin():
        usuario = sesion.scalar(select(Usuario).where(Usuario.correo == "admin@example.org"))
        inventario_service.reintegrar(
            sesion,
            producto["id"],
            Decimal(1),
            usuario,
            id_lote=tardio["id"],
        )
    assert await stock(cliente, admin, producto["id"]) == 19

    with Session(motor) as sesion, sesion.begin():
        usuario = sesion.scalar(select(Usuario).where(Usuario.correo == "admin@example.org"))
        with pytest.raises(NoEncontrado):
            inventario_service.reintegrar(
                sesion,
                producto["id"],
                Decimal(1),
                usuario,
                id_movimiento=99999,
            )

    with Session(motor) as sesion:
        registro = sesion.get(MovimientoInventario, kardex[0]["id"])
        registro.cantidad = Decimal(1)
        with pytest.raises(PermissionError):
            sesion.flush()
        sesion.rollback()
