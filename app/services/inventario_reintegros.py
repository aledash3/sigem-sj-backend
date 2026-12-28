"""Devoluciones parciales y reintegros a los lotes de origen."""

from datetime import date
from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.inventario import LoteCaducidad, MovimientoInventario
from app.models.producto import Producto
from app.models.usuario import Usuario
from app.models.venta import ahora_ecuador
from app.repositories import (
    lote_repository,
    movimiento_repository,
)
from app.services.errores import Conflicto, ErrorNegocio, NoEncontrado
from app.services.inventario_movimientos import (
    LIMITE_CANTIDAD,
    _lote_unico,
    _movimiento,
    _producto,
    buscar_salida,
    leer_detalle_lote,
)


def _lote_generico(
    sesion: Session, producto: Producto, cantidad: Decimal, fecha: date | None = None
) -> LoteCaducidad:
    if cantidad > LIMITE_CANTIDAD:
        raise ErrorNegocio("La cantidad supera el máximo permitido.")
    codigo = f"REINTEGRO-{producto.id}"
    lote = lote_repository.buscar_por_codigo(sesion, producto.id, codigo)
    if lote is None:
        lote = LoteCaducidad(
            id_producto=producto.id,
            codigo_lote=codigo,
            cantidad_inicial=cantidad,
            cantidad_disponible=cantidad,
            costo_unitario=producto.costo_unitario,
            fecha_ingreso=fecha or ahora_ecuador().date(),
            fecha_caducidad=None,
        )
        try:
            lote_repository.guardar(sesion, lote)
        except IntegrityError as error:
            raise Conflicto("No se pudo crear el lote de reintegro por una colisión.") from error
    else:
        if (
            lote.cantidad_inicial + cantidad > LIMITE_CANTIDAD
            or lote.cantidad_disponible + cantidad > LIMITE_CANTIDAD
        ):
            raise ErrorNegocio("El lote genérico supera el máximo permitido.")
        lote.cantidad_inicial += cantidad
        lote.cantidad_disponible += cantidad
    return lote


def _devolver_a_lotes(
    sesion: Session,
    producto: Producto,
    cantidad: Decimal,
    movimiento: MovimientoInventario,
    fecha: date | None = None,
) -> list[tuple[LoteCaducidad, Decimal]]:
    """Devuelve a cada lote original lo que salió de él, conservando su caducidad."""
    restante = cantidad
    devueltos: list[tuple[LoteCaducidad, Decimal]] = []
    detalle = movimiento.detalle_lotes
    if not isinstance(detalle, list):
        detalle = []
    for item in detalle:
        if restante <= 0:
            break
        origen = leer_detalle_lote(item)
        if origen is None:
            continue
        id_lote, cantidad_origen = origen
        lote = lote_repository.buscar_por_id(sesion, id_lote, bloquear=True)
        if lote is None or lote.id_producto != producto.id:
            continue
        devolver = min(cantidad_origen, restante)
        if lote.cantidad_disponible + devolver > lote.cantidad_inicial:
            continue
        lote.cantidad_disponible += devolver
        restante -= devolver
        devueltos.append((lote, devolver))
    if restante > 0:
        devueltos.append((_lote_generico(sesion, producto, restante, fecha), restante))
    return devueltos


def reintegrar(
    sesion: Session,
    id_producto: int,
    cantidad: Decimal,
    actor: Usuario,
    fecha: date,
    referencia: str | None = None,
    id_lote: int | None = None,
    id_movimiento: int | None = None,
) -> MovimientoInventario:
    """Contrato para Ventas al anular: devuelve cada cantidad a su lote de origen."""
    if cantidad <= 0:
        raise ErrorNegocio("La cantidad de reintegro debe ser mayor que cero.")
    producto = _producto(sesion, id_producto)
    if producto.stock_actual + cantidad > LIMITE_CANTIDAD:
        raise ErrorNegocio(f"{producto.nombre}: el stock supera el máximo permitido.")
    if id_lote is not None:
        lote = lote_repository.buscar_por_id(sesion, id_lote, bloquear=True)
        if lote is None or lote.id_producto != id_producto:
            raise NoEncontrado("El lote no existe para ese producto.")
        if lote.cantidad_disponible + cantidad > lote.cantidad_inicial:
            raise ErrorNegocio("La cantidad reintegrada supera la cantidad consumida del lote.")
        lote.cantidad_disponible += cantidad
        devueltos = [(lote, cantidad)]
    else:
        movimiento = buscar_salida(sesion, id_producto, id_movimiento, referencia)
        if movimiento is not None:
            if referencia is None:
                referencia = movimiento.referencia
            ya_devuelto = (
                movimiento_repository.total_reintegrado(sesion, id_producto, referencia)
                if referencia is not None
                else Decimal(0)
            )
            if ya_devuelto + cantidad > abs(movimiento.cantidad):
                raise ErrorNegocio(
                    "La cantidad de reintegro supera lo que queda de la salida original."
                )
            devueltos = _devolver_a_lotes(sesion, producto, cantidad, movimiento, fecha)
        else:
            devueltos = [(_lote_generico(sesion, producto, cantidad, fecha), cantidad)]
    producto.stock_actual += cantidad
    return _movimiento(
        sesion,
        producto,
        actor,
        "REINTEGRO",
        cantidad,
        producto.stock_actual,
        referencia=referencia,
        id_lote=_lote_unico(devueltos),
        usados=devueltos,
    )
