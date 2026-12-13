from sqlalchemy import CheckConstraint, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base

ADMINISTRADOR = "ADMINISTRADOR"
CAJERO = "CAJERO"
BODEGUERO = "BODEGUERO"
ROLES = (ADMINISTRADOR, CAJERO, BODEGUERO)


class Rol(Base):
    __tablename__ = "rol"

    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(20), unique=True)

    __table_args__ = (CheckConstraint(f"nombre IN {ROLES}", name="ck_rol_nombre"),)
