"""Bitácora de acciones sensibles (DA-03, RNF-11), reutilizable por cualquier módulo:

    bitacora_service.registrar(sesion, usuario.id, "venta", "ANULAR", anterior, nuevo)

No confirma la transacción: el registro se guarda junto con la acción auditada o no se guarda.
"""

import json
from typing import Any

from sqlalchemy.orm import Session

from app.models.bitacora_auditoria import BitacoraAuditoria
from app.repositories import bitacora_repository


def _como_texto(detalle: Any) -> str | None:
    if detalle is None or isinstance(detalle, str):
        return detalle
    return json.dumps(detalle, default=str, ensure_ascii=False)


def registrar(sesion: Session, id_usuario: int, entidad: str, accion: str,
              anterior: Any = None, nuevo: Any = None) -> None:
    bitacora_repository.agregar(
        sesion,
        BitacoraAuditoria(
            id_usuario=id_usuario,
            entidad=entidad,
            accion=accion,
            detalle_anterior=_como_texto(anterior),
            detalle_nuevo=_como_texto(nuevo),
        ),
    )


def listar(sesion: Session, entidad: str | None, limite: int) -> list[BitacoraAuditoria]:
    return bitacora_repository.listar(sesion, entidad, limite)
