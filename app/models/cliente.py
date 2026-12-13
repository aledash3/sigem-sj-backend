from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.venta import ahora_ecuador


class Cliente(Base):
    __tablename__ = "cliente"
    id: Mapped[int] = mapped_column("id_cliente", primary_key=True)
    identificacion: Mapped[str] = mapped_column(String(13), unique=True)
    nombre_completo: Mapped[str] = mapped_column(String(150))
    telefono: Mapped[str] = mapped_column(String(16))
    correo: Mapped[str] = mapped_column(String(254))
    limite: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    __table_args__ = (CheckConstraint("limite >= 0"),)


class Fiado(Base):
    __tablename__ = "fiado"
    id_venta: Mapped[int] = mapped_column(ForeignKey("venta.id"), primary_key=True)
    id_cliente: Mapped[int] = mapped_column(ForeignKey("cliente.id_cliente"), index=True)
    fecha: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=ahora_ecuador)
    monto: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    pendiente: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    anulado: Mapped[bool] = mapped_column(default=False)
    __table_args__ = (CheckConstraint("pendiente BETWEEN 0 AND monto"),)


class Abono(Base):
    __tablename__ = "abono"
    id: Mapped[int] = mapped_column(primary_key=True)
    id_cliente: Mapped[int] = mapped_column(ForeignKey("cliente.id_cliente"), index=True)
    id_turno: Mapped[int] = mapped_column(ForeignKey("turno_caja.id"))
    id_usuario: Mapped[int] = mapped_column(ForeignKey("usuario.id"))
    fecha: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=ahora_ecuador)
    monto: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    __table_args__ = (CheckConstraint("monto > 0"),)


class AplicacionAbono(Base):
    __tablename__ = "aplicacion_abono"
    id_abono: Mapped[int] = mapped_column(ForeignKey("abono.id"), primary_key=True)
    id_venta: Mapped[int] = mapped_column(ForeignKey("fiado.id_venta"), primary_key=True)
    monto: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    __table_args__ = (CheckConstraint("monto > 0"),)
