"""Datos de prueba reutilizables para compras."""

from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace

from sqlalchemy.exc import IntegrityError

from app.schemas.proveedor_schema import CompraEntrada

COMPRAS = "app.services.compra_service.compra_repository"
PEDIDOS = "app.services.compra_service.pedido_repository"
PRODUCTOS = "app.services.compra_service.producto_repository"
PROVEEDOR = "app.services.compra_service.proveedor_service"
BITACORA = "app.services.compra_service.bitacora_service"
ACTOR = SimpleNamespace(id=5)
MOMENTO = datetime(2026, 12, 27, 15, 0, tzinfo=UTC)


def integrity(mensaje: str = "uq_compra_numero") -> IntegrityError:
    return IntegrityError("INSERT", {}, Exception(mensaje))


def producto(id_producto: int = 1, tarifa_iva: str = "15") -> SimpleNamespace:
    return SimpleNamespace(id=id_producto, tarifa_iva=Decimal(tarifa_iva))


def buscar_producto(tarifa_iva: str = "15"):
    return lambda _sesion, id_producto: producto(id_producto, tarifa_iva)


def detalle(
    id_producto: int = 1, cantidad: str = "2", costo: str = "0.80"
) -> SimpleNamespace:
    return SimpleNamespace(
        id_producto=id_producto,
        cantidad=Decimal(cantidad),
        costo_unitario=Decimal(costo),
    )


def por_id(catalogo: dict[int, SimpleNamespace]):
    return lambda _sesion, id_producto: catalogo.get(id_producto)


def entrada(**cambios) -> CompraEntrada:
    datos = {
        "id_proveedor": 1,
        "numero": "001-001-000000123",
        "fecha_compra": date(2026, 12, 10),
        "detalles": [
            {"id_producto": 1, "cantidad": "2", "costo_unitario": "0.80"},
            {"id_producto": 2, "cantidad": "3", "costo_unitario": "1.00"},
        ],
    }
    return CompraEntrada(**(datos | cambios))


def pedido(
    id_proveedor: int = 1,
    estado: str = "PENDIENTE",
    estado_recepcion: str = "PENDIENTE",
    detalles: list[SimpleNamespace] | None = None,
) -> SimpleNamespace:
    if detalles is None:
        detalles = [detalle(1, "2", "0.80"), detalle(2, "3", "1.00")]
    return SimpleNamespace(
        id=20,
        id_proveedor=id_proveedor,
        estado=estado,
        estado_recepcion=estado_recepcion,
        detalles=detalles,
    )


def compra(estado_pago: str = "PENDIENTE") -> SimpleNamespace:
    return SimpleNamespace(id=9, estado_pago=estado_pago, fecha_pago=None)
