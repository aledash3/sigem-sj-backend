from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.producto import Producto


class Proveedor(Base):
    """Proveedor del minimarket (RF-PROV-01 y 02)."""

    __tablename__ = "proveedor"

    id: Mapped[int] = mapped_column(primary_key=True)
    ruc: Mapped[str] = mapped_column(String(13), unique=True)
    razon_social: Mapped[str] = mapped_column(String(150))
    telefono: Mapped[str] = mapped_column(String(20))
    correo: Mapped[str] = mapped_column(String(120))
    plazo_pago_dias: Mapped[int] = mapped_column(default=0)
    activo: Mapped[bool] = mapped_column(default=True)

    __table_args__ = (
        CheckConstraint("length(ruc) = 13", name="ck_proveedor_ruc"),
        CheckConstraint("plazo_pago_dias >= 0", name="ck_proveedor_plazo"),
    )


class PedidoProveedor(Base):
    """Pedido de mercancía. Nace pendiente y no mueve existencias por sí solo (RF-PROV-03)."""

    __tablename__ = "pedido_proveedor"

    id: Mapped[int] = mapped_column(primary_key=True)
    id_proveedor: Mapped[int] = mapped_column(ForeignKey("proveedor.id"))
    id_usuario: Mapped[int] = mapped_column(ForeignKey("usuario.id"))
    fecha: Mapped[date] = mapped_column(Date, default=date.today)
    estado: Mapped[str] = mapped_column(String(10), default="PENDIENTE")
    # Inventario marca la recepción física; el estado comercial lo administra Proveedores.
    estado_recepcion: Mapped[str] = mapped_column(String(10), default="PENDIENTE")

    proveedor: Mapped[Proveedor] = relationship(lazy="joined")
    detalles: Mapped[list["DetallePedidoProveedor"]] = relationship(
        back_populates="pedido",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="DetallePedidoProveedor.id",
    )

    __table_args__ = (
        CheckConstraint(
            "estado IN ('PENDIENTE', 'RECIBIDO', 'CANCELADO')",
            name="ck_pedido_estado",
        ),
        CheckConstraint(
            "estado_recepcion IN ('PENDIENTE', 'RECIBIDA')",
            name="ck_pedido_recepcion",
        ),
    )


class DetallePedidoProveedor(Base):
    __tablename__ = "detalle_pedido_proveedor"

    id: Mapped[int] = mapped_column(primary_key=True)
    id_pedido: Mapped[int] = mapped_column(
        ForeignKey("pedido_proveedor.id", ondelete="CASCADE")
    )
    id_producto: Mapped[int] = mapped_column(ForeignKey("producto.id"))
    cantidad: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    costo_unitario: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal(0))

    pedido: Mapped[PedidoProveedor] = relationship(back_populates="detalles")
    producto: Mapped[Producto] = relationship(lazy="joined")

    __table_args__ = (
        UniqueConstraint("id_pedido", "id_producto", name="uq_pedido_producto"),
        CheckConstraint("cantidad > 0", name="ck_detalle_pedido_cantidad"),
        CheckConstraint("costo_unitario >= 0", name="ck_detalle_pedido_costo"),
    )


class CompraProveedor(Base):
    """Factura de compra. El pago y la recepción son estados independientes (RF-PROV-05 y 06)."""

    __tablename__ = "compra_proveedor"

    id: Mapped[int] = mapped_column(primary_key=True)
    id_proveedor: Mapped[int] = mapped_column(ForeignKey("proveedor.id"))
    id_pedido: Mapped[int | None] = mapped_column(ForeignKey("pedido_proveedor.id"))
    id_usuario: Mapped[int] = mapped_column(ForeignKey("usuario.id"))
    numero: Mapped[str] = mapped_column(String(30))
    fecha_compra: Mapped[date] = mapped_column(Date, default=date.today)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal(0))
    valor_iva: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal(0))
    monto_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal(0))
    estado_pago: Mapped[str] = mapped_column(String(10), default="PENDIENTE")
    fecha_pago: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    estado_recepcion: Mapped[str] = mapped_column(String(10), default="PENDIENTE")

    proveedor: Mapped[Proveedor] = relationship(lazy="joined")
    detalles: Mapped[list["DetalleCompraProveedor"]] = relationship(
        back_populates="compra",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="DetalleCompraProveedor.id",
    )

    __table_args__ = (
        UniqueConstraint("id_proveedor", "numero", name="uq_compra_numero"),
        CheckConstraint("estado_pago IN ('PENDIENTE', 'PAGADA')", name="ck_compra_pago"),
        CheckConstraint(
            "estado_recepcion IN ('PENDIENTE', 'RECIBIDA')",
            name="ck_compra_recepcion",
        ),
        CheckConstraint(
            "subtotal >= 0 AND valor_iva >= 0 AND monto_total >= 0",
            name="ck_compra_montos",
        ),
    )


class DetalleCompraProveedor(Base):
    __tablename__ = "detalle_compra_proveedor"

    id: Mapped[int] = mapped_column(primary_key=True)
    id_compra: Mapped[int] = mapped_column(
        ForeignKey("compra_proveedor.id", ondelete="CASCADE")
    )
    id_producto: Mapped[int] = mapped_column(ForeignKey("producto.id"))
    cantidad: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    costo_unitario: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    subtotal_linea: Mapped[Decimal] = mapped_column(Numeric(14, 2))

    compra: Mapped[CompraProveedor] = relationship(back_populates="detalles")
    producto: Mapped[Producto] = relationship(lazy="joined")

    __table_args__ = (
        UniqueConstraint("id_compra", "id_producto", name="uq_compra_producto"),
        CheckConstraint("cantidad > 0", name="ck_detalle_compra_cantidad"),
        CheckConstraint("costo_unitario >= 0", name="ck_detalle_compra_costo"),
        CheckConstraint("subtotal_linea >= 0", name="ck_detalle_compra_subtotal"),
    )
