"""Consultas de lectura. Las tablas de los otros módulos pertenecen a sus autores."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import MetaData, Table, func, inspect, select
from sqlalchemy.orm import Session

from app.models.caja import MovimientoCaja, TurnoCaja
from app.models.producto import Producto
from app.models.usuario import Usuario

ECUADOR = ZoneInfo("America/Guayaquil")


def local(fecha: datetime) -> datetime:
    # SQLite entrega los instantes UTC sin información de zona.
    return (fecha if fecha.tzinfo else fecha.replace(tzinfo=UTC)).astimezone(ECUADOR)


def _medianoche(sesion: Session, dia: date):
    instante = datetime.combine(dia, time.min, ECUADOR).astimezone(UTC)
    if sesion.get_bind().dialect.name == "sqlite":
        # El límite sin fracción compara igual con marcas SQL con o sin microsegundos.
        return instante.replace(tzinfo=None).isoformat(" ")
    return instante


def _periodo(sesion: Session, campo, desde: date, hasta: date):
    inicio = _medianoche(sesion, desde)
    fin = _medianoche(sesion, hasta + timedelta(days=1))
    return (campo >= inicio) & (campo < fin)


def tabla(sesion: Session, nombre: str) -> Table | None:
    """Leer la estructura de la SDD sin crear tablas paralelas ni importar módulos pendientes."""
    conexion = sesion.connection()
    if not inspect(conexion).has_table(nombre):
        return None
    return Table(nombre, MetaData(), autoload_with=conexion, resolve_fks=False)


def clave(tabla: Table):
    return next(iter(tabla.primary_key.columns))


def productos(sesion: Session, id_categoria: int | None = None, activos: bool = True):
    consulta = select(Producto).order_by(Producto.nombre, Producto.id)
    if activos:
        consulta = consulta.where(Producto.activo)
    if id_categoria is not None:
        consulta = consulta.where(Producto.id_categoria == id_categoria)
    return sesion.scalars(consulta).all()


def lotes(sesion: Session, lote: Table, dia: date, dias: int):
    c = lote.c
    return sesion.execute(
        select(Producto.nombre, c.fecha_caducidad, c.cantidad_disponible)
        .join_from(lote, Producto, Producto.id == c.id_producto)
        .where(
            Producto.activo,
            c.cantidad_disponible > 0,
            c.fecha_caducidad.between(dia, dia + timedelta(days=dias)),
        )
        .order_by(c.fecha_caducidad, Producto.nombre)
    ).all()


def ventas(sesion: Session, venta: Table | None, desde: date, hasta: date):
    if venta is None:
        m = MovimientoCaja
        consulta = select(m.fecha, m.medio_pago, m.monto).where(
            m.tipo == "VENTA", _periodo(sesion, m.fecha, desde, hasta)
        )
    else:
        v = venta.c
        consulta = select(v.fecha_hora, v.medio_pago, v.total).where(
            v.estado == "CONFIRMADA", _periodo(sesion, v.fecha_hora, desde, hasta)
        )
    return sesion.execute(consulta).all()


def ultimas_ventas(sesion: Session, venta: Table, detalle: Table, dia: date):
    v, d = venta.c, detalle.c
    fin = _medianoche(sesion, dia + timedelta(days=1))
    return dict(
        sesion.execute(
            select(d.id_producto, func.max(v.fecha_hora))
            .join_from(detalle, venta, d.id_venta == clave(venta))
            .where(v.estado == "CONFIRMADA", v.fecha_hora < fin)
            .group_by(d.id_producto)
        ).all()
    )


def lineas(sesion: Session, venta: Table, detalle: Table, desde: date, hasta: date):
    v, d = venta.c, detalle.c
    return sesion.execute(
        select(
            clave(venta).label("id_venta"),
            v.total,
            v.subtotal,
            d.id_producto,
            d.cantidad,
            d.costo_unitario,
            d.subtotal_linea,
        )
        .join_from(venta, detalle, d.id_venta == clave(venta))
        .where(v.estado == "CONFIRMADA", _periodo(sesion, v.fecha_hora, desde, hasta))
        .order_by(clave(venta), d.id_producto)
    )


def cierres(sesion: Session, desde: date, hasta: date, cajero: int | None):
    consulta = (
        select(TurnoCaja, Usuario.nombre_completo)
        .join(Usuario, TurnoCaja.id_usuario == Usuario.id)
        .where(
            TurnoCaja.estado == "CERRADO", _periodo(sesion, TurnoCaja.fecha_cierre, desde, hasta)
        )
        .order_by(TurnoCaja.fecha_cierre, TurnoCaja.id)
    )
    if cajero is not None:
        consulta = consulta.where(TurnoCaja.id_usuario == cajero)
    return sesion.execute(consulta).all()


def movimientos(sesion: Session, turnos: list[int]):
    m = MovimientoCaja
    return sesion.execute(
        select(m.id_turno, m.tipo, m.medio_pago, func.sum(m.monto))
        .where(m.id_turno.in_(turnos))
        .group_by(m.id_turno, m.tipo, m.medio_pago)
    ).all()


def anulaciones(sesion: Session, venta: Table, turnos: list[int]):
    v = venta.c
    return sesion.execute(
        select(v.id_turno, clave(venta), v.total)
        .where(v.id_turno.in_(turnos), v.estado == "ANULADA")
        .order_by(v.id_turno, clave(venta))
    ).all()


def clientes(sesion: Session, venta: Table, cliente: Table, desde: date, hasta: date, minimo: int):
    v = venta.c
    return sesion.execute(
        select(
            v.id_cliente,
            cliente.c.nombre_completo,
            func.count(),
            func.sum(v.total),
            func.max(v.fecha_hora),
        )
        .join_from(venta, cliente, clave(cliente) == v.id_cliente)
        .where(v.estado == "CONFIRMADA", _periodo(sesion, v.fecha_hora, desde, hasta))
        .group_by(v.id_cliente, cliente.c.nombre_completo)
        .having(func.count() >= minimo)
        .order_by(func.sum(v.total).desc(), v.id_cliente)
    ).all()


def comprobantes(sesion: Session, venta: Table, sri: Table | None, desde: date, hasta: date):
    v = venta.c
    consulta = select(v.subtotal, v.valor_iva, v.total).where(
        v.estado == "CONFIRMADA", _periodo(sesion, v.fecha_hora, desde, hasta)
    )
    if "tipo_comprobante" in v:
        return sesion.execute(consulta.add_columns(v.tipo_comprobante)).all()
    if sri is None:
        return [
            (base, iva, total, "Sin clasificar") for base, iva, total in sesion.execute(consulta)
        ]
    existe = select(sri.c.id_venta).where(sri.c.id_venta == clave(venta)).exists()
    return [
        (base, iva, total, "Factura" if factura else "Ticket")
        for base, iva, total, factura in sesion.execute(consulta.add_columns(existe))
    ]


def compras(sesion: Session, compra: Table, proveedor: Table, desde: date, hasta: date):
    c = compra.c
    return sesion.execute(
        select(c.id_proveedor, proveedor.c.razon_social, func.count(), func.sum(c.monto_total))
        .join_from(compra, proveedor, clave(proveedor) == c.id_proveedor)
        .where(c.fecha_compra.between(desde, hasta))
        .group_by(c.id_proveedor, proveedor.c.razon_social)
        .order_by(proveedor.c.razon_social)
    ).all()
