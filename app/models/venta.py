from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from app.database import Base

ZONA_ECUADOR = timezone(timedelta(hours=-5), "America/Guayaquil")  # Ecuador no usa horario de verano (DA-02)

EFECTIVO, TRANSFERENCIA, QR, FIADO = "EFECTIVO", "TRANSFERENCIA", "QR", "FIADO"
MEDIOS_PAGO = (EFECTIVO, TRANSFERENCIA, QR, FIADO)
TICKET, FACTURA = "TICKET", "FACTURA"
CONFIRMADA, ANULADA = "CONFIRMADA", "ANULADA"


def ahora_ecuador() -> datetime:
    return datetime.now(ZONA_ECUADOR)


class InstanteVenta(TypeDecorator[datetime]):
    """Guarda instantes UTC incluso en SQLite, que descarta el huso horario."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("La fecha de venta requiere zona horaria.")
        return value.astimezone(UTC)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return value.astimezone(ZONA_ECUADOR)


class Venta(Base):
    """Cabecera de la venta (RF-VEN-06 a 13). Los importes se guardan como NUMERIC exacto."""

    __tablename__ = "venta"

    id: Mapped[int] = mapped_column(primary_key=True)
    # DA-01: identificador generado por el punto de venta; evita cobrar dos veces al sincronizar.
    id_origen: Mapped[str] = mapped_column(String(60), unique=True)
    id_usuario: Mapped[int] = mapped_column(ForeignKey("usuario.id"))
    id_turno: Mapped[int] = mapped_column(ForeignKey("turno_caja.id"), index=True)
    id_cliente: Mapped[int | None] = mapped_column(ForeignKey("cliente.id_cliente"), index=True)
    fecha_hora: Mapped[datetime] = mapped_column(InstanteVenta(), default=ahora_ecuador)
    medio_pago: Mapped[str] = mapped_column(String(15))
    referencia_pago: Mapped[str | None] = mapped_column(String(60))
    tipo_comprobante: Mapped[str] = mapped_column(String(10), default=TICKET)

    # Nombres de columna de la SDD: Reportes (#7) lee subtotal, valor_iva y subtotal_linea.
    subtotal: Mapped[Decimal] = mapped_column(Numeric(12, 2))  # base sin IVA (0 % + gravada)
    subtotal_iva_0: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    subtotal_gravado: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    descuento: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    iva: Mapped[Decimal] = mapped_column("valor_iva", Numeric(12, 2))
    total: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    monto_recibido: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    vuelto: Mapped[Decimal] = mapped_column(Numeric(12, 2))

    estado: Mapped[str] = mapped_column(String(10), default=CONFIRMADA)
    motivo_anulacion: Mapped[str | None] = mapped_column(String(250))
    id_usuario_anulacion: Mapped[int | None] = mapped_column(ForeignKey("usuario.id"))
    fecha_anulacion: Mapped[datetime | None] = mapped_column(InstanteVenta())

    detalles: Mapped[list["DetalleVenta"]] = relationship(
        back_populates="venta", cascade="all, delete-orphan", order_by="DetalleVenta.id", lazy="selectin"
    )
    comprobante: Mapped["ComprobanteSRI | None"] = relationship(  # noqa: F821
        back_populates="venta", lazy="selectin"
    )

    __table_args__ = (
        CheckConstraint(f"medio_pago IN {MEDIOS_PAGO}", name="ck_venta_medio_pago"),
        CheckConstraint(f"tipo_comprobante IN {(TICKET, FACTURA)}", name="ck_venta_comprobante"),
        CheckConstraint(f"estado IN {(CONFIRMADA, ANULADA)}", name="ck_venta_estado"),
        CheckConstraint("total >= 0 AND valor_iva >= 0 AND descuento >= 0", name="ck_venta_importes"),
        CheckConstraint("monto_recibido >= total AND vuelto >= 0", name="ck_venta_pago"),
        Index("ix_venta_fecha_hora", "fecha_hora"),
    )


class DetalleVenta(Base):
    """Cada línea conserva precio, costo e IVA del momento de la venta (para reportes y utilidad)."""

    __tablename__ = "detalle_venta"

    id: Mapped[int] = mapped_column(primary_key=True)
    id_venta: Mapped[int] = mapped_column(ForeignKey("venta.id"), index=True)
    id_producto: Mapped[int] = mapped_column(ForeignKey("producto.id"), index=True)
    id_promocion: Mapped[int | None] = mapped_column(ForeignKey("promocion.id"))
    nombre_producto: Mapped[str] = mapped_column(String(120))
    cantidad: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    precio_unitario: Mapped[Decimal] = mapped_column(Numeric(12, 2))  # PVP con IVA
    costo_unitario: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    tarifa_iva: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    descuento: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    base_imponible: Mapped[Decimal] = mapped_column("subtotal_linea", Numeric(12, 2))  # sin IVA
    iva: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    total: Mapped[Decimal] = mapped_column(Numeric(12, 2))

    venta: Mapped[Venta] = relationship(back_populates="detalles")

    __table_args__ = (
        CheckConstraint("cantidad > 0", name="ck_detalle_venta_cantidad"),
        CheckConstraint("total >= 0 AND descuento >= 0", name="ck_detalle_venta_importes"),
    )
