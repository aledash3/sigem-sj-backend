from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class TurnoCaja(Base):
    __tablename__ = "turno_caja"

    id: Mapped[int] = mapped_column(primary_key=True)
    id_usuario: Mapped[int] = mapped_column(ForeignKey("usuario.id"))
    estado: Mapped[str] = mapped_column(String(8), default="ABIERTO")
    fecha_apertura: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    fecha_cierre: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    monto_inicial: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    efectivo_contado: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    transferencias_verificadas: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    diferencia: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    observacion: Mapped[str | None] = mapped_column(String(300))

    __table_args__ = (
        CheckConstraint("estado IN ('ABIERTO', 'CERRADO') AND monto_inicial >= 0"),
        Index(
            "uq_caja_abierta",
            "id_usuario",
            unique=True,
            postgresql_where=text("estado = 'ABIERTO'"),
            sqlite_where=text("estado = 'ABIERTO'"),
        ),
    )


class MovimientoCaja(Base):
    __tablename__ = "movimiento_caja"

    id: Mapped[int] = mapped_column(primary_key=True)
    id_turno: Mapped[int] = mapped_column(ForeignKey("turno_caja.id"), index=True)
    id_usuario: Mapped[int] = mapped_column(ForeignKey("usuario.id"))
    fecha: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    tipo: Mapped[str] = mapped_column(String(8))
    concepto: Mapped[str] = mapped_column(String(150))
    monto: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    medio_pago: Mapped[str] = mapped_column(String(15), default="EFECTIVO")
    id_origen: Mapped[str | None] = mapped_column(String(64))

    __table_args__ = (
        CheckConstraint("monto > 0"),
        CheckConstraint("tipo IN ('INGRESO', 'EGRESO', 'VENTA', 'ABONO')"),
        CheckConstraint("medio_pago IN ('EFECTIVO', 'TRANSFERENCIA', 'QR', 'FIADO')"),
        UniqueConstraint("tipo", "id_origen", name="uq_caja_origen"),
    )
