from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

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


async def crear_pedido(cliente, headers, id_proveedor: int, producto: dict, cantidad: str) -> dict:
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
