from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import transaccion
from app.models.caja import MovimientoCaja, TurnoCaja
from app.models.rol import ADMINISTRADOR
from app.models.usuario import Usuario
from app.repositories import turno_caja_repository as repositorio
from app.schemas.caja_schema import Apertura, Arqueo, MovimientoEntrada, ResumenTurno
from app.services import bitacora_service
from app.services.errores import Conflicto, ErrorNegocio, NoEncontrado, SinPermiso


def _turno(sesion: Session, id_turno: int, actor: Usuario, escribir: bool = False) -> TurnoCaja:
    turno = repositorio.buscar(sesion, id_turno, bloquear=escribir)
    if turno is None:
        raise NoEncontrado("El turno no existe.")
    if turno.id_usuario != actor.id and (escribir or actor.rol.nombre != ADMINISTRADOR):
        raise SinPermiso("No tiene permiso para operar este turno.")
    if escribir and turno.estado != "ABIERTO":
        raise Conflicto("El turno ya está cerrado.")
    return turno


def abrir(sesion: Session, datos: Apertura, actor: Usuario) -> ResumenTurno:
    turno = TurnoCaja(id_usuario=actor.id, monto_inicial=datos.monto_inicial)
    try:
        with transaccion(sesion):
            repositorio.guardar(sesion, turno)
            return ResumenTurno.model_validate(turno)
    except IntegrityError as error:
        if "uq_caja_abierta" in str(error.orig) or "turno_caja.id_usuario" in str(error.orig):
            raise Conflicto("El cajero ya tiene un turno abierto.") from error
        raise


def _resumir(sesion: Session, turno: TurnoCaja) -> ResumenTurno:
    resumen = ResumenTurno.model_validate(turno)
    for _, tipo, medio, monto in repositorio.totales_por_turno(sesion, [turno.id]):
        if tipo == "EGRESO":
            resumen.egresos += monto
        elif tipo in ("INGRESO", "ABONO"):
            resumen.ingresos += monto
        elif medio == "EFECTIVO":
            resumen.ventas_efectivo += monto
        elif medio == "FIADO":
            resumen.ventas_fiado += monto
        else:
            resumen.ventas_transferencia += monto  # Transferencias y QR
    return resumen


def consultar(sesion: Session, id_turno: int, actor: Usuario) -> ResumenTurno:
    return _resumir(sesion, _turno(sesion, id_turno, actor))


def mover(
    sesion: Session, id_turno: int, actor: Usuario, datos: MovimientoEntrada
) -> MovimientoCaja:
    with transaccion(sesion):
        _turno(sesion, id_turno, actor, escribir=True)
        movimiento = MovimientoCaja(id_turno=id_turno, id_usuario=actor.id, **datos.model_dump())
        repositorio.guardar(sesion, movimiento)
    return movimiento


def _registrar_cobro(
    sesion: Session,
    id_turno: int,
    actor: Usuario,
    tipo: str,
    id_origen: str | int,
    monto: Decimal,
    medio: str,
) -> None:
    # No hacer commit aquí. Ventas o Clientes confirma la operación junto con su movimiento.
    _turno(sesion, id_turno, actor, escribir=True)
    origen = str(id_origen).strip()
    if id_origen is None or not origen or len(origen) > 64:
        raise ErrorNegocio("Se requiere el identificador del cobro.")
    if medio not in ("EFECTIVO", "TRANSFERENCIA", "QR", "FIADO"):
        raise ErrorNegocio("Medio de pago inválido.")
    if not monto.is_finite() or not 0 < monto < 10**10 or monto != monto.quantize(Decimal("0.01")):
        raise ErrorNegocio("El monto debe ser positivo y tener como máximo dos decimales.")
    movimiento = MovimientoCaja(
        id_turno=id_turno,
        id_usuario=actor.id,
        tipo=tipo,
        monto=monto,
        concepto=f"{tipo} {origen}",
        medio_pago=medio,
        id_origen=origen,
    )
    try:
        repositorio.guardar(sesion, movimiento)
    except IntegrityError as error:
        detalle = str(error.orig)
        if "uq_caja_origen" in detalle or "movimiento_caja.tipo, movimiento_caja.id_origen" in detalle:
            raise Conflicto("El cobro ya se registró en caja.") from error
        raise


def registrar_venta(
    sesion: Session,
    id_turno: int,
    actor: Usuario,
    id_venta: str | int,
    monto: Decimal,
    medio_pago: str,
) -> None:
    """Ventas entrega el total confirmado, sin incluir el vuelto."""
    _registrar_cobro(sesion, id_turno, actor, "VENTA", id_venta, monto, medio_pago)


def registrar_abono(
    sesion: Session, id_turno: int, actor: Usuario, id_abono: str | int, monto: Decimal
) -> None:
    """Clientes llama una vez por abono en efectivo, aunque cubra varios fiados."""
    _registrar_cobro(sesion, id_turno, actor, "ABONO", id_abono, monto, "EFECTIVO")


def registrar_anulacion_venta(
    sesion: Session, id_turno: int, actor: Usuario, id_venta: int, monto: Decimal
) -> bool:
    """Ventas (#4) llama al anular una venta en efectivo. No hace commit.

    Registra un EGRESO por la devolución en el turno de la venta si sigue ABIERTO y devuelve True.
    Lo autoriza el administrador que anula, aunque no sea el titular del turno. Con el turno
    CERRADO devuelve False: el arqueo no cambia y Reportes lista la anulación en el cierre.
    """
    turno = repositorio.buscar(sesion, id_turno, bloquear=True)
    if turno is None:
        raise NoEncontrado("El turno de la venta no existe.")
    if turno.estado != "ABIERTO":
        return False
    repositorio.guardar(sesion, MovimientoCaja(
        id_turno=id_turno,
        id_usuario=actor.id,
        tipo="EGRESO",
        concepto=f"ANULACION venta {id_venta}",
        monto=monto,
        medio_pago="EFECTIVO",
        id_origen=f"anulacion-{id_venta}",
    ))
    return True


def cerrar(sesion: Session, id_turno: int, actor: Usuario, datos: Arqueo) -> ResumenTurno:
    with transaccion(sesion):
        turno = _turno(sesion, id_turno, actor, escribir=True)
        resumen = _resumir(sesion, turno)
        diferencia = datos.efectivo_contado - resumen.efectivo_esperado
        if diferencia and not datos.observacion:
            raise ErrorNegocio("Justifique la diferencia de efectivo en la observación.")
        turno.estado = "CERRADO"
        turno.fecha_cierre = datetime.now(UTC)
        turno.efectivo_contado = datos.efectivo_contado
        turno.transferencias_verificadas = datos.transferencias_verificadas
        turno.diferencia = diferencia
        turno.observacion = datos.observacion
        sesion.flush()
        sesion.refresh(turno)
        cierre = _resumir(sesion, turno)
        bitacora_service.registrar(
            sesion, actor.id, "turno_caja", "CERRAR", resumen.model_dump(), cierre.model_dump()
        )
        return cierre
