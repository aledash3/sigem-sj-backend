from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import obtener_sesion
from app.dependencias import SoloAdministrador
from app.schemas.error_schema import errores
from app.schemas.usuario_schema import (
    RolRespuesta,
    UsuarioCambios,
    UsuarioEntrada,
    UsuarioRespuesta,
)
from app.services import usuario_service

router = APIRouter(prefix="/api/usuarios", tags=["Configuración · Usuarios"])
Sesion = Annotated[Session, Depends(obtener_sesion)]
PERMISOS = {"e401": "Sin sesión válida", "e403": "Requiere rol ADMINISTRADOR"}


@router.get("/roles", summary="Listar roles", responses=errores(**PERMISOS))
def listar_roles(sesion: Sesion, _: SoloAdministrador) -> list[RolRespuesta]:
    """Rol: ADMINISTRADOR."""
    return usuario_service.listar_roles(sesion)


@router.get(
    "", summary="Listar usuarios", responses=errores(**PERMISOS, e422="Filtro solo_activos inválido")
)
def listar(sesion: Sesion, _: SoloAdministrador, solo_activos: bool = False) -> list[UsuarioRespuesta]:
    """Rol: ADMINISTRADOR (RF-CF-01)."""
    return usuario_service.listar(sesion, solo_activos)


@router.post(
    "",
    summary="Registrar usuario",
    status_code=status.HTTP_201_CREATED,
    responses=errores(**PERMISOS, e409="Cédula o correo repetidos", e422="Datos inválidos"),
)
def registrar(datos: UsuarioEntrada, sesion: Sesion, actor: SoloAdministrador) -> UsuarioRespuesta:
    """Rol: ADMINISTRADOR. Asigna ADMINISTRADOR, CAJERO o BODEGUERO (RF-CF-01, RF-CF-02)."""
    return usuario_service.registrar(sesion, datos, actor)


@router.get(
    "/{id_usuario}",
    summary="Consultar usuario",
    responses=errores(**PERMISOS, e404="No existe", e422="Identificador de usuario inválido"),
)
def obtener(id_usuario: int, sesion: Sesion, _: SoloAdministrador) -> UsuarioRespuesta:
    """Rol: ADMINISTRADOR."""
    return usuario_service.obtener(sesion, id_usuario)


@router.patch(
    "/{id_usuario}",
    summary="Editar usuario",
    responses=errores(**PERMISOS, e404="No existe", e409="Correo repetido", e422="Datos inválidos"),
)
def editar(id_usuario: int, datos: UsuarioCambios, sesion: Sesion, actor: SoloAdministrador) -> UsuarioRespuesta:
    """Rol: ADMINISTRADOR. Cambia solo los campos enviados y lo registra en la bitácora (RF-CF-06)."""
    return usuario_service.editar(sesion, id_usuario, datos, actor)


@router.patch(
    "/{id_usuario}/desactivar",
    summary="Desactivar usuario",
    responses=errores(**PERMISOS, e404="No existe", e422="No puede desactivarse a sí mismo"),
)
def desactivar(id_usuario: int, sesion: Sesion, actor: SoloAdministrador) -> UsuarioRespuesta:
    """Rol: ADMINISTRADOR. No borra el registro; la cuenta deja de tener acceso (RF-CF-06)."""
    return usuario_service.desactivar(sesion, id_usuario, actor)
