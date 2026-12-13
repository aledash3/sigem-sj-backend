from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.database import transaccion
from app.models.cliente import Abono, AplicacionAbono, Cliente, Fiado
from app.models.venta import ZONA_ECUADOR, Venta, ahora_ecuador
from app.repositories import cliente_repository as repo
from app.schemas.cliente_schema import ClienteSalida, Ficha, Movimiento
from app.services import bitacora_service, caja_service, parametro_service
from app.services.errores import Conflicto, ErrorNegocio, NoEncontrado
from app.services.sri import Comprador


def obtener(sesion, cliente_id, bloquear=False):
    cliente = sesion.get(Cliente, cliente_id, with_for_update=bloquear, populate_existing=bloquear)
    if cliente is None:
        raise NoEncontrado("Cliente no registrado.")
    return cliente


def buscar(sesion, q: str):
    return repo.buscar(sesion, q.strip())


def registrar(sesion, datos):
    try:
        with transaccion(sesion):
            cliente = Cliente(**datos.model_dump())
            sesion.add(cliente)
            sesion.flush()
    except IntegrityError as exc:
        if sesion.scalar(select(Cliente.id).where(Cliente.identificacion == datos.identificacion)):
            raise Conflicto("La cédula o RUC ya está registrada.") from exc
        raise
    return cliente


def saldo(sesion, cliente_id):
    return sum((f.pendiente for f in repo.pendientes(sesion, cliente_id)), Decimal("0.00"))


def cambiar_limite(sesion, cliente_id, limite, actor):
    with transaccion(sesion):
        cliente = obtener(sesion, cliente_id, True)
        if limite < saldo(sesion, cliente_id):
            raise Conflicto("El límite no puede ser inferior al saldo pendiente.")
        bitacora_service.registrar(
            sesion,
            actor.id,
            "cliente",
            "LIMITE",
            {"id": cliente_id, "limite": cliente.limite},
            {"id": cliente_id, "limite": limite},
        )
        cliente.limite = limite
    return cliente


def validar_venta(sesion, cliente_id, fiado):
    try:
        return obtener(sesion, cliente_id, fiado)
    except NoEncontrado as exc:
        if fiado:
            raise Conflicto("El fiado requiere un cliente registrado.") from exc
        raise


def registrar_fiado(sesion, id_cliente, id_venta, monto, usuario):
    """Ventas controla la transacción y bloquea al cliente antes de insertar la venta."""
    cliente = validar_venta(sesion, id_cliente, True)
    if saldo(sesion, id_cliente) + monto > cliente.limite:
        raise Conflicto("La venta supera el límite de fiado disponible.")
    sesion.add(Fiado(id_cliente=id_cliente, id_venta=id_venta, monto=monto, pendiente=monto))


def revertir_fiado(sesion, id_venta, usuario):
    obtener(sesion, sesion.get(Venta, id_venta).id_cliente, True)
    deuda = sesion.get(Fiado, id_venta)
    if not deuda or deuda.anulado:
        raise Conflicto("Fiado inexistente o anulado.")
    if deuda.pendiente != deuda.monto:
        raise Conflicto("No se puede anular una venta con abonos aplicados.")
    deuda.pendiente = Decimal("0.00")
    deuda.anulado = True


def datos_facturacion(sesion, id_cliente):
    cliente = obtener(sesion, id_cliente)
    return Comprador(cliente.identificacion, cliente.nombre_completo, cliente.correo)


def abonar(sesion, cliente_id, datos, actor):
    with transaccion(sesion):
        caja_service._turno(sesion, datos.id_turno, actor, escribir=True)
        obtener(sesion, cliente_id, True)
        deudas = repo.pendientes(sesion, cliente_id)
        restante = datos.monto
        if restante > sum(f.pendiente for f in deudas):
            raise Conflicto("El abono supera la deuda pendiente.")
        abono = Abono(id_cliente=cliente_id, id_usuario=actor.id, **datos.model_dump())
        sesion.add(abono)
        sesion.flush()
        for deuda in deudas:
            aplicado = min(restante, deuda.pendiente)
            deuda.pendiente -= aplicado
            sesion.add(AplicacionAbono(id_abono=abono.id, id_venta=deuda.id_venta, monto=aplicado))
            restante -= aplicado
            if not restante:
                break
        caja_service.registrar_abono(sesion, datos.id_turno, actor, abono.id, datos.monto)
    return abono


def historial(sesion, cliente_id, desde, hasta):
    obtener(sesion, cliente_id)
    if desde and hasta and desde > hasta:
        raise ErrorNegocio("La fecha inicial supera la final.")
    return sesion.scalars(
        repo.confirmadas(cliente_id, desde, hasta).order_by(
            Venta.fecha_hora.desc(), Venta.id.desc()
        )
    ).all()


def local(fecha):
    return fecha.astimezone(ZONA_ECUADOR) if fecha.tzinfo else fecha.replace(tzinfo=ZONA_ECUADOR)


def ficha(sesion, cliente_id):
    cliente = obtener(sesion, cliente_id)
    hoy = ahora_ecuador().date()

    def parametro(clave, defecto):
        return int(parametro_service.valor(sesion, clave, defecto))

    mora = parametro("dias_mora", "30")
    frecuente, productos, medio = repo.preferencias(
        sesion,
        cliente_id,
        hoy,
        parametro("dias_cliente_frecuente", "30"),
        parametro("compras_cliente_frecuente", "8"),
    )
    deudas = sesion.scalars(select(Fiado).where(Fiado.id_cliente == cliente_id)).all()
    abonos = sesion.scalars(select(Abono).where(Abono.id_cliente == cliente_id))
    movimientos = [
        Movimiento(
            fecha=local(f.fecha),
            tipo="ANULADO" if f.anulado else "FIADO",
            referencia=f.id_venta,
            monto=f.monto,
            pendiente=f.pendiente,
        )
        for f in deudas
    ]
    movimientos.extend(
        Movimiento(fecha=local(a.fecha), tipo="ABONO", referencia=a.id, monto=a.monto)
        for a in abonos
    )
    return Ficha(
        **ClienteSalida.model_validate(cliente).model_dump(),
        saldo=sum((f.pendiente for f in deudas), Decimal("0.00")),
        en_mora=any(f.pendiente > 0 and (hoy - local(f.fecha).date()).days > mora for f in deudas),
        movimientos=sorted(movimientos, key=lambda m: m.fecha),
        frecuente=frecuente,
        productos_preferidos=productos,
        medio_habitual=medio,
    )
