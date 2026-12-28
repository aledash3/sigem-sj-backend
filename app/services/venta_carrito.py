"""Agrupación de líneas, consulta de productos y cotización del carrito."""

from collections import defaultdict
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models.producto import Producto
from app.repositories import producto_repository
from app.schemas.venta_schema import (
    CarritoEntrada,
    CotizacionRespuesta,
    LineaEntrada,
)
from app.services import promocion_service
from app.services import venta_integraciones as integraciones
from app.services.errores import ErrorNegocio, NoEncontrado
from app.services.venta_calculo import (
    CERO,
    LineaCalculada,
    calcular_linea,
    totalizar,
)


def _agrupar(detalles: list[LineaEntrada]) -> dict[int, Decimal]:
    """Suma las líneas repetidas del mismo producto conservando el orden del carrito."""
    cantidades: dict[int, Decimal] = defaultdict(Decimal)
    for linea in detalles:
        cantidades[linea.id_producto] += linea.cantidad
    return dict(cantidades)


def _cargar_productos(sesion: Session, ids: list[int], bloquear: bool) -> dict[int, Producto]:
    if bloquear:
        productos = integraciones.bloquear_productos(sesion, ids)
    else:
        productos = producto_repository.buscar_por_ids(sesion, ids)
    for id_producto in ids:
        producto = productos.get(id_producto)
        if producto is None:
            raise NoEncontrado(f"El producto {id_producto} no existe.")
        if not producto.activo:
            raise ErrorNegocio(
                f"El producto {producto.nombre} está desactivado y no se puede vender."
            )
    return productos


def _calcular(
    sesion: Session, cantidades: dict[int, Decimal], bloquear: bool
) -> tuple[dict[int, Producto], list[LineaCalculada]]:
    productos = _cargar_productos(sesion, list(cantidades), bloquear)
    promociones = promocion_service.mejor_descuento(sesion, productos, cantidades)
    lineas = []
    for id_producto, cantidad in cantidades.items():
        producto = productos[id_producto]
        promocion = promociones.get(id_producto)
        lineas.append(
            calcular_linea(
                id_producto=id_producto,
                nombre_producto=producto.nombre,
                cantidad=cantidad,
                precio_unitario=Decimal(producto.precio_venta),
                costo_unitario=Decimal(producto.costo_unitario),
                tarifa_iva=Decimal(producto.tarifa_iva),
                porcentaje_descuento=Decimal(promocion.porcentaje) if promocion else CERO,
                id_promocion=promocion.id if promocion else None,
            )
        )
    return productos, lineas


def cotizar(sesion: Session, carrito: CarritoEntrada) -> CotizacionRespuesta:
    """RF-VEN-02 a 05: recalcula el carrito sin guardar nada ni reservar stock."""
    _, lineas = _calcular(sesion, _agrupar(carrito.detalles), bloquear=False)
    totales = totalizar(lineas)
    return CotizacionRespuesta(detalles=[l.__dict__ for l in lineas], **totales.__dict__)
