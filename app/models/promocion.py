from datetime import date
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Promocion(Base):
    """Descuento porcentual del administrador (RF-VEN-05) sobre un producto o una categoría."""

    __tablename__ = "promocion"

    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(120))
    id_producto: Mapped[int | None] = mapped_column(ForeignKey("producto.id"))
    id_categoria: Mapped[int | None] = mapped_column(ForeignKey("categoria.id"))
    porcentaje: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    cantidad_minima: Mapped[Decimal] = mapped_column(Numeric(12, 3), default=Decimal("1"))
    fecha_inicio: Mapped[date] = mapped_column(Date)
    fecha_fin: Mapped[date] = mapped_column(Date)
    activa: Mapped[bool] = mapped_column(default=True)
    id_usuario: Mapped[int] = mapped_column(ForeignKey("usuario.id"))

    __table_args__ = (
        CheckConstraint("porcentaje > 0 AND porcentaje <= 100", name="ck_promocion_porcentaje"),
        CheckConstraint("cantidad_minima > 0", name="ck_promocion_cantidad"),
        CheckConstraint("fecha_fin >= fecha_inicio", name="ck_promocion_fechas"),
        CheckConstraint(
            "(id_producto IS NULL) <> (id_categoria IS NULL)", name="ck_promocion_alcance"
        ),
    )
