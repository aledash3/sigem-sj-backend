"""Ajustes autorizados con movimiento de stock y su registro en bitácora."""

from datetime import date
from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import transaccion
from app.models.inventario import LoteCaducidad, MovimientoInventario
from app.models.producto import Producto
from app.models.usuario import Usuario
from app.repositories import (
    lote_repository,
)
from app.schemas.inventario_schema import (
    AjusteEntrada,
)
from app.services import bitacora_service
from app.services.errores import Conflicto, ErrorNegocio
from app.services.inventario_movimientos import (
    LIMITE_CANTIDAD,
    _lote_unico,
    _movimiento,
    _producto,
    descontar_stock,
    validar_caducidad,
)


def _entrada_por_ajuste(
    sesion: Session, producto: Producto, datos: AjusteEntrada, hoy: date
) -> int:
    validar_caducidad(producto, datos.fecha_caducidad, hoy)
    if producto.stock_actual + datos.cantidad > LIMITE_CANTIDAD:
        raise ErrorNegocio(f"{producto.nombre}: el stock supera el máximo permitido.")
    if (
        datos.codigo_lote is not None
        and lote_repository.buscar_por_codigo(sesion, producto.id, datos.codigo_lote) is not None
    ):
        raise Conflicto("Ya existe un lote con ese código.")
    lote = LoteCaducidad(
        id_producto=producto.id,
        codigo_lote=datos.codigo_lote,
        cantidad_inicial=datos.cantidad,
        cantidad_disponible=datos.cantidad,
        costo_unitario=producto.costo_unitario,
        fecha_ingreso=hoy,
        fecha_caducidad=datos.fecha_caducidad,
    )
    lote_repository.guardar(sesion, lote)
    producto.stock_actual += datos.cantidad
    return lote.id


def ajustar(
    sesion: Session, datos: AjusteEntrada, actor: Usuario, hoy: date
) -> tuple[MovimientoInventario, Decimal]:
    """RF-INV-04: entrada o salida autorizada, con motivo y registro en el kardex."""
    if datos.cantidad <= 0:
        raise ErrorNegocio("La cantidad del ajuste debe ser mayor que cero.")
    try:
        with transaccion(sesion):
            producto = _producto(sesion, datos.id_producto)
            if not producto.activo:
                raise Conflicto("No se puede ajustar un producto inactivo.")
            if datos.tipo == "ENTRADA":
                id_lote = _entrada_por_ajuste(sesion, producto, datos, hoy)
                usados = None
                cantidad = datos.cantidad
            else:
                cantidad = -datos.cantidad
                usados = descontar_stock(sesion, producto, datos.cantidad)
                id_lote = _lote_unico(usados)
            movimiento = _movimiento(
                sesion,
                producto,
                actor,
                "AJUSTE",
                cantidad,
                producto.stock_actual,
                motivo=datos.motivo,
                referencia="AJUSTE",
                id_lote=id_lote,
                usados=usados,
            )
            bitacora_service.registrar(
                sesion,
                actor.id,
                "inventario",
                "AJUSTE",
                None,
                {
                    "id_producto": producto.id,
                    "tipo": datos.tipo,
                    "cantidad": str(datos.cantidad),
                    "motivo": datos.motivo,
                },
            )
    except IntegrityError as error:
        raise Conflicto("Ya existe un lote con ese código.") from error
    sesion.refresh(movimiento)
    stock = producto.stock_actual
    return movimiento, stock
