from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, event, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class BitacoraAuditoria(Base):
    """Registro inmutable de acciones sensibles (RNF-11): solo se insertan filas."""

    __tablename__ = "bitacora_auditoria"

    id: Mapped[int] = mapped_column(primary_key=True)
    id_usuario: Mapped[int] = mapped_column(ForeignKey("usuario.id"))
    entidad: Mapped[str] = mapped_column(String(60))
    accion: Mapped[str] = mapped_column(String(60))
    detalle_anterior: Mapped[str | None] = mapped_column(Text)
    detalle_nuevo: Mapped[str | None] = mapped_column(Text)
    fecha_hora: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


@event.listens_for(BitacoraAuditoria, "before_update")
@event.listens_for(BitacoraAuditoria, "before_delete")
def _impedir_cambios(*_):
    raise PermissionError("La bitácora de auditoría no admite cambios ni borrados.")
