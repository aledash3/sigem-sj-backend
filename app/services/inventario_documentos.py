"""Validación y bloqueo de pedidos y facturas que respaldan una recepción."""

from decimal import Decimal

from sqlalchemy.orm import Session

from app.repositories import (
    compra_repository,
    pedido_repository,
)
from app.services.errores import Conflicto, NoEncontrado


def _recepcion_de_compra(
    sesion: Session, id_compra: int
) -> tuple[str, int, list[tuple[int, Decimal, Decimal]]]:
    # Todas las recepciones asociadas bloquean primero el pedido y después sus
    # facturas. Así nunca se forma el ciclo pedido -> factura / factura -> pedido.
    id_pedido = compra_repository.buscar_id_pedido(sesion, id_compra)
    pedido = None
    compras_pedido = []
    if id_pedido is not None:
        pedido = pedido_repository.buscar_por_id(sesion, id_pedido, bloquear=True)
        if pedido is None:
            raise NoEncontrado("El pedido asociado a la factura no existe.")
        compras_pedido = compra_repository.listar_por_pedido(sesion, pedido.id, bloquear=True)
        compra = next((item for item in compras_pedido if item.id == id_compra), None)
    else:
        compra = compra_repository.buscar_por_id(sesion, id_compra, bloquear=True)

    if compra is None:
        raise NoEncontrado("La factura de compra no existe.")
    if compra.id_pedido != id_pedido:
        raise Conflicto("La asociación entre pedido y factura cambió durante la recepción.")
    if compra.estado_recepcion != "PENDIENTE":
        raise Conflicto("La factura de compra ya fue recibida.")
    if compra.id_pedido is not None:
        if pedido.estado == "CANCELADO":
            raise Conflicto("El pedido de esta factura está cancelado.")
        if pedido.estado_recepcion == "RECIBIDA":
            raise Conflicto("El pedido de esta factura ya fue recibido.")
        if len(compras_pedido) != 1 or compras_pedido[0].id != compra.id:
            raise Conflicto(
                "El pedido tiene facturas asociadas inconsistentes; no se puede recibir."
            )
        _validar_detalles_pedido_compra(pedido, compra)
    return (
        "COMPRA",
        compra.id,
        [
            (detalle.id_producto, detalle.cantidad, detalle.costo_unitario)
            for detalle in compra.detalles
        ],
    )


def _recepcion_de_pedido(
    sesion: Session, id_pedido: int
) -> tuple[str, int, list[tuple[int, Decimal, Decimal]]]:
    pedido = pedido_repository.buscar_por_id(sesion, id_pedido, bloquear=True)
    if pedido is None:
        raise NoEncontrado("El pedido no existe.")
    if pedido.estado == "CANCELADO":
        raise Conflicto("No se puede recibir un pedido cancelado.")
    if pedido.estado_recepcion != "PENDIENTE":
        raise Conflicto("El pedido ya fue recibido.")
    compras_pedido = compra_repository.listar_por_pedido(sesion, pedido.id, bloquear=True)
    if len(compras_pedido) > 1:
        raise Conflicto("El pedido tiene más de una factura asociada y no se puede recibir.")
    if compras_pedido:
        compra = compras_pedido[0]
        _validar_detalles_pedido_compra(pedido, compra)
        return (
            "PEDIDO",
            pedido.id,
            [
                (detalle.id_producto, detalle.cantidad, detalle.costo_unitario)
                for detalle in compra.detalles
            ],
        )
    return (
        "PEDIDO",
        pedido.id,
        [
            (detalle.id_producto, detalle.cantidad, detalle.costo_unitario)
            for detalle in pedido.detalles
        ],
    )


def _validar_detalles_pedido_compra(pedido, compra) -> None:
    cantidades_pedido = {
        detalle.id_producto: Decimal(detalle.cantidad) for detalle in pedido.detalles
    }
    cantidades_compra = {
        detalle.id_producto: Decimal(detalle.cantidad) for detalle in compra.detalles
    }
    if cantidades_compra != cantidades_pedido:
        raise Conflicto("Los productos y cantidades de la factura deben coincidir con el pedido.")
