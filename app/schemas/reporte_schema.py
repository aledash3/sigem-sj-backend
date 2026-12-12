from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

Formato = Literal["json", "pdf", "xlsx"]
Fila = dict[str, str | Decimal | int | None]


class Reporte(BaseModel):
    """Las tres salidas comparten filas, totales y avisos de fuentes pendientes."""

    titulo: str
    periodo: str
    totales: dict[str, Decimal | int] = Field(default_factory=dict)
    secciones: dict[str, list[Fila]] = Field(default_factory=dict)
    avisos: list[str] = Field(default_factory=list)
