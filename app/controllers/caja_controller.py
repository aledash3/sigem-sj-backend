from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import obtener_sesion
from app.dependencias import requiere_roles
from app.models.rol import ADMINISTRADOR, CAJERO
from app.models.usuario import Usuario
from app.schemas.caja_schema import (
    Apertura,
    Arqueo,
    MovimientoEntrada,
    MovimientoRespuesta,
    ResumenTurno,
)
from app.schemas.error_schema import errores
from app.services import caja_service

router = APIRouter(prefix="/api/caja/turnos", tags=["Caja"])
Sesion = Annotated[Session, Depends(obtener_sesion)]
Operador = Annotated[Usuario, Depends(requiere_roles(CAJERO, ADMINISTRADOR))]
PERMISOS = {"e401": "Sin sesión válida", "e403": "Sin permiso para este turno"}
TURNO = {**PERMISOS, "e404": "Turno inexistente"}
ABIERTO = {**TURNO, "e409": "Turno cerrado"}


@router.post(
    "",
    status_code=201,
    summary="Abrir mi turno",
    responses=errores(**PERMISOS, e409="Ya existe un turno abierto", e422="Monto inválido"),
)
def abrir(datos: Apertura, sesion: Sesion, actor: Operador) -> ResumenTurno:
    """RF-CAJ-01 y 02. Un turno abierto por cajero o administrador autenticado."""
    return caja_service.abrir(sesion, datos, actor)


@router.get(
    "/{id_turno}",
    summary="Consultar el resumen del turno",
    responses=errores(**TURNO, e422="Identificador de turno inválido"),
)
def consultar(id_turno: int, sesion: Sesion, actor: Operador) -> ResumenTurno:
    """RF-CAJ-05 y 06. El titular y el administrador ven las ventas por medio y el efectivo esperado."""
    return caja_service.consultar(sesion, id_turno, actor)


@router.post(
    "/{id_turno}/movimientos",
    status_code=201,
    summary="Registrar un ingreso o egreso",
    responses=errores(**ABIERTO, e422="Tipo, monto o concepto inválido"),
)
def mover(
    id_turno: int, datos: MovimientoEntrada, sesion: Sesion, actor: Operador
) -> MovimientoRespuesta:
    """RF-CAJ-03 y 04. Solo movimientos manuales del titular. Ventas y abonos se registran en origen."""
    return caja_service.mover(sesion, id_turno, actor, datos)


@router.post(
    "/{id_turno}/cierre",
    summary="Confirmar el arqueo y cerrar el turno",
    responses=errores(**ABIERTO, e422="Conteo inválido o falta justificar el descuadre"),
)
def cerrar(id_turno: int, datos: Arqueo, sesion: Sesion, actor: Operador) -> ResumenTurno:
    """RF-CAJ-07 a 10. Solo el titular puede cerrar. El cierre es definitivo y queda en la bitácora."""
    return caja_service.cerrar(sesion, id_turno, actor, datos)
