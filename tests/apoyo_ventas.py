"""Funciones de apoyo compartidas por las pruebas de Ventas."""

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.inventario import LoteCaducidad
from app.models.producto import Producto

RUTA = "/api/ventas"


async def abrir_turno(cliente, cajero, monto: str = "50.00") -> dict:
    respuesta = await cliente.post("/api/caja/turnos", headers=cajero, json={"monto_inicial": monto})
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()


def poner_stock(motor, id_producto: int, cantidad) -> None:
    """Carga stock de prueba junto con el lote que lo respalda."""
    cantidad = Decimal(cantidad)
    codigo = f"VENTA-TEST-{id_producto}"
    with Session(motor) as sesion:
        producto = sesion.get(Producto, id_producto)
        producto.stock_actual = cantidad
        lote = sesion.scalar(
            select(LoteCaducidad).where(
                LoteCaducidad.id_producto == id_producto,
                LoteCaducidad.codigo_lote == codigo,
            )
        )
        if lote is None:
            lote = LoteCaducidad(
                id_producto=id_producto,
                codigo_lote=codigo,
                cantidad_inicial=cantidad,
                cantidad_disponible=cantidad,
                costo_unitario=producto.costo_unitario,
            )
            sesion.add(lote)
        else:
            lote.cantidad_inicial = cantidad
            lote.cantidad_disponible = cantidad
        sesion.commit()


def stock(motor, id_producto: int) -> Decimal:
    with Session(motor) as sesion:
        return sesion.get(Producto, id_producto).stock_actual


async def crear_producto(cliente, admin, codigo: str, precio: str, tarifa: str = "0", nombre: str | None = None):
    categorias = (await cliente.get("/api/categorias", headers=admin)).json()
    id_categoria = categorias[0]["id"] if categorias else (
        await cliente.post("/api/categorias", headers=admin, json={"nombre": "General"})).json()["id"]
    respuesta = await cliente.post("/api/productos", headers=admin, json={
        "codigo_interno": codigo, "nombre": nombre or f"Producto {codigo}", "id_categoria": id_categoria,
        "precio_venta": precio, "costo_unitario": "1.00", "unidad_medida": "unidad", "tarifa_iva": tarifa,
    })
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()


def venta(id_origen: str, detalles, medio="EFECTIVO", recibido="20.00", **extra):
    datos = {"id_origen": id_origen, "id_turno": 1, "medio_pago": medio,
             "detalles": [{"id_producto": i, "cantidad": c} for i, c in detalles], **extra}
    if recibido is not None:
        datos["monto_recibido"] = recibido
    return datos
