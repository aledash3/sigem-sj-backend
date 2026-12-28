"""Descuento FEFO y registro de movimientos en la transacción del llamador."""

from datetime import date
from decimal import Decimal, InvalidOperation

from sqlalchemy.orm import Session

from app.models.inventario import LoteCaducidad, MovimientoInventario
from app.models.producto import Producto
from app.models.usuario import Usuario
from app.repositories import (
    lote_repository,
    movimiento_repository,
    producto_repository,
)
from app.services.errores import Conflicto, ErrorNegocio, NoEncontrado

LIMITE_CANTIDAD = Decimal("999999999.999")


def validar_caducidad(producto: Producto, fecha: date | None, hoy: date) -> None:
    if producto.es_perecible and fecha is None:
        raise ErrorNegocio(
            f"{producto.nombre}: la fecha de caducidad es obligatoria para un producto perecedero."
        )
    if fecha is not None and fecha < hoy:
        raise ErrorNegocio(f"{producto.nombre}: la fecha de caducidad no puede estar en el pasado.")


def _producto(sesion: Session, id_producto: int) -> Producto:
    producto = producto_repository.buscar_por_id_bloqueado(sesion, id_producto)
    if producto is None:
        raise NoEncontrado("El producto no existe.")
    return producto


def _movimiento(
    sesion: Session,
    producto: Producto,
    actor: Usuario,
    tipo: str,
    cantidad: Decimal,
    saldo: Decimal,
    motivo: str | None = None,
    referencia: str | None = None,
    id_lote: int | None = None,
    usados: list[tuple[LoteCaducidad, Decimal]] | None = None,
) -> MovimientoInventario:
    movimiento = MovimientoInventario(
        id_producto=producto.id,
        id_usuario=actor.id,
        id_lote=id_lote,
        tipo=tipo,
        cantidad=cantidad,
        saldo=saldo,
        motivo=motivo,
        referencia=referencia,
        detalle_lotes=(
            [{"id_lote": lote.id, "cantidad": str(cantidad_lote)} for lote, cantidad_lote in usados]
            if usados
            else None
        ),
    )
    movimiento_repository.guardar(sesion, movimiento)
    return movimiento


def _descontar_lotes(
    sesion: Session, id_producto: int, cantidad: Decimal
) -> list[tuple[LoteCaducidad, Decimal]]:
    """Consume los lotes que vencen antes y devuelve cuánto salió de cada uno."""
    restante = cantidad
    usados: list[tuple[LoteCaducidad, Decimal]] = []
    for lote in lote_repository.disponibles_fefo(sesion, id_producto):
        if restante <= 0:
            break
        usado = min(lote.cantidad_disponible, restante)
        lote.cantidad_disponible -= usado
        restante -= usado
        usados.append((lote, usado))
    return usados


def _lote_unico(usados: list[tuple[LoteCaducidad, Decimal]]) -> int | None:
    return usados[0][0].id if len(usados) == 1 else None


def descontar_stock(sesion: Session, producto: Producto, cantidad: Decimal):
    if producto.stock_actual < cantidad:
        raise Conflicto(
            f"{producto.nombre}: stock insuficiente "
            f"({producto.stock_actual} disponible, {cantidad} solicitado)."
        )
    usados = _descontar_lotes(sesion, producto.id, cantidad)
    producto.stock_actual -= cantidad
    return usados


def consumir(
    sesion: Session,
    id_producto: int,
    cantidad: Decimal,
    actor: Usuario,
    referencia: str | None = None,
) -> MovimientoInventario:
    """Contrato para Ventas: descuenta lotes FEFO dentro de la transacción de la venta."""
    if cantidad <= 0:
        raise ErrorNegocio("La cantidad de salida debe ser mayor que cero.")
    producto = _producto(sesion, id_producto)
    usados = descontar_stock(sesion, producto, cantidad)
    return _movimiento(
        sesion,
        producto,
        actor,
        "SALIDA",
        -cantidad,
        producto.stock_actual,
        referencia=referencia,
        id_lote=_lote_unico(usados),
        usados=usados,
    )


def leer_detalle_lote(item: object) -> tuple[int, Decimal] | None:
    """Ignora datos históricos incompletos, no finitos o con identificadores ambiguos."""
    if not isinstance(item, dict):
        return None
    try:
        original = item["id_lote"]
        identificador = int(original)
        cantidad = Decimal(str(item["cantidad"]))
    except (KeyError, TypeError, ValueError, InvalidOperation, OverflowError):
        return None
    if identificador <= 0 or str(original).strip() != str(identificador):
        return None
    if not cantidad.is_finite() or cantidad <= 0:
        return None
    return identificador, cantidad


def buscar_salida(
    sesion: Session, id_producto: int, id_movimiento: int | None, referencia: str | None
) -> MovimientoInventario | None:
    movimiento = None
    if id_movimiento is not None:
        movimiento = movimiento_repository.buscar_por_id(sesion, id_movimiento)
        if movimiento is None:
            raise NoEncontrado("El movimiento de salida no existe.")
    elif referencia is not None:
        movimiento = movimiento_repository.salida_por_referencia(sesion, id_producto, referencia)
    if movimiento is not None and (
        movimiento.id_producto != id_producto or movimiento.tipo != "SALIDA"
    ):
        raise NoEncontrado("El movimiento de salida no corresponde al producto.")
    return movimiento
