from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.categoria import Categoria


class Producto(Base):
    """Fuente única del producto (RF-CF-03). Inventario modifica stock_actual; nadie más."""

    __tablename__ = "producto"

    id: Mapped[int] = mapped_column(primary_key=True)
    id_categoria: Mapped[int] = mapped_column(ForeignKey("categoria.id"))
    codigo_interno: Mapped[str] = mapped_column(String(30), unique=True)
    codigo_barras: Mapped[str | None] = mapped_column(String(30), unique=True)
    nombre: Mapped[str] = mapped_column(String(120))
    costo_unitario: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"))
    precio_venta: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    unidad_medida: Mapped[str] = mapped_column(String(20))
    tarifa_iva: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0"))
    stock_actual: Mapped[Decimal] = mapped_column(Numeric(12, 3), default=Decimal("0"))
    stock_minimo: Mapped[Decimal] = mapped_column(Numeric(12, 3), default=Decimal("0"))
    es_perecible: Mapped[bool] = mapped_column(default=False)
    activo: Mapped[bool] = mapped_column(default=True)

    categoria: Mapped[Categoria] = relationship(lazy="joined")

    __table_args__ = (
        CheckConstraint("precio_venta >= 0 AND costo_unitario >= 0", name="ck_producto_precios"),
        CheckConstraint("stock_actual >= 0", name="ck_producto_stock"),
        CheckConstraint("stock_minimo >= 0", name="ck_producto_stock_minimo"),
        CheckConstraint("tarifa_iva BETWEEN 0 AND 100", name="ck_producto_tarifa_iva"),
    )
