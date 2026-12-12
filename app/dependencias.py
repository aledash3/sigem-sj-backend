"""Dependencias compartidas por todos los módulos (DA-03: el servidor decide los permisos).

Uso en un controlador:

    from app.dependencias import UsuarioActual, requiere_roles
    from app.models.rol import ADMINISTRADOR, CAJERO

    @router.post("", dependencies=[Depends(requiere_roles(ADMINISTRADOR, CAJERO))])
    def crear(..., usuario: UsuarioActual): ...
"""

from collections.abc import Callable
from typing import Annotated

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.database import obtener_sesion
from app.models.usuario import Usuario
from app.repositories import usuario_repository
from app.seguridad import leer_token
from app.services.errores import NoAutenticado, SinPermiso

esquema_bearer = HTTPBearer(auto_error=False, description="Token obtenido en POST /api/sesiones")


def obtener_usuario_actual(
    credencial: Annotated[HTTPAuthorizationCredentials | None, Depends(esquema_bearer)],
    sesion: Annotated[Session, Depends(obtener_sesion)],
) -> Usuario:
    if credencial is None:
        raise NoAutenticado("Debe iniciar sesión.")
    try:
        id_usuario = leer_token(credencial.credentials)
    except jwt.PyJWTError as error:
        raise NoAutenticado("La sesión no es válida o expiró.") from error
    usuario = usuario_repository.buscar_por_id(sesion, id_usuario)
    if usuario is None or not usuario.activo:
        raise NoAutenticado("La cuenta no existe o está desactivada.")
    return usuario


UsuarioActual = Annotated[Usuario, Depends(obtener_usuario_actual)]


def requiere_roles(*roles: str) -> Callable[[Usuario], Usuario]:
    def verificar(usuario: UsuarioActual) -> Usuario:
        if usuario.rol.nombre not in roles:
            raise SinPermiso(f"Operación permitida solo para: {', '.join(roles)}.")
        return usuario

    return verificar


SoloAdministrador = Annotated[Usuario, Depends(requiere_roles("ADMINISTRADOR"))]
