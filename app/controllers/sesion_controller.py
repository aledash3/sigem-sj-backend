from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import obtener_sesion
from app.dependencias import UsuarioActual
from app.schemas.error_schema import errores
from app.schemas.usuario_schema import (
    AdministradorInicialEntrada,
    SesionEntrada,
    SesionRespuesta,
    UsuarioRespuesta,
)
from app.services import sesion_service

router = APIRouter(prefix="/api/sesiones", tags=["Configuración · Sesiones"])
Sesion = Annotated[Session, Depends(obtener_sesion)]


@router.post(
    "",
    summary="Iniciar sesión",
    responses=errores(
        e401="Correo o contraseña incorrectos",
        e403="Cuenta desactivada",
        e422="Datos de entrada inválidos",
        e423="Cuenta bloqueada 15 minutos tras cinco intentos fallidos (RNF-10)",
    ),
)
def iniciar_sesion(datos: SesionEntrada, sesion: Sesion) -> SesionRespuesta:
    """Público. Copiar `access_token` en el botón **Authorize** de Swagger."""
    return sesion_service.iniciar_sesion(sesion, datos)


@router.post(
    "/administrador-inicial",
    summary="Crear el primer administrador",
    status_code=status.HTTP_201_CREATED,
    responses=errores(e409="Ya existe al menos un usuario", e422="Datos de entrada inválidos"),
)
def crear_administrador_inicial(datos: AdministradorInicialEntrada, sesion: Sesion) -> UsuarioRespuesta:
    """Público y de un solo uso: funciona solo con la base sin usuarios. Así cada integrante crea su
    administrador local sin publicar credenciales. Registra también los roles del sistema."""
    return sesion_service.crear_administrador_inicial(sesion, datos)


@router.get("/actual", summary="Consultar el usuario de la sesión", responses=errores(e401="Sin sesión válida"))
def usuario_actual(usuario: UsuarioActual) -> UsuarioRespuesta:
    """Cualquier rol autenticado."""
    return usuario
