"""Puntos de conexión de Ventas con Inventario (#3), Caja (#5) y Clientes (#6).

Ventas coordina el cobro en una sola sesión (guía, acuerdo 01): llama a estas funciones dentro de
su transacción y no confirma nada por su cuenta. Si cualquiera lanza un ``ErrorNegocio``, la
venta, el stock y la deuda vuelven a su estado anterior.

Estado de las integraciones:

- Alan (#3): ``descontar_stock`` y ``restituir_stock``, con lotes FEFO y kardex.
- David (#5): YA INTEGRADO. ``validar_turno`` y ``registrar_cobro_caja`` usan ``caja_service``.
- Hugo (#6): YA INTEGRADO. ``registrar_fiado``, ``revertir_fiado`` y ``datos_facturacion``.
"""

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.producto import Producto
from app.models.usuario import Usuario
from app.models.venta import Venta
from app.repositories import turno_caja_repository
from app.services import caja_service, cliente_service
from app.services.errores import Conflicto

datos_facturacion = cliente_service.datos_facturacion
registrar_fiado = cliente_service.registrar_fiado
revertir_fiado = cliente_service.revertir_fiado


def validar_turno(sesion: Session, id_turno: int, usuario: Usuario) -> None:
    """Caja (#5): 404 si el turno no existe, 403 si no es del cajero y 409 si está cerrado.

    Se valida antes de bloquear productos para responder rápido con el motivo correcto.
    """
    caja_service._turno(sesion, id_turno, usuario, escribir=True)


def registrar_cobro_caja(sesion: Session, id_turno: int, usuario: Usuario, id_venta: int,
                         monto: Decimal, medio_pago: str) -> None:
    """Caja (#5): movimiento VENTA por el total cobrado (sin el vuelto), en la misma transacción.

    Una venta con total 0 (promoción del 100 %) no mueve dinero y no se registra en caja.
    """
    if monto > 0:
        caja_service.registrar_venta(sesion, id_turno, usuario, id_venta, monto, medio_pago)


def revertir_cobro_caja(sesion: Session, venta: Venta, usuario: Usuario) -> bool:
    """Caja (#5), RF-VEN-12/13: al anular una venta en EFECTIVO se devuelve el dinero, así que se
    registra un EGRESO en el turno de la venta si sigue abierto. El efectivo esperado del arqueo
    vuelve a cuadrar. Devuelve False si no hubo movimiento:

    - transferencia o QR: el reembolso no sale de la gaveta;
    - fiado: no entró dinero (la deuda la revierte Clientes);
    - turno ya cerrado: su arqueo es inmutable y la anulación aparece en el informe de cierres.
    """
    if venta.medio_pago == "FIADO":
        # Serializar la anulación con el cierre antes de bloquear productos (DA-02).
        # Un fiado no implica salida de efectivo.
        turno_caja_repository.buscar(sesion, venta.id_turno, bloquear=True)
        return False
    if venta.medio_pago != "EFECTIVO" or venta.total <= 0:
        return False
    return caja_service.registrar_anulacion_venta(sesion, venta.id_turno, usuario, venta.id, venta.total)


def bloquear_productos(sesion: Session, ids: list[int]) -> dict[int, Producto]:
    """Bloquea las filas de los productos en orden (SELECT ... FOR UPDATE) para evitar que dos
    ventas simultáneas vendan la misma última unidad. Ordenar por ID evita interbloqueos."""
    consulta = select(Producto).where(Producto.id.in_(ids)).order_by(Producto.id).with_for_update(of=Producto)
    return {producto.id: producto for producto in sesion.scalars(consulta)}


def descontar_stock(sesion: Session, producto: Producto, cantidad: Decimal, id_venta: int,
                    usuario: Usuario) -> None:
    """PROVISIONAL (#3): descuenta stock_actual. Inventario lo reemplaza por lotes FEFO y kardex."""
    if producto.stock_actual < cantidad:
        raise Conflicto(
            f"Stock insuficiente de {producto.nombre}: hay {producto.stock_actual.normalize()}, "
            f"se piden {cantidad.normalize()}."
        )
    producto.stock_actual -= cantidad


def restituir_stock(sesion: Session, producto: Producto, cantidad: Decimal, id_venta: int,
                    usuario: Usuario) -> None:
    """PROVISIONAL (#3): devuelve las unidades de una venta anulada."""
    producto.stock_actual += cantidad
