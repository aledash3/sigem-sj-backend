from datetime import UTC, datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.rol import Rol


class Usuario(Base):
    __tablename__ = "usuario"

    id: Mapped[int] = mapped_column(primary_key=True)
    id_rol: Mapped[int] = mapped_column(ForeignKey("rol.id"))
    nombre_completo: Mapped[str] = mapped_column(String(120))
    cedula: Mapped[str] = mapped_column(String(10), unique=True)
    correo: Mapped[str] = mapped_column(String(120), unique=True)
    hash_contrasena: Mapped[str] = mapped_column(String(255))
    intentos_fallidos: Mapped[int] = mapped_column(default=0)
    bloqueado_hasta: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    activo: Mapped[bool] = mapped_column(default=True)

    rol: Mapped[Rol] = relationship(lazy="joined")

    __table_args__ = (CheckConstraint("intentos_fallidos >= 0", name="ck_usuario_intentos"),)

    def esta_bloqueado(self, ahora: datetime) -> bool:
        if self.bloqueado_hasta is None:
            return False
        hasta = self.bloqueado_hasta
        if hasta.tzinfo is None:  # SQLite no conserva la zona horaria
            hasta = hasta.replace(tzinfo=UTC)
        return hasta > ahora
