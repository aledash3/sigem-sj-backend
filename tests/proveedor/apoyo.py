PROVEEDORES = "/api/proveedores"
PEDIDOS = "/api/pedidos"
COMPRAS = "/api/compras"

PROVEEDOR = {
    "ruc": "1790000000001",
    "razon_social": "Distribuidora Andina",
    "telefono": "0990000000",
    "correo": "ventas@example.org",
    "plazo_pago_dias": 30,
}


async def crear_proveedor(cliente, encabezado, **cambios):
    respuesta = await cliente.post(PROVEEDORES, headers=encabezado, json=PROVEEDOR | cambios)
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()


async def crear_producto(cliente, admin, codigo: str, nombre: str) -> dict:
    respuesta = await cliente.post(
        "/api/productos",
        headers=admin,
        json={
            "codigo_interno": codigo,
            "nombre": nombre,
            "id_categoria": 1,
            "costo_unitario": "1.00",
            "precio_venta": "2.00",
            "unidad_medida": "unidad",
        },
    )
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()


def detalle(producto: dict, cantidad: str, costo: str) -> dict:
    return {
        "id_producto": producto["id"],
        "cantidad": cantidad,
        "costo_unitario": costo,
    }
