from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.producto import Producto
from app.models.usuario import Usuario
from app.services import inventario_service
from app.services.errores import ErrorNegocio, NoEncontrado

from .apoyo import RUTA, caducidad, crear_compra, crear_producto, crear_proveedor

pytestmark = pytest.mark.anyio


async def test_reintegros_invalidos_y_limite_de_lote_generico(cliente, admin, producto, motor):
    ruta = f"{RUTA}/recepciones"
    proveedor = await crear_proveedor(cliente, admin)
    compra = await crear_compra(cliente, admin, proveedor["id"], producto, "4", "F-GEN")
    assert (
        await cliente.post(
            ruta,
            headers=admin,
            json={
                "id_compra": compra["id"],
                "caducidades": [caducidad(producto, 10, "GEN")],
            },
        )
    ).status_code == 201
    entrada = (await cliente.get(f"{RUTA}/kardex", headers=admin)).json()[0]

    with Session(motor) as sesion, sesion.begin():
        usuario = sesion.scalar(select(Usuario).where(Usuario.correo == "admin@example.org"))
        with pytest.raises(ErrorNegocio):
            inventario_service.consumir(sesion, producto["id"], Decimal(0), usuario)
        with pytest.raises(ErrorNegocio):
            inventario_service.reintegrar(sesion, producto["id"], Decimal(0), usuario)
        with pytest.raises(NoEncontrado):
            inventario_service.reintegrar(
                sesion, producto["id"], Decimal(1), usuario, id_lote=99999
            )
        with pytest.raises(NoEncontrado):
            inventario_service.reintegrar(
                sesion,
                producto["id"],
                Decimal(1),
                usuario,
                id_movimiento=entrada["id"],
            )
        with pytest.raises(ErrorNegocio):
            inventario_service.ajustar(sesion, SimpleNamespace(cantidad=Decimal(0)), usuario)

    with Session(motor) as sesion, sesion.begin():
        usuario = sesion.scalar(select(Usuario).where(Usuario.correo == "admin@example.org"))
        inventario_service.reintegrar(sesion, producto["id"], Decimal(1), usuario)
        inventario_service.reintegrar(sesion, producto["id"], Decimal(1), usuario)
    lotes = (
        await cliente.get(
            f"{RUTA}/lotes",
            headers=admin,
            params={"id_producto": producto["id"]},
        )
    ).json()
    generico = next(lote for lote in lotes if lote["codigo_lote"] == f"REINTEGRO-{producto['id']}")
    assert Decimal(generico["cantidad_disponible"]) == 2

    assert (
        await cliente.post(
            f"{RUTA}/ajustes",
            headers=admin,
            json={
                "id_producto": producto["id"],
                "tipo": "ENTRADA",
                "cantidad": "999999993.999",
                "motivo": "Conteo físico",
                "fecha_caducidad": caducidad(producto, 20)["fecha_caducidad"],
            },
        )
    ).status_code == 201
    with Session(motor) as sesion, sesion.begin():
        usuario = sesion.scalar(select(Usuario).where(Usuario.correo == "admin@example.org"))
        with pytest.raises(ErrorNegocio):
            inventario_service.reintegrar(sesion, producto["id"], Decimal(1), usuario)

    with Session(motor) as sesion, sesion.begin():
        producto_orm = sesion.get(Producto, producto["id"])
        with pytest.raises(ErrorNegocio):
            inventario_service._lote_generico(sesion, producto_orm, Decimal(1000000000))
        with pytest.raises(ErrorNegocio):
            inventario_service._lote_generico(sesion, producto_orm, Decimal("999999999.998"))


async def test_reintegro_parcial_por_referencia_e_identificador(cliente, admin, producto, motor):
    ruta = f"{RUTA}/recepciones"
    proveedor = await crear_proveedor(cliente, admin)

    fefo = await crear_producto(cliente, admin, producto, "P-FEFO-3", "Fefo", perecedero=False)
    for numero, dias in enumerate((5, 10, 20), start=1):
        compra_fefo = await crear_compra(
            cliente, admin, proveedor["id"], fefo, "1", f"F-FEFO-{numero}"
        )
        assert (
            await cliente.post(
                ruta,
                headers=admin,
                json={
                    "id_compra": compra_fefo["id"],
                    "caducidades": [caducidad(fefo, dias, f"FEFO-{numero}")],
                },
            )
        ).status_code == 201
    with Session(motor) as sesion, sesion.begin():
        usuario = sesion.scalar(select(Usuario).where(Usuario.correo == "admin@example.org"))
        inventario_service.consumir(sesion, fefo["id"], Decimal(2), usuario, "SAL-FEFO")
        inventario_service.reintegrar(sesion, fefo["id"], Decimal(1), usuario, "SAL-FEFO")
        salida = inventario_service.consumir(sesion, fefo["id"], Decimal(1), usuario, "SAL-ID")
        inventario_service.reintegrar(
            sesion, fefo["id"], Decimal(1), usuario, id_movimiento=salida.id
        )


async def test_devolucion_con_detalle_de_lote_inconsistente(cliente, admin, producto, motor):
    devolucion = await crear_producto(
        cliente, admin, producto, "P-DEV", "Devolución", perecedero=False
    )
    assert (
        await cliente.post(
            f"{RUTA}/ajustes",
            headers=admin,
            json={
                "id_producto": devolucion["id"],
                "tipo": "ENTRADA",
                "cantidad": "5",
                "motivo": "Conteo físico",
                "codigo_lote": "DEV",
            },
        )
    ).status_code == 201
    lote_dev = next(
        lote
        for lote in (
            await cliente.get(
                f"{RUTA}/lotes",
                headers=admin,
                params={"id_producto": devolucion["id"]},
            )
        ).json()
        if lote["codigo_lote"] == "DEV"
    )
    with Session(motor) as sesion, sesion.begin():
        producto_orm = sesion.get(Producto, devolucion["id"])
        falso = SimpleNamespace(
            detalle_lotes=[
                {"id_lote": 99999, "cantidad": "1"},
                {"id_lote": lote_dev["id"], "cantidad": "1"},
            ]
        )
        devueltos = inventario_service._devolver_a_lotes(sesion, producto_orm, Decimal(1), falso)
        assert len(devueltos) == 1
        vacio = SimpleNamespace(detalle_lotes=[])
        generico = inventario_service._devolver_a_lotes(sesion, producto_orm, Decimal(1), vacio)
        assert generico[0][1] == Decimal(1)
