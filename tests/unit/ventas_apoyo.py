"""Datos de apoyo compartidos por las pruebas unitarias de Ventas (#4)."""

from decimal import Decimal
from types import SimpleNamespace

from app.schemas.venta_schema import VentaEntrada

SERVICIO = "app.services.venta_service"
CARRITO = "app.services.venta_carrito"
COMPRADOR = {"identificacion": "1710034065", "razon_social": "Ana Pérez", "correo": "ana@example.org"}


def un_producto(id_producto=1, nombre="Queso", precio="6.70", tarifa="15", activo=True, categoria=3):
    return SimpleNamespace(id=id_producto, nombre=nombre, precio_venta=Decimal(precio),
                           costo_unitario=Decimal("4.00"), tarifa_iva=Decimal(tarifa),
                           activo=activo, id_categoria=categoria)


def un_cajero(id_usuario=2):
    return SimpleNamespace(id=id_usuario, rol=SimpleNamespace(nombre="CAJERO"))


def una_entrada(**cambios) -> VentaEntrada:
    datos = {"id_origen": "caja01-0001", "id_turno": 1, "medio_pago": "EFECTIVO",
             "monto_recibido": "20.00", "detalles": [{"id_producto": 1, "cantidad": 2}]}
    datos.update(cambios)
    return VentaEntrada(**datos)


def una_venta_guardada(**cambios):
    """Venta ya registrada, como la devolvería el repositorio."""
    datos = {"id": 7, "id_turno": 1, "medio_pago": "EFECTIVO", "id_cliente": None, "referencia_pago": None,
             "tipo_comprobante": "TICKET", "monto_recibido": Decimal("20.00"), "comprobante": None,
             "detalles": [SimpleNamespace(id_producto=1, cantidad=Decimal("2.000"))]}
    datos.update(cambios)
    return SimpleNamespace(**datos)
