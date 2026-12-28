from decimal import Decimal

import pytest
from reportlab.graphics.barcode.code128 import Code128
from reportlab.graphics.shapes import Drawing
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.usuario import Usuario
from app.schemas.inventario_schema import CodigoBarrasEntrada, EtiquetaEntrada
from app.services import etiqueta_service, inventario_service
from app.services.errores import Conflicto

from .apoyo import RUTA, crear_producto, verificar_ean13

pytestmark = pytest.mark.anyio


async def test_codigo_de_producto_inactivo(cliente, admin, producto):
    barcode_inactivo = await crear_producto(
        cliente, admin, producto, "P-COD-INACT", "Código inactivo", perecedero=False
    )
    await cliente.patch(f"/api/productos/{barcode_inactivo['id']}/desactivar", headers=admin)
    assert (
        await cliente.patch(
            f"{RUTA}/productos/{barcode_inactivo['id']}/codigo-barras",
            headers=admin,
            json={},
        )
    ).status_code == 409


async def test_colision_con_codigo_interno(cliente, admin, producto):
    primero = await crear_producto(
        cliente, admin, producto, "P-COD-A", "Código A", perecedero=False
    )
    segundo = await crear_producto(
        cliente, admin, producto, "P-COD-B", "Código B", perecedero=False
    )
    codigo_segundo = inventario_service._generar_ean13(segundo["id"])
    assert (
        await cliente.patch(
            f"{RUTA}/productos/{primero['id']}/codigo-barras",
            headers=admin,
            json={"codigo": codigo_segundo},
        )
    ).status_code == 200
    assert (
        await cliente.post(
            f"{RUTA}/etiquetas", headers=admin, json={"id_productos": [segundo["id"]]}
        )
    ).status_code == 409


async def test_codigo_barras_ean13_y_respaldo_code128():
    ean = inventario_service._generar_ean13(7)
    assert etiqueta_service._ean13_valido(ean) is True
    assert etiqueta_service._ean13_valido("1234567890123") is False
    assert etiqueta_service._ean13_valido("123") is False
    assert etiqueta_service._ean13_valido("abcdefghijklm") is False
    assert isinstance(etiqueta_service._codigo_barras(ean), Drawing)
    respaldo = etiqueta_service._codigo_barras("1234567890123")
    assert isinstance(respaldo, Code128)
    assert respaldo.value == "1234567890123"


async def test_codigos_barras_y_etiquetas(cliente, admin, cajero, bodeguero, producto):
    nuevo = await crear_producto(
        cliente, admin, producto, "P-LABEL", "Galleta", precio="3.50", perecedero=False
    )
    ruta = f"{RUTA}/productos/{nuevo['id']}/codigo-barras"
    assert (await cliente.patch(ruta, headers=cajero, json={})).status_code == 403

    generado = await cliente.patch(ruta, headers=bodeguero, json={})
    assert generado.status_code == 200, generado.text
    codigo = generado.json()["codigo_barras"]
    verificar_ean13(codigo)
    assert (await cliente.patch(ruta, headers=admin, json={})).status_code == 409

    assert (await cliente.patch(ruta, headers=admin, json={"codigo": "123"})).status_code == 422

    otro = await crear_producto(cliente, admin, producto, "P-OTRO", "Jugo", perecedero=False)
    ruta_otro = f"{RUTA}/productos/{otro['id']}/codigo-barras"
    explicito = await cliente.patch(ruta_otro, headers=admin, json={"codigo": "1234567890123"})
    assert explicito.status_code == 200
    assert explicito.json()["codigo_barras"] == "1234567890123"
    repetido = await cliente.patch(ruta, headers=admin, json={"codigo": "1234567890123"})
    assert repetido.status_code == 409

    etiquetas = await cliente.post(
        f"{RUTA}/etiquetas",
        headers=bodeguero,
        json={"id_productos": [nuevo["id"]], "copias": 2},
    )
    assert etiquetas.status_code == 201, etiquetas.text
    etiqueta = etiquetas.json()[0]
    assert etiqueta["codigo_barras"] == codigo
    assert Decimal(etiqueta["precio"]) == Decimal("3.50")
    assert etiqueta["copias"] == 2
    assert (
        await cliente.post(
            f"{RUTA}/etiquetas",
            headers=admin,
            json={"id_productos": [nuevo["id"], nuevo["id"]]},
        )
    ).status_code == 422
    assert (
        await cliente.post(f"{RUTA}/etiquetas", headers=admin, json={"id_productos": [999]})
    ).status_code == 404
    assert (
        await cliente.post(
            f"{RUTA}/etiquetas", headers=cajero, json={"id_productos": [nuevo["id"]]}
        )
    ).status_code == 403

    sin_codigo = await crear_producto(
        cliente, admin, producto, "P-SIN-CODIGO", "Café", perecedero=False
    )
    automatica = await cliente.post(
        f"{RUTA}/etiquetas",
        headers=admin,
        json={"id_productos": [sin_codigo["id"]]},
    )
    assert automatica.status_code == 201, automatica.text
    codigo_auto = automatica.json()[0]["codigo_barras"]
    verificar_ean13(codigo_auto)
    consultado = await cliente.get(f"/api/productos/{sin_codigo['id']}", headers=admin)
    assert consultado.json()["codigo_barras"] == codigo_auto

    pdf = await cliente.post(
        f"{RUTA}/etiquetas/pdf",
        headers=admin,
        json={"id_productos": [nuevo["id"], otro["id"]], "copias": 1},
    )
    assert pdf.status_code == 201
    assert pdf.headers["content-type"].startswith("application/pdf")
    assert pdf.content.startswith(b"%PDF")

    await cliente.patch(f"/api/productos/{otro['id']}/desactivar", headers=admin)
    inactivo = await cliente.post(
        f"{RUTA}/etiquetas", headers=admin, json={"id_productos": [otro["id"]]}
    )
    assert inactivo.status_code == 409


async def test_colision_al_guardar_codigo_o_etiqueta(cliente, admin, producto, motor, monkeypatch):
    con_codigo = await crear_producto(
        cliente, admin, producto, "P-COD-ERROR", "Código", perecedero=False
    )

    def falla_flush(*args, **kwargs):
        raise IntegrityError("INSERT", {}, Exception("carrera código"))

    with Session(motor) as sesion:
        usuario = sesion.scalar(select(Usuario).where(Usuario.correo == "admin@example.org"))
        monkeypatch.setattr(sesion, "flush", falla_flush)
        with pytest.raises(Conflicto):
            inventario_service.asignar_codigo_barras(
                sesion, con_codigo["id"], CodigoBarrasEntrada(), usuario
            )

    con_etiqueta = await crear_producto(
        cliente, admin, producto, "P-ETIQUETA-ERROR", "Etiqueta", perecedero=False
    )
    with Session(motor) as sesion:
        usuario = sesion.scalar(select(Usuario).where(Usuario.correo == "admin@example.org"))
        monkeypatch.setattr(sesion, "flush", falla_flush)
        with pytest.raises(Conflicto):
            inventario_service.etiquetas(
                sesion,
                EtiquetaEntrada(id_productos=[con_etiqueta["id"]]),
                usuario,
            )
