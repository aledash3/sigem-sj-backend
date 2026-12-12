from decimal import Decimal

from sqlalchemy import CheckConstraint, Index, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Categoria(Base):
    __tablename__ = "categoria"

    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(80))
    descripcion: Mapped[str | None] = mapped_column(String(250))
    # RF-CF-05: tarifa que heredan los productos nuevos de la categoría
    tarifa_iva: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0"), server_default="0")

    __table_args__ = (
        Index("uq_categoria_nombre", func.lower(nombre), unique=True),
        CheckConstraint("tarifa_iva BETWEEN 0 AND 100", name="ck_categoria_tarifa_iva"),
    )
