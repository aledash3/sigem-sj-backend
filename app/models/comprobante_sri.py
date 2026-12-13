from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.venta import Venta

PENDIENTE, AUTORIZADO, RECHAZADO, ANULADO = "PENDIENTE", "AUTORIZADO", "RECHAZADO", "ANULADO"
ESTADOS_SRI = (PENDIENTE, AUTORIZADO, RECHAZADO, ANULADO)


class ComprobanteSRI(Base):
    """Factura electrónica de una venta (RF-VEN-10 y 11).

    Se crea en la misma transacción que la venta en estado PENDIENTE y se envía después (DA-05):
    si el SRI no responde, el cobro ya quedó registrado y el reintento usa la misma clave de acceso.
    """

    __tablename__ = "comprobante_sri"

    id: Mapped[int] = mapped_column(primary_key=True)
    id_venta: Mapped[int] = mapped_column(ForeignKey("venta.id"), unique=True)
    establecimiento: Mapped[str] = mapped_column(String(3))
    punto_emision: Mapped[str] = mapped_column(String(3))
    secuencial: Mapped[int]
    clave_acceso: Mapped[str] = mapped_column(String(49), unique=True)
    tipo_identificacion: Mapped[str] = mapped_column(String(2))
    identificacion_comprador: Mapped[str] = mapped_column(String(13))
    razon_social_comprador: Mapped[str] = mapped_column(String(300))
    correo_comprador: Mapped[str | None] = mapped_column(String(120))
    xml: Mapped[str] = mapped_column(Text)
    estado: Mapped[str] = mapped_column(String(10), default=PENDIENTE)
    intentos: Mapped[int] = mapped_column(default=0)
    ultimo_error: Mapped[str | None] = mapped_column(String(500))
    numero_autorizacion: Mapped[str | None] = mapped_column(String(49))
    fecha_autorizacion: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    simulado: Mapped[bool] = mapped_column(default=False)

    venta: Mapped[Venta] = relationship(back_populates="comprobante")

    __table_args__ = (
        UniqueConstraint("establecimiento", "punto_emision", "secuencial", name="uq_comprobante_numero"),
        CheckConstraint(f"estado IN {ESTADOS_SRI}", name="ck_comprobante_estado"),
    )

    @property
    def numero(self) -> str:
        return f"{self.establecimiento}-{self.punto_emision}-{self.secuencial:09d}"
