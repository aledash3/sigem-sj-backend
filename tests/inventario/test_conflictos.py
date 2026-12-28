import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.proveedor import CompraProveedor
from app.services import inventario_service
from app.services.errores import Conflicto

from .apoyo import RUTA, caducidad, crear_compra, crear_pedido, crear_producto, crear_proveedor

pytestmark = pytest.mark.anyio


async def test_recepcion_revierte_error_de_integridad(cliente, admin, producto, monkeypatch):
    ruta = f"{RUTA}/recepciones"
    proveedor = await crear_proveedor(cliente, admin)

    compra_carrera = await crear_compra(cliente, admin, proveedor["id"], producto, "1", "F-CARRERA")

    def falla_integridad(*args, **kwargs):
        raise IntegrityError("INSERT", {}, Exception("carrera"))

    with monkeypatch.context() as contexto:
        contexto.setattr(inventario_service, "_ingresar_linea", falla_integridad)
        carrera = await cliente.post(
            ruta,
            headers=admin,
            json={
                "id_compra": compra_carrera["id"],
                "caducidades": [caducidad(producto, 10)],
            },
        )
        assert carrera.status_code == 409


async def test_pedido_recibido_con_factura_inconsistente(cliente, admin, producto, motor):
    ruta = f"{RUTA}/recepciones"
    proveedor = await crear_proveedor(cliente, admin)

    pedido = await crear_pedido(cliente, admin, proveedor["id"], producto, "1")
    compra = await crear_compra(
        cliente,
        admin,
        proveedor["id"],
        producto,
        "1",
        "F-INCONSISTENTE",
        id_pedido=pedido["id"],
    )
    assert (
        await cliente.post(
            ruta,
            headers=admin,
            json={
                "id_pedido": pedido["id"],
                "caducidades": [caducidad(producto, 10)],
            },
        )
    ).status_code == 201
    with Session(motor) as sesion, sesion.begin():
        registro = sesion.get(CompraProveedor, compra["id"])
        registro.estado_recepcion = "PENDIENTE"
    assert (
        await cliente.post(
            ruta,
            headers=admin,
            json={
                "id_compra": compra["id"],
                "caducidades": [caducidad(producto, 10)],
            },
        )
    ).status_code == 409


def test_pedido_inexistente_al_confirmar(motor):
    with Session(motor) as sesion, sesion.begin(), pytest.raises(Conflicto):
        inventario_service._marcar_recibido(sesion, "PEDIDO", 99999)


async def test_ajuste_revierte_error_de_integridad(cliente, admin, producto, monkeypatch):
    devolucion = await crear_producto(
        cliente, admin, producto, "P-DEV", "Devolución", perecedero=False
    )

    def falla_integridad(*args, **kwargs):
        raise IntegrityError("INSERT", {}, Exception("carrera"))

    with monkeypatch.context() as contexto:
        contexto.setattr(inventario_service.lote_repository, "guardar", falla_integridad)
        repetido = await cliente.post(
            f"{RUTA}/ajustes",
            headers=admin,
            json={
                "id_producto": devolucion["id"],
                "tipo": "ENTRADA",
                "cantidad": "1",
                "motivo": "Conteo físico",
                "codigo_lote": "NUEVO",
            },
        )
        assert repetido.status_code == 409
