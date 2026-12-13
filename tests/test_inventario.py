from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from reportlab.graphics.barcode.code128 import Code128
from reportlab.graphics.shapes import Drawing
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.inventario import MovimientoInventario
from app.models.producto import Producto
from app.models.proveedor import CompraProveedor
from app.models.usuario import Usuario
from app.schemas.inventario_schema import CodigoBarrasEntrada, EtiquetaEntrada
from app.services import etiqueta_service, inventario_service
from app.services.errores import Conflicto, ErrorNegocio, NoEncontrado

pytestmark = pytest.mark.anyio

# La app trabaja con la fecha de Ecuador; el runner de CI corre en UTC.
HOY = datetime.now(ZoneInfo("America/Guayaquil")).date()

RUTA = "/api/inventario"
PROVEEDOR = {
    "ruc": "1790000000001",
    "razon_social": "Distribuidora Andina",
    "telefono": "0990000000",
    "correo": "ventas@example.org",
    "plazo_pago_dias": 30,
}


async def crear_proveedor(cliente, headers, ruc: str = PROVEEDOR["ruc"]) -> dict:
    respuesta = await cliente.post(
        "/api/proveedores", headers=headers, json=PROVEEDOR | {"ruc": ruc}
    )
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()


async def crear_producto(
    cliente,
    headers,
    base: dict,
    codigo: str,
    nombre: str,
    precio: str = "2.00",
    perecedero: bool = True,
    codigo_barras: str | None = None,
) -> dict:
    datos = {
        "codigo_interno": codigo,
        "nombre": nombre,
        "id_categoria": base["categoria"]["id"],
        "costo_unitario": "1.00",
        "precio_venta": precio,
        "unidad_medida": "unidad",
        "stock_minimo": 5,
        "es_perecible": perecedero,
    }
    if codigo_barras is not None:
        datos["codigo_barras"] = codigo_barras
    respuesta = await cliente.post("/api/productos", headers=headers, json=datos)
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()


async def crear_compra(
    cliente,
    headers,
    id_proveedor: int,
    producto: dict,
    cantidad: str,
    numero: str,
    id_pedido: int | None = None,
) -> dict:
    datos = {
        "id_proveedor": id_proveedor,
        "numero": numero,
        "fecha_compra": str(HOY),
        "detalles": [
            {
                "id_producto": producto["id"],
                "cantidad": cantidad,
                "costo_unitario": "0.80",
            }
        ],
    }
    if id_pedido is not None:
        datos["id_pedido"] = id_pedido
    respuesta = await cliente.post("/api/compras", headers=headers, json=datos)
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()


async def crear_pedido(
    cliente, headers, id_proveedor: int, producto: dict, cantidad: str
) -> dict:
    respuesta = await cliente.post(
        "/api/pedidos",
        headers=headers,
        json={
            "id_proveedor": id_proveedor,
            "detalles": [
                {
                    "id_producto": producto["id"],
                    "cantidad": cantidad,
                    "costo_unitario": "0.80",
                }
            ],
        },
    )
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()


def caducidad(producto: dict, dias: int, codigo: str | None = None) -> dict:
    item = {
        "id_producto": producto["id"],
        "fecha_caducidad": str(HOY + timedelta(days=dias)),
    }
    if codigo is not None:
        item["codigo_lote"] = codigo
    return item


async def stock(cliente, headers, id_producto: int) -> Decimal:
    respuesta = await cliente.get(f"/api/productos/{id_producto}", headers=headers)
    return Decimal(respuesta.json()["stock_actual"])


def verificar_ean13(codigo: str) -> None:
    assert len(codigo) == 13 and codigo.isdigit()
    suma = sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(codigo[:12]))
    assert int(codigo[-1]) == (10 - suma % 10) % 10


async def test_recepcion_compra_caducidad_y_doble_recepcion(
    cliente, admin, producto
):
    proveedor = await crear_proveedor(cliente, admin)
    compra = await crear_compra(
        cliente, admin, proveedor["id"], producto, "20", "F-001"
    )
    ruta = f"{RUTA}/recepciones"

    sin_caducidad = await cliente.post(
        ruta, headers=admin, json={"id_compra": compra["id"]}
    )
    assert sin_caducidad.status_code == 422
    assert await stock(cliente, admin, producto["id"]) == 0

    pasada = await cliente.post(
        ruta,
        headers=admin,
        json={"id_compra": compra["id"], "caducidades": [caducidad(producto, -2)]},
    )
    assert pasada.status_code == 422
    assert await stock(cliente, admin, producto["id"]) == 0

    ajeno = await cliente.post(
        ruta,
        headers=admin,
        json={
            "id_compra": compra["id"],
            "caducidades": [caducidad({"id": 999}, 10)],
        },
    )
    assert ajeno.status_code == 422

    valida = await cliente.post(
        ruta,
        headers=admin,
        json={
            "id_compra": compra["id"],
            "caducidades": [caducidad(producto, 30, "LOTE-F001")],
        },
    )
    assert valida.status_code == 201, valida.text
    recepcion = valida.json()
    assert recepcion["origen"] == "COMPRA" and recepcion["id_documento"] == compra["id"]
    movimiento = recepcion["movimientos"][0]
    assert movimiento["tipo"] == "ENTRADA"
    assert Decimal(movimiento["cantidad"]) == 20
    assert Decimal(movimiento["saldo"]) == 20
    assert movimiento["id_lote"] is not None

    assert await stock(cliente, admin, producto["id"]) == 20
    lotes = (
        await cliente.get(
            f"{RUTA}/lotes", headers=admin, params={"id_producto": producto["id"]}
        )
    ).json()
    assert len(lotes) == 1
    assert lotes[0]["codigo_lote"] == "LOTE-F001"
    assert Decimal(lotes[0]["cantidad_disponible"]) == 20

    recibida = await cliente.get(f"/api/compras/{compra['id']}", headers=admin)
    assert recibida.json()["estado_recepcion"] == "RECIBIDA"

    repetida = await cliente.post(
        ruta,
        headers=admin,
        json={
            "id_compra": compra["id"],
            "caducidades": [caducidad(producto, 30, "OTRO")],
        },
    )
    assert repetida.status_code == 409
    assert await stock(cliente, admin, producto["id"]) == 20

    assert (
        await cliente.post(
            ruta,
            headers=admin,
            json={"id_compra": compra["id"], "id_pedido": 1},
        )
    ).status_code == 422
    assert (await cliente.post(ruta, headers=admin, json={})).status_code == 422
    assert (await cliente.get(RUTA + "/lotes")).status_code == 401


async def test_recepcion_pedido_y_doble_ingreso(cliente, admin, producto):
    proveedor = await crear_proveedor(cliente, admin)
    pedido = await crear_pedido(cliente, admin, proveedor["id"], producto, "3")
    ruta = f"{RUTA}/recepciones"

    assert (
        await cliente.post(
            ruta, headers=admin, json={"id_pedido": pedido["id"]}
        )
    ).status_code == 422

    recibido = await cliente.post(
        ruta,
        headers=admin,
        json={
            "id_pedido": pedido["id"],
            "caducidades": [caducidad(producto, 15)],
        },
    )
    assert recibido.status_code == 201, recibido.text
    assert recibido.json()["origen"] == "PEDIDO"
    assert await stock(cliente, admin, producto["id"]) == 3

    consultado = await cliente.get(f"/api/pedidos/{pedido['id']}", headers=admin)
    assert consultado.json()["estado"] == "RECIBIDO"
    assert consultado.json()["estado_recepcion"] == "RECIBIDA"
    assert (
        await cliente.post(
            ruta,
            headers=admin,
            json={
                "id_pedido": pedido["id"],
                "caducidades": [caducidad(producto, 15)],
            },
        )
    ).status_code == 409

    cancelado = await crear_pedido(cliente, admin, proveedor["id"], producto, "2")
    await cliente.patch(
        f"/api/pedidos/{cancelado['id']}/estado",
        headers=admin,
        json={"estado": "CANCELADO"},
    )
    assert (
        await cliente.post(
            ruta,
            headers=admin,
            json={
                "id_pedido": cancelado["id"],
                "caducidades": [caducidad(producto, 15)],
            },
        )
    ).status_code == 409
    assert await stock(cliente, admin, producto["id"]) == 3


async def test_recepcion_pedido_sincroniza_factura_sin_duplicar_stock(
    cliente, admin, producto
):
    proveedor = await crear_proveedor(cliente, admin)
    pedido = await crear_pedido(cliente, admin, proveedor["id"], producto, "3")
    compra = await crear_compra(
        cliente,
        admin,
        proveedor["id"],
        producto,
        "3",
        "F-SINCRONIZA",
        id_pedido=pedido["id"],
    )
    assert compra["estado_recepcion"] == "PENDIENTE"

    recibido = await cliente.post(
        f"{RUTA}/recepciones",
        headers=admin,
        json={
            "id_pedido": pedido["id"],
            "caducidades": [caducidad(producto, 15)],
        },
    )
    assert recibido.status_code == 201, recibido.text
    assert await stock(cliente, admin, producto["id"]) == 3

    factura = await cliente.get(f"/api/compras/{compra['id']}", headers=admin)
    assert factura.json()["estado_recepcion"] == "RECIBIDA"

    repetida = await cliente.post(
        f"{RUTA}/recepciones",
        headers=admin,
        json={
            "id_compra": compra["id"],
            "caducidades": [caducidad(producto, 15)],
        },
    )
    assert repetida.status_code == 409
    assert await stock(cliente, admin, producto["id"]) == 3


async def test_recepcion_pedido_usa_costo_de_factura_asociada(
    cliente, admin, producto
):
    proveedor = await crear_proveedor(cliente, admin)
    pedido = await cliente.post(
        "/api/pedidos",
        headers=admin,
        json={
            "id_proveedor": proveedor["id"],
            "detalles": [{"id_producto": producto["id"], "cantidad": "10"}],
        },
    )
    assert pedido.status_code == 201, pedido.text
    assert Decimal(pedido.json()["detalles"][0]["costo_unitario"]) == 0
    compra = await crear_compra(
        cliente,
        admin,
        proveedor["id"],
        producto,
        "10",
        "F-COSTO-PEDIDO",
        id_pedido=pedido.json()["id"],
    )

    recibido = await cliente.post(
        f"{RUTA}/recepciones",
        headers=admin,
        json={
            "id_pedido": pedido.json()["id"],
            "caducidades": [caducidad(producto, 15)],
        },
    )

    assert recibido.status_code == 201, recibido.text
    lotes = (
        await cliente.get(
            f"{RUTA}/lotes", headers=admin, params={"id_producto": producto["id"]}
        )
    ).json()
    assert len(lotes) == 1
    assert Decimal(lotes[0]["costo_unitario"]) == Decimal("0.80")
    assert Decimal(lotes[0]["cantidad_inicial"]) == Decimal(10)
    factura = await cliente.get(f"/api/compras/{compra['id']}", headers=admin)
    assert factura.json()["estado_recepcion"] == "RECIBIDA"


async def test_recepcion_rechaza_documentos_productos_y_lotes_invalidos(
    cliente, admin, producto
):
    ruta = f"{RUTA}/recepciones"
    proveedor = await crear_proveedor(cliente, admin)
    assert (
        await cliente.post(ruta, headers=admin, json={"id_compra": 999})
    ).status_code == 404
    assert (
        await cliente.post(ruta, headers=admin, json={"id_pedido": 999})
    ).status_code == 404

    cancelado = await crear_pedido(cliente, admin, proveedor["id"], producto, "1")
    compra_cancelada = await crear_compra(
        cliente,
        admin,
        proveedor["id"],
        producto,
        "1",
        "F-CANCEL",
        id_pedido=cancelado["id"],
    )
    await cliente.patch(
        f"/api/pedidos/{cancelado['id']}/estado",
        headers=admin,
        json={"estado": "CANCELADO"},
    )
    respuesta = await cliente.post(
        ruta,
        headers=admin,
        json={
            "id_compra": compra_cancelada["id"],
            "caducidades": [caducidad(producto, 10)],
        },
    )
    assert respuesta.status_code == 409

    enlazado = await crear_pedido(cliente, admin, proveedor["id"], producto, "2")
    compra_enlazada = await crear_compra(
        cliente,
        admin,
        proveedor["id"],
        producto,
        "2",
        "F-ENLACE",
        id_pedido=enlazado["id"],
    )
    recibida = await cliente.post(
        ruta,
        headers=admin,
        json={
            "id_compra": compra_enlazada["id"],
            "caducidades": [caducidad(producto, 10)],
        },
    )
    assert recibida.status_code == 201, recibida.text
    consultado = await cliente.get(f"/api/pedidos/{enlazado['id']}", headers=admin)
    assert consultado.json()["estado"] == "RECIBIDO"
    assert consultado.json()["estado_recepcion"] == "RECIBIDA"

    inactivo = await crear_producto(
        cliente, admin, producto, "P-INACT-REC", "Inactivo", perecedero=False
    )
    compra_inactivo = await crear_compra(
        cliente, admin, proveedor["id"], inactivo, "1", "F-INACT"
    )
    await cliente.patch(f"/api/productos/{inactivo['id']}/desactivar", headers=admin)
    assert (
        await cliente.post(
            ruta, headers=admin, json={"id_compra": compra_inactivo["id"]}
        )
    ).status_code == 409

    lleno = await crear_producto(
        cliente, admin, producto, "P-LLENO", "Lleno", perecedero=False
    )
    assert (
        await cliente.post(
            f"{RUTA}/ajustes",
            headers=admin,
            json={
                "id_producto": lleno["id"],
                "tipo": "ENTRADA",
                "cantidad": "999999999.999",
                "motivo": "Conteo físico",
            },
        )
    ).status_code == 201
    compra_lleno = await crear_compra(
        cliente, admin, proveedor["id"], lleno, "1", "F-LLENO"
    )
    assert (
        await cliente.post(
            ruta, headers=admin, json={"id_compra": compra_lleno["id"]}
        )
    ).status_code == 422

    duplicado = await crear_producto(
        cliente, admin, producto, "P-DUP-LOTE", "Duplicado", perecedero=False
    )
    primera = await crear_compra(
        cliente, admin, proveedor["id"], duplicado, "1", "F-DUP-1"
    )
    assert (
        await cliente.post(
            ruta,
            headers=admin,
            json={
                "id_compra": primera["id"],
                "caducidades": [caducidad(duplicado, 10, "LOTE-REPE")],
            },
        )
    ).status_code == 201
    segunda = await crear_compra(
        cliente, admin, proveedor["id"], duplicado, "1", "F-DUP-2"
    )
    repeat = await cliente.post(
        ruta,
        headers=admin,
        json={
            "id_compra": segunda["id"],
            "caducidades": [caducidad(duplicado, 10, "LOTE-REPE")],
        },
    )
    assert repeat.status_code == 409


async def test_reintegro_generico_y_validaciones_internas(
    cliente, admin, motor, producto
):
    ruta = f"{RUTA}/recepciones"
    proveedor = await crear_proveedor(cliente, admin)
    compra = await crear_compra(
        cliente, admin, proveedor["id"], producto, "4", "F-GEN"
    )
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
        usuario = sesion.scalar(
            select(Usuario).where(Usuario.correo == "admin@example.org")
        )
        with pytest.raises(ErrorNegocio):
            inventario_service.consumir(
                sesion, producto["id"], Decimal(0), usuario
            )
        with pytest.raises(ErrorNegocio):
            inventario_service.reintegrar(
                sesion, producto["id"], Decimal(0), usuario
            )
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
            inventario_service.ajustar(
                sesion, SimpleNamespace(cantidad=Decimal(0)), usuario
            )

    with Session(motor) as sesion, sesion.begin():
        usuario = sesion.scalar(
            select(Usuario).where(Usuario.correo == "admin@example.org")
        )
        inventario_service.reintegrar(
            sesion, producto["id"], Decimal(1), usuario
        )
        inventario_service.reintegrar(
            sesion, producto["id"], Decimal(1), usuario
        )
    lotes = (
        await cliente.get(
            f"{RUTA}/lotes",
            headers=admin,
            params={"id_producto": producto["id"]},
        )
    ).json()
    generico = next(
        lote for lote in lotes if lote["codigo_lote"] == f"REINTEGRO-{producto['id']}"
    )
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
        usuario = sesion.scalar(
            select(Usuario).where(Usuario.correo == "admin@example.org")
        )
        with pytest.raises(ErrorNegocio):
            inventario_service.reintegrar(
                sesion, producto["id"], Decimal(1), usuario
            )

    ajuste = {
        "id_producto": (await crear_producto(
            cliente, admin, producto, "P-DUP-AJ", "Ajuste", perecedero=False
        ))["id"],
        "tipo": "ENTRADA",
        "cantidad": "1",
        "motivo": "Conteo físico",
        "codigo_lote": "REPE",
    }
    assert (await cliente.post(f"{RUTA}/ajustes", headers=admin, json=ajuste)).status_code == 201
    assert (await cliente.post(f"{RUTA}/ajustes", headers=admin, json=ajuste)).status_code == 409

    barcode_inactivo = await crear_producto(
        cliente, admin, producto, "P-COD-INACT", "Código inactivo", perecedero=False
    )
    await cliente.patch(
        f"/api/productos/{barcode_inactivo['id']}/desactivar", headers=admin
    )
    assert (
        await cliente.patch(
            f"{RUTA}/productos/{barcode_inactivo['id']}/codigo-barras",
            headers=admin,
            json={},
        )
    ).status_code == 409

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

    fefo = await crear_producto(
        cliente, admin, producto, "P-FEFO-3", "Fefo", perecedero=False
    )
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
        usuario = sesion.scalar(
            select(Usuario).where(Usuario.correo == "admin@example.org")
        )
        inventario_service.consumir(
            sesion, fefo["id"], Decimal(2), usuario, "SAL-FEFO"
        )
        inventario_service.reintegrar(
            sesion, fefo["id"], Decimal(1), usuario, "SAL-FEFO"
        )
        salida = inventario_service.consumir(
            sesion, fefo["id"], Decimal(1), usuario, "SAL-ID"
        )
        inventario_service.reintegrar(
            sesion, fefo["id"], Decimal(1), usuario, id_movimiento=salida.id
        )

    with Session(motor) as sesion, sesion.begin():
        producto_orm = sesion.get(Producto, producto["id"])
        with pytest.raises(ErrorNegocio):
            inventario_service._lote_generico(
                sesion, producto_orm, Decimal(1000000000)
            )
        with pytest.raises(ErrorNegocio):
            inventario_service._lote_generico(
                sesion, producto_orm, Decimal("999999999.998")
            )


async def test_rechaza_identificadores_y_cantidades_invalidas(
    cliente, admin, producto
):
    ruta_codigo = f"{RUTA}/productos/0/codigo-barras"
    assert (await cliente.patch(ruta_codigo, headers=admin, json={})).status_code == 422
    ruta_negativa = f"{RUTA}/productos/-1/codigo-barras"
    assert (
        await cliente.patch(ruta_negativa, headers=admin, json={})
    ).status_code == 422

    etiquetas = {"id_productos": [0], "copias": 1}
    assert (
        await cliente.post(f"{RUTA}/etiquetas", headers=admin, json=etiquetas)
    ).status_code == 422
    demasiadas = {"id_productos": [producto["id"]] * 101}
    assert (
        await cliente.post(f"{RUTA}/etiquetas", headers=admin, json=demasiadas)
    ).status_code == 422
    for copias in (0, 51):
        assert (
            await cliente.post(
                f"{RUTA}/etiquetas",
                headers=admin,
                json={"id_productos": [producto["id"]], "copias": copias},
            )
        ).status_code == 422

    base = {
        "id_producto": producto["id"],
        "tipo": "ENTRADA",
        "cantidad": "1",
        "motivo": "Conteo físico",
    }
    for cantidad in ("0", "-5", "1.2345"):
        assert (
            await cliente.post(
                f"{RUTA}/ajustes", headers=admin, json=base | {"cantidad": cantidad}
            )
        ).status_code == 422
    assert (
        await cliente.post(
            f"{RUTA}/recepciones",
            headers=admin,
            json={"id_compra": 0, "caducidades": []},
        )
    ).status_code == 422
    assert (
        await cliente.post(
            f"{RUTA}/recepciones",
            headers=admin,
            json={
                "id_compra": 1,
                "caducidades": [caducidad(producto, 1) for _ in range(101)],
            },
        )
    ).status_code == 422


async def test_limita_cantidades_y_totales(cliente, admin, producto):
    ruta = f"{RUTA}/ajustes"
    grande = {
        "id_producto": producto["id"],
        "tipo": "ENTRADA",
        "cantidad": "999999999.999",
        "motivo": "Conteo físico",
        "fecha_caducidad": caducidad(producto, 10)["fecha_caducidad"],
    }
    assert (await cliente.post(ruta, headers=admin, json=grande)).status_code == 201
    assert (
        await cliente.post(ruta, headers=admin, json=grande | {"cantidad": "1"})
    ).status_code == 422
    assert await stock(cliente, admin, producto["id"]) == Decimal("999999999.999")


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


async def test_aceptacion_fefo_sin_stock_negativo_y_reintegro(
    cliente, admin, motor, producto
):
    proveedor = await crear_proveedor(cliente, admin)
    primera = await crear_compra(
        cliente, admin, proveedor["id"], producto, "10", "F-010"
    )
    segunda = await crear_compra(
        cliente, admin, proveedor["id"], producto, "20", "F-020"
    )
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
        usuario = sesion.scalar(
            select(Usuario).where(Usuario.correo == "admin@example.org")
        )
        with pytest.raises(Conflicto):
            inventario_service.consumir(
                sesion, producto["id"], Decimal(31), usuario, "VENTA-1"
            )
    assert await stock(cliente, admin, producto["id"]) == 30
    kardex = (await cliente.get(f"{RUTA}/kardex", headers=admin)).json()
    assert [movimiento["tipo"] for movimiento in kardex] == ["ENTRADA", "ENTRADA"]

    with Session(motor) as sesion, sesion.begin():
        usuario = sesion.scalar(
            select(Usuario).where(Usuario.correo == "admin@example.org")
        )
        inventario_service.consumir(
            sesion, producto["id"], Decimal(12), usuario, "VENTA-1"
        )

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
        usuario = sesion.scalar(
            select(Usuario).where(Usuario.correo == "admin@example.org")
        )
        with pytest.raises(ErrorNegocio):
            inventario_service.reintegrar(
                sesion, producto["id"], Decimal(13), usuario, "VENTA-1"
            )

    lotes_por_codigo = {lote["codigo_lote"]: lote for lote in lotes}
    with Session(motor) as sesion, sesion.begin():
        usuario = sesion.scalar(
            select(Usuario).where(Usuario.correo == "admin@example.org")
        )
        movimiento = inventario_service.reintegrar(
            sesion, producto["id"], Decimal(12), usuario, "VENTA-1"
        )
        assert movimiento.tipo == "REINTEGRO"
        assert [
            (item["id_lote"], Decimal(item["cantidad"]))
            for item in movimiento.detalle_lotes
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
        usuario = sesion.scalar(
            select(Usuario).where(Usuario.correo == "admin@example.org")
        )
        with pytest.raises(ErrorNegocio):
            inventario_service.reintegrar(
                sesion, producto["id"], Decimal(1), usuario, "VENTA-1"
            )
    assert await stock(cliente, admin, producto["id"]) == 30

    kardex = (await cliente.get(f"{RUTA}/kardex", headers=admin)).json()
    assert kardex[0]["tipo"] == "REINTEGRO"
    assert Decimal(kardex[0]["cantidad"]) == 12
    assert len(kardex[0]["detalle_lotes"]) == 2
    assert len(kardex[1]["detalle_lotes"]) == 2

    tardio = disponibles["TARDE"]
    with Session(motor) as sesion, sesion.begin():
        usuario = sesion.scalar(
            select(Usuario).where(Usuario.correo == "admin@example.org")
        )
        inventario_service.consumir(
            sesion, producto["id"], Decimal(12), usuario, "VENTA-2"
        )
    with Session(motor) as sesion, sesion.begin():
        usuario = sesion.scalar(
            select(Usuario).where(Usuario.correo == "admin@example.org")
        )
        inventario_service.reintegrar(
            sesion,
            producto["id"],
            Decimal(1),
            usuario,
            id_lote=tardio["id"],
        )
    assert await stock(cliente, admin, producto["id"]) == 19

    with Session(motor) as sesion, sesion.begin():
        usuario = sesion.scalar(
            select(Usuario).where(Usuario.correo == "admin@example.org")
        )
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


async def test_ajustes_permisos_motivo_y_caducidad(cliente, admin, bodeguero, producto):
    ruta = f"{RUTA}/ajustes"
    base = {
        "id_producto": producto["id"],
        "tipo": "ENTRADA",
        "cantidad": "5",
        "motivo": "Conteo físico",
    }
    assert (await cliente.post(ruta, headers=bodeguero, json=base)).status_code == 403
    assert (
        await cliente.post(ruta, headers=admin, json=base | {"motivo": "x"})
    ).status_code == 422
    assert (await cliente.post(ruta, headers=admin, json=base)).status_code == 422
    assert (
        await cliente.post(
            ruta,
            headers=admin,
            json=base | {"fecha_caducidad": str(HOY - timedelta(days=2))},
        )
    ).status_code == 422

    alta = await cliente.post(
        ruta,
        headers=admin,
        json=base | {"fecha_caducidad": caducidad(producto, 10)["fecha_caducidad"]},
    )
    assert alta.status_code == 201, alta.text
    assert Decimal(alta.json()["stock_actual"]) == 5
    assert alta.json()["movimiento"]["tipo"] == "AJUSTE"
    assert Decimal(alta.json()["movimiento"]["cantidad"]) == 5
    assert alta.json()["movimiento"]["motivo"] == "Conteo físico"

    salida = await cliente.post(
        ruta,
        headers=admin,
        json={
            "id_producto": producto["id"],
            "tipo": "SALIDA",
            "cantidad": "3",
            "motivo": "Producto dañado",
        },
    )
    assert salida.status_code == 201, salida.text
    assert Decimal(salida.json()["stock_actual"]) == 2
    assert Decimal(salida.json()["movimiento"]["cantidad"]) == -3

    exceso = await cliente.post(
        ruta,
        headers=admin,
        json={
            "id_producto": producto["id"],
            "tipo": "SALIDA",
            "cantidad": "10",
            "motivo": "Producto dañado",
        },
    )
    assert exceso.status_code == 409
    assert await stock(cliente, admin, producto["id"]) == 2
    assert len((await cliente.get(f"{RUTA}/kardex", headers=admin)).json()) == 2

    assert (
        await cliente.post(
            ruta,
            headers=admin,
            json={
                "id_producto": producto["id"],
                "tipo": "SALIDA",
                "cantidad": "1",
                "motivo": "Producto dañado",
                "fecha_caducidad": str(HOY + timedelta(days=5)),
            },
        )
    ).status_code == 422

    no_perecedero = await crear_producto(
        cliente,
        admin,
        producto,
        "P-NO-PERE",
        "Arroz",
        perecedero=False,
    )
    sin_caducidad = await cliente.post(
        ruta,
        headers=admin,
        json={
            "id_producto": no_perecedero["id"],
            "tipo": "ENTRADA",
            "cantidad": "2",
            "motivo": "Sobrante de conteo",
        },
    )
    assert sin_caducidad.status_code == 201
    assert await stock(cliente, admin, no_perecedero["id"]) == 2

    await cliente.patch(
        f"/api/productos/{no_perecedero['id']}/desactivar", headers=admin
    )
    inactivo = await cliente.post(
        ruta,
        headers=admin,
        json={
            "id_producto": no_perecedero["id"],
            "tipo": "ENTRADA",
            "cantidad": "1",
            "motivo": "Sobrante de conteo",
        },
    )
    assert inactivo.status_code == 409


async def test_alertas_umbral_y_permisos(cliente, admin, cajero, producto):
    alertas = (await cliente.get(f"{RUTA}/alertas", headers=cajero)).json()
    assert alertas["dias_aviso"] == 7
    assert [a["producto"]["id"] for a in alertas["stock_minimo"]] == [producto["id"]]

    await cliente.post(
        f"{RUTA}/ajustes",
        headers=admin,
        json={
            "id_producto": producto["id"],
            "tipo": "ENTRADA",
            "cantidad": "3",
            "motivo": "Conteo físico",
            "fecha_caducidad": caducidad(producto, 3)["fecha_caducidad"],
        },
    )
    alertas = (await cliente.get(f"{RUTA}/alertas", headers=admin)).json()
    assert len(alertas["por_caducar"]) == 1
    assert alertas["por_caducar"][0]["dias_restantes"] == 3
    assert Decimal(alertas["por_caducar"][0]["cantidad_disponible"]) == 3

    await cliente.patch(
        "/api/parametros",
        headers=admin,
        json={"parametros": [{"clave": "dias_aviso_caducidad", "valor": "1"}]},
    )
    alertas = (await cliente.get(f"{RUTA}/alertas", headers=admin)).json()
    assert alertas["dias_aviso"] == 1
    assert alertas["por_caducar"] == []
    assert (await cliente.get(f"{RUTA}/alertas")).status_code == 401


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

    assert (
        await cliente.patch(ruta, headers=admin, json={"codigo": "123"})
    ).status_code == 422

    otro = await crear_producto(
        cliente, admin, producto, "P-OTRO", "Jugo", perecedero=False
    )
    ruta_otro = f"{RUTA}/productos/{otro['id']}/codigo-barras"
    explicito = await cliente.patch(
        ruta_otro, headers=admin, json={"codigo": "1234567890123"}
    )
    assert explicito.status_code == 200
    assert explicito.json()["codigo_barras"] == "1234567890123"
    repetido = await cliente.patch(
        ruta, headers=admin, json={"codigo": "1234567890123"}
    )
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
        await cliente.post(
            f"{RUTA}/etiquetas", headers=admin, json={"id_productos": [999]}
        )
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
    consultado = await cliente.get(
        f"/api/productos/{sin_codigo['id']}", headers=admin
    )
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


async def test_kardex_filtros_y_rango_invalido(cliente, admin, producto):
    assert (
        await cliente.get(
            f"{RUTA}/kardex",
            headers=admin,
            params={"desde": "2026-12-31", "hasta": "2026-12-01"},
        )
    ).status_code == 422
    assert (
        await cliente.get(
            f"{RUTA}/kardex", headers=admin, params={"tipo": "OTRO"}
        )
    ).status_code == 422
    assert (await cliente.get(f"{RUTA}/kardex", headers=admin)).json() == []

    alta = await cliente.post(
        f"{RUTA}/ajustes",
        headers=admin,
        json={
            "id_producto": producto["id"],
            "tipo": "ENTRADA",
            "cantidad": "4",
            "motivo": "Conteo físico",
            "fecha_caducidad": caducidad(producto, 20)["fecha_caducidad"],
        },
    )
    assert alta.status_code == 201, alta.text
    filtrado = await cliente.get(
        f"{RUTA}/kardex",
        headers=admin,
        params={
            "id_producto": producto["id"],
            "tipo": "AJUSTE",
            "desde": "2020-01-01",
            "hasta": str(HOY + timedelta(days=2)),
        },
    )
    assert filtrado.status_code == 200
    assert len(filtrado.json()) == 1
    assert (
        await cliente.get(
            f"{RUTA}/kardex",
            headers=admin,
            params={"id_producto": producto["id"], "tipo": "SALIDA"},
        )
    ).json() == []


async def test_ramas_de_error_y_datos_inconsistentes(
    cliente, admin, motor, producto, monkeypatch
):
    """Cubre las guardas que solo aparecen ante carreras o datos corruptos."""
    ruta = f"{RUTA}/recepciones"
    proveedor = await crear_proveedor(cliente, admin)

    compra_carrera = await crear_compra(
        cliente, admin, proveedor["id"], producto, "1", "F-CARRERA"
    )

    def falla_integridad(*args, **kwargs):
        raise IntegrityError("INSERT", {}, Exception("carrera"))

    with monkeypatch.context() as contexto:
        contexto.setattr(
            inventario_service, "_ingresar_linea", falla_integridad
        )
        carrera = await cliente.post(
            ruta,
            headers=admin,
            json={
                "id_compra": compra_carrera["id"],
                "caducidades": [caducidad(producto, 10)],
            },
        )
        assert carrera.status_code == 409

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

    with Session(motor) as sesion, sesion.begin(), pytest.raises(Conflicto):
        inventario_service._marcar_recibido(sesion, "PEDIDO", 99999)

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
        devueltos = inventario_service._devolver_a_lotes(
            sesion, producto_orm, Decimal(1), falso
        )
        assert len(devueltos) == 1
        vacio = SimpleNamespace(detalle_lotes=[])
        generico = inventario_service._devolver_a_lotes(
            sesion, producto_orm, Decimal(1), vacio
        )
        assert generico[0][1] == Decimal(1)

    maximo = await crear_producto(
        cliente, admin, producto, "P-LOTE-MAX", "Máximo", perecedero=False
    )
    assert (
        await cliente.post(
            f"{RUTA}/ajustes",
            headers=admin,
            json={
                "id_producto": maximo["id"],
                "tipo": "ENTRADA",
                "cantidad": "999999999.999",
                "motivo": "Conteo físico",
                "codigo_lote": "MAX",
            },
        )
    ).status_code == 201
    lote_max = next(
        lote
        for lote in (
            await cliente.get(
                f"{RUTA}/lotes",
                headers=admin,
                params={"id_producto": maximo["id"]},
            )
        ).json()
        if lote["codigo_lote"] == "MAX"
    )
    with Session(motor) as sesion, sesion.begin():
        usuario = sesion.scalar(
            select(Usuario).where(Usuario.correo == "admin@example.org")
        )
        inventario_service.consumir(
            sesion, maximo["id"], Decimal("999999999.999"), usuario
        )
    with Session(motor) as sesion, sesion.begin():
        usuario = sesion.scalar(
            select(Usuario).where(Usuario.correo == "admin@example.org")
        )
        inventario_service.reintegrar(
            sesion,
            maximo["id"],
            Decimal(1),
            usuario,
            id_lote=lote_max["id"],
        )
    lotes_maximos = (
        await cliente.get(
            f"{RUTA}/lotes",
            headers=admin,
            params={"id_producto": maximo["id"], "solo_disponibles": False},
        )
    ).json()
    assert Decimal(lotes_maximos[0]["cantidad_inicial"]) == Decimal(
        "999999999.999"
    )
    assert Decimal(lotes_maximos[0]["cantidad_disponible"]) == 1

    with monkeypatch.context() as contexto:
        contexto.setattr(
            inventario_service.lote_repository, "guardar", falla_integridad
        )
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

    con_codigo = await crear_producto(
        cliente, admin, producto, "P-COD-ERROR", "Código", perecedero=False
    )

    def falla_flush(*args, **kwargs):
        raise IntegrityError("INSERT", {}, Exception("carrera código"))

    with Session(motor) as sesion:
        usuario = sesion.scalar(
            select(Usuario).where(Usuario.correo == "admin@example.org")
        )
        monkeypatch.setattr(sesion, "flush", falla_flush)
        with pytest.raises(Conflicto):
            inventario_service.asignar_codigo_barras(
                sesion, con_codigo["id"], CodigoBarrasEntrada(), usuario
            )

    con_etiqueta = await crear_producto(
        cliente, admin, producto, "P-ETIQUETA-ERROR", "Etiqueta", perecedero=False
    )
    with Session(motor) as sesion:
        usuario = sesion.scalar(
            select(Usuario).where(Usuario.correo == "admin@example.org")
        )
        monkeypatch.setattr(sesion, "flush", falla_flush)
        with pytest.raises(Conflicto):
            inventario_service.etiquetas(
                sesion,
                EtiquetaEntrada(id_productos=[con_etiqueta["id"]]),
                usuario,
            )
