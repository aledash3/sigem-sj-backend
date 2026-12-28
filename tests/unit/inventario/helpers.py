"""Datos de prueba reutilizables para inventario."""

from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from sqlalchemy.exc import IntegrityError

from app.services import inventario_service

LOTE = "app.services.inventario_service.lote_repository"
MOV = "app.services.inventario_service.movimiento_repository"
PROD = "app.services.inventario_service.producto_repository"
COMPRA = "app.services.inventario_service.compra_repository"
PEDIDO = "app.services.inventario_service.pedido_repository"
BITACORA = "app.services.inventario_service.bitacora_service"
PARAM = "app.services.inventario_service.parametro_service"
HOY = date(2026, 12, 27)
ACTOR = SimpleNamespace(id=5, nombre_completo="Bodega")
LIMITE = inventario_service.LIMITE_CANTIDAD


def integrity(mensaje: str = "duplicado") -> IntegrityError:
    return IntegrityError("INSERT", {}, Exception(mensaje))


def asignar_id_lote(id_lote: int):
    def guardar(_sesion, lote):
        lote.id = id_lote

    return guardar


def por_id(catalogo: dict[int, SimpleNamespace]):
    return lambda _sesion, id_elemento, *args, **kwargs: catalogo.get(id_elemento)


def producto(
    id_producto: int = 1,
    *,
    nombre: str = "Leche",
    codigo_interno: str = "P01",
    codigo_barras: str | None = None,
    activo: bool = True,
    es_perecible: bool = False,
    stock_actual: str | Decimal = "0",
    stock_minimo: str | Decimal = "5",
    costo_unitario: str | Decimal = "0.80",
    precio_venta: str | Decimal = "1.10",
) -> SimpleNamespace:
    return SimpleNamespace(
        id=id_producto,
        nombre=nombre,
        codigo_interno=codigo_interno,
        codigo_barras=codigo_barras,
        activo=activo,
        es_perecible=es_perecible,
        stock_actual=Decimal(stock_actual),
        stock_minimo=Decimal(stock_minimo),
        costo_unitario=Decimal(costo_unitario),
        precio_venta=Decimal(precio_venta),
    )


def lote(
    id_lote: int = 1,
    id_producto: int = 1,
    *,
    disponible: str | Decimal = "5",
    inicial: str | Decimal = "10",
    codigo: str | None = "L-1",
    fecha_caducidad: date | None = None,
    costo: str | Decimal = "0.80",
    producto: SimpleNamespace | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        id=id_lote,
        id_producto=id_producto,
        cantidad_disponible=Decimal(disponible),
        cantidad_inicial=Decimal(inicial),
        codigo_lote=codigo,
        fecha_caducidad=fecha_caducidad,
        costo_unitario=Decimal(costo),
        fecha_ingreso=HOY,
        producto=producto,
    )


def detalle(id_producto: int = 1, cantidad: str = "5", costo: str = "0.80") -> SimpleNamespace:
    return SimpleNamespace(
        id_producto=id_producto,
        cantidad=Decimal(cantidad),
        costo_unitario=Decimal(costo),
    )


def compra(
    id_compra: int = 10,
    *,
    id_pedido: int | None = None,
    estado_recepcion: str = "PENDIENTE",
    detalles: list[SimpleNamespace] | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        id=id_compra,
        id_pedido=id_pedido,
        estado_recepcion=estado_recepcion,
        detalles=detalles if detalles is not None else [detalle(1, "5")],
    )


def pedido(
    id_pedido: int = 20,
    *,
    estado: str = "PENDIENTE",
    estado_recepcion: str = "PENDIENTE",
    detalles: list[SimpleNamespace] | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        id=id_pedido,
        estado=estado,
        estado_recepcion=estado_recepcion,
        detalles=detalles if detalles is not None else [detalle(1, "5")],
    )


def movimiento(
    id_movimiento: int = 50,
    id_producto: int = 1,
    tipo: str = "SALIDA",
    cantidad: str = "-5",
    referencia: str | None = "VENTA-50",
    detalle_lotes: object = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        id=id_movimiento,
        id_producto=id_producto,
        tipo=tipo,
        cantidad=Decimal(cantidad),
        referencia=referencia,
        detalle_lotes=detalle_lotes,
    )
