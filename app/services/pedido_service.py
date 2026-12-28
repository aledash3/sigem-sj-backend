from datetime import date
from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import transaccion
from app.models.proveedor import DetallePedidoProveedor, PedidoProveedor
from app.models.usuario import Usuario
from app.repositories import pedido_repository, producto_repository
from app.schemas.proveedor_schema import PedidoEntrada, PedidoEstadoEntrada
from app.services import bitacora_service, proveedor_service
from app.services.errores import Conflicto, ErrorNegocio, NoEncontrado


def _validar_productos(sesion: Session, detalles) -> None:
    for detalle in detalles:
        if detalle.cantidad <= 0 or detalle.costo_unitario < 0:
            raise ErrorNegocio(
                "La cantidad debe ser mayor que cero y el costo no puede ser negativo."
            )
        if producto_repository.buscar_por_id(sesion, detalle.id_producto) is None:
            raise NoEncontrado(f"El producto {detalle.id_producto} no existe.")


def obtener(sesion: Session, id_pedido: int) -> PedidoProveedor:
    pedido = pedido_repository.buscar_por_id(sesion, id_pedido)
    if pedido is None:
        raise NoEncontrado("El pedido no existe.")
    return pedido


def buscar(
    sesion: Session,
    id_proveedor: int | None,
    desde: date | None,
    hasta: date | None,
    estado: str | None,
) -> list[PedidoProveedor]:
    if desde is not None and hasta is not None and desde > hasta:
        raise ErrorNegocio("La fecha inicial debe ser anterior o igual a la final.")
    return pedido_repository.buscar(sesion, id_proveedor, desde, hasta, estado)


def registrar(
    sesion: Session, datos: PedidoEntrada, actor: Usuario
) -> PedidoProveedor:
    """RF-PROV-03: el pedido nace pendiente y solo registra la intención de compra."""
    try:
        with transaccion(sesion):
            proveedor_service.obtener_activo(sesion, datos.id_proveedor)
            _validar_productos(sesion, datos.detalles)
            pedido = PedidoProveedor(
                id_proveedor=datos.id_proveedor,
                id_usuario=actor.id,
                fecha=datos.fecha,
            )
            pedido.detalles = [
                DetallePedidoProveedor(
                    id_producto=detalle.id_producto,
                    cantidad=detalle.cantidad,
                    costo_unitario=detalle.costo_unitario,
                )
                for detalle in datos.detalles
            ]
            pedido_repository.guardar(sesion, pedido)
    except IntegrityError as error:
        raise Conflicto("El pedido repite un producto.") from error
    sesion.refresh(pedido)
    return pedido


def cambiar_estado(
    sesion: Session, id_pedido: int, datos: PedidoEstadoEntrada, actor: Usuario
) -> PedidoProveedor:
    """RF-PROV-04: solo un pedido pendiente puede recibirse o cancelarse."""
    with transaccion(sesion):
        pedido = pedido_repository.buscar_por_id(sesion, id_pedido, bloquear=True)
        if pedido is None:
            raise NoEncontrado("El pedido no existe.")
        if pedido.estado != "PENDIENTE":
            raise Conflicto("Solo un pedido pendiente puede cambiar de estado.")
        anterior = pedido.estado
        pedido.estado = datos.estado
        sesion.flush()
        bitacora_service.registrar(
            sesion,
            actor.id,
            "pedido_proveedor",
            "CAMBIAR_ESTADO",
            {"estado": anterior},
            {"estado": pedido.estado},
        )
    sesion.refresh(pedido)
    return pedido


def validar_detalles_pedido_compra(pedido, compra) -> None:
    cantidades_pedido = {
        detalle.id_producto: Decimal(detalle.cantidad) for detalle in pedido.detalles
    }
    cantidades_compra = {
        detalle.id_producto: Decimal(detalle.cantidad) for detalle in compra.detalles
    }
    if cantidades_compra != cantidades_pedido:
        raise Conflicto("Los productos y cantidades de la factura deben coincidir con el pedido.")
