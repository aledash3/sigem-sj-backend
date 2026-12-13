from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import transaccion
from app.models.producto import Producto
from app.models.proveedor import CompraProveedor, DetalleCompraProveedor
from app.models.usuario import Usuario
from app.repositories import (
    compra_repository,
    pedido_repository,
    producto_repository,
)
from app.schemas.proveedor_schema import CompraEntrada
from app.services import bitacora_service, proveedor_service
from app.services.errores import Conflicto, ErrorNegocio, NoEncontrado

CENTAVO = Decimal("0.01")
LIMITE_IMPORTE = Decimal("999999999999.99")


def _dinero(valor: Decimal) -> Decimal:
    return valor.quantize(CENTAVO, rounding=ROUND_HALF_UP)


def _duplicado(error: IntegrityError) -> Conflicto:
    detalle = str(error.orig).lower()
    if "uq_compra_numero" in detalle or "numero" in detalle:
        return Conflicto("Ya existe una factura con ese número para el proveedor.")
    raise error


def _productos(sesion: Session, detalles) -> dict[int, Producto]:
    """Carga cada producto una vez; su tarifa_iva define el IVA de la línea."""
    productos: dict[int, Producto] = {}
    for detalle in detalles:
        if detalle.cantidad <= 0 or detalle.costo_unitario < 0:
            raise ErrorNegocio(
                "La cantidad debe ser mayor que cero y el costo no puede ser negativo."
            )
        producto = producto_repository.buscar_por_id(sesion, detalle.id_producto)
        if producto is None:
            raise NoEncontrado(f"El producto {detalle.id_producto} no existe.")
        productos[detalle.id_producto] = producto
    return productos


def obtener(sesion: Session, id_compra: int) -> CompraProveedor:
    compra = compra_repository.buscar_por_id(sesion, id_compra)
    if compra is None:
        raise NoEncontrado("La factura de compra no existe.")
    return compra


def buscar(
    sesion: Session,
    id_proveedor: int | None,
    desde: date | None,
    hasta: date | None,
    estado_pago: str | None,
) -> list[CompraProveedor]:
    if desde is not None and hasta is not None and desde > hasta:
        raise ErrorNegocio("La fecha inicial debe ser anterior o igual a la final.")
    return compra_repository.buscar(
        sesion, id_proveedor, desde, hasta, estado_pago
    )


def registrar(
    sesion: Session, datos: CompraEntrada, actor: Usuario
) -> CompraProveedor:
    """RF-PROV-05: el total se calcula en el servidor a partir de las líneas y el IVA."""
    try:
        with transaccion(sesion):
            proveedor_service.obtener_activo(sesion, datos.id_proveedor)
            if datos.id_pedido is not None:
                pedido = pedido_repository.buscar_por_id(
                    sesion, datos.id_pedido, bloquear=True
                )
                if pedido is None:
                    raise NoEncontrado("El pedido no existe.")
                if pedido.id_proveedor != datos.id_proveedor:
                    raise Conflicto("El pedido pertenece a otro proveedor.")
                if pedido.estado == "CANCELADO":
                    raise Conflicto("No se puede facturar un pedido cancelado.")
                if pedido.estado == "RECIBIDO" or pedido.estado_recepcion == "RECIBIDA":
                    raise Conflicto("El pedido ya fue recibido; no admite otra factura.")
                if compra_repository.listar_por_pedido(sesion, pedido.id):
                    raise Conflicto("El pedido ya tiene una factura asociada.")
                cantidades_pedido = {
                    detalle.id_producto: Decimal(detalle.cantidad)
                    for detalle in pedido.detalles
                }
                cantidades_compra = {
                    detalle.id_producto: Decimal(detalle.cantidad)
                    for detalle in datos.detalles
                }
                if cantidades_compra != cantidades_pedido:
                    raise Conflicto(
                        "Los productos y cantidades de la factura deben coincidir con el pedido."
                    )
            productos_por_id = _productos(sesion, datos.detalles)

            detalles = []
            valor_iva = Decimal(0)
            for detalle in datos.detalles:
                producto = productos_por_id[detalle.id_producto]
                base = _dinero(detalle.cantidad * detalle.costo_unitario)
                if base > LIMITE_IMPORTE:
                    raise ErrorNegocio(
                        "El subtotal de una línea excede el máximo permitido."
                    )
                valor_iva += _dinero(base * producto.tarifa_iva / Decimal(100))
                detalles.append(
                    DetalleCompraProveedor(
                        id_producto=detalle.id_producto,
                        cantidad=detalle.cantidad,
                        costo_unitario=detalle.costo_unitario,
                        subtotal_linea=base,
                    )
                )
            subtotal = sum(
                (detalle.subtotal_linea for detalle in detalles), Decimal(0)
            )
            valor_iva = _dinero(valor_iva)
            if (
                subtotal > LIMITE_IMPORTE
                or valor_iva > LIMITE_IMPORTE
                or subtotal + valor_iva > LIMITE_IMPORTE
            ):
                raise ErrorNegocio(
                    "El total de la factura excede el máximo permitido."
                )
            if datos.valor_iva is not None and _dinero(datos.valor_iva) != valor_iva:
                raise ErrorNegocio(
                    "El IVA enviado no coincide con el calculado por el servidor "
                    f"({valor_iva})."
                )
            compra = CompraProveedor(
                id_proveedor=datos.id_proveedor,
                id_pedido=datos.id_pedido,
                id_usuario=actor.id,
                numero=datos.numero,
                fecha_compra=datos.fecha_compra,
                subtotal=subtotal,
                valor_iva=valor_iva,
                monto_total=subtotal + valor_iva,
                detalles=detalles,
            )
            compra_repository.guardar(sesion, compra)
    except IntegrityError as error:
        raise _duplicado(error) from error
    sesion.refresh(compra)
    return compra


def pagar(sesion: Session, id_compra: int, actor: Usuario) -> CompraProveedor:
    """RF-PROV-06: el pago es independiente de la recepción y no mueve existencias."""
    with transaccion(sesion):
        compra = compra_repository.buscar_por_id(sesion, id_compra, bloquear=True)
        if compra is None:
            raise NoEncontrado("La factura de compra no existe.")
        if compra.estado_pago == "PAGADA":
            raise Conflicto("La factura ya está pagada.")
        compra.estado_pago = "PAGADA"
        compra.fecha_pago = datetime.now(UTC)
        sesion.flush()
        bitacora_service.registrar(
            sesion,
            actor.id,
            "compra_proveedor",
            "PAGAR",
            {"estado_pago": "PENDIENTE"},
            {"estado_pago": "PAGADA"},
        )
    sesion.refresh(compra)
    return compra
