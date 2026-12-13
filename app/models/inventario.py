from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    event,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.producto import Producto
from app.models.usuario import Usuario

TIPOS_MOVIMIENTO = ("ENTRADA", "SALIDA", "AJUSTE", "REINTEGRO")


class LoteCaducidad(Base):
    """Existencia con costo y caducidad. Reportes consulta esta tabla por su nombre (RF-INV-02)."""

    __tablename__ = "lote_caducidad"

    id: Mapped[int] = mapped_column(primary_key=True)
    id_producto: Mapped[int] = mapped_column(ForeignKey("producto.id"))
    id_compra: Mapped[int | None] = mapped_column(ForeignKey("compra_proveedor.id"))
    id_pedido: Mapped[int | None] = mapped_column(ForeignKey("pedido_proveedor.id"))
    codigo_lote: Mapped[str | None] = mapped_column(String(50))
    cantidad_inicial: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    cantidad_disponible: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    costo_unitario: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal(0))
    fecha_ingreso: Mapped[date] = mapped_column(Date, default=date.today)
    fecha_caducidad: Mapped[date | None] = mapped_column(Date)

    producto: Mapped[Producto] = relationship(lazy="joined")

    __table_args__ = (
        UniqueConstraint("id_producto", "codigo_lote", name="uq_lote_codigo"),
        CheckConstraint("cantidad_inicial > 0", name="ck_lote_cantidad_inicial"),
        CheckConstraint("cantidad_disponible >= 0", name="ck_lote_cantidad"),
        CheckConstraint(
            "cantidad_disponible <= cantidad_inicial", name="ck_lote_disponible"
        ),
        CheckConstraint("costo_unitario >= 0", name="ck_lote_costo"),
        Index("ix_lote_producto_caducidad", "id_producto", "fecha_caducidad"),
    )


class MovimientoInventario(Base):
    """Kardex inmutable: cada entrada, salida, ajuste o reintegro deja una fila (RF-INV-05)."""

    __tablename__ = "movimiento_inventario"

    id: Mapped[int] = mapped_column(primary_key=True)
    id_producto: Mapped[int] = mapped_column(ForeignKey("producto.id"))
    id_usuario: Mapped[int] = mapped_column(ForeignKey("usuario.id"))
    id_lote: Mapped[int | None] = mapped_column(ForeignKey("lote_caducidad.id"))
    tipo: Mapped[str] = mapped_column(String(10))
    cantidad: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    saldo: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    motivo: Mapped[str | None] = mapped_column(String(200))
    referencia: Mapped[str | None] = mapped_column(String(60))
    # Desglose inmutable por lote: permite que un reintegro devuelva cada
    # cantidad a su lote de origen, conservando su caducidad.
    detalle_lotes: Mapped[list[dict] | None] = mapped_column(JSON)
    fecha_hora: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    producto: Mapped[Producto] = relationship(lazy="joined")
    usuario: Mapped[Usuario] = relationship(lazy="joined")

    __table_args__ = (
        CheckConstraint(f"tipo IN {TIPOS_MOVIMIENTO}", name="ck_movimiento_tipo"),
        CheckConstraint("cantidad <> 0", name="ck_movimiento_cantidad"),
        CheckConstraint("saldo >= 0", name="ck_movimiento_saldo"),
        Index("ix_movimiento_producto_fecha", "id_producto", "fecha_hora"),
    )


@event.listens_for(MovimientoInventario, "before_update")
@event.listens_for(MovimientoInventario, "before_delete")
def _impedir_cambios(*_):
    raise PermissionError("El kardex no admite cambios ni borrados.")
