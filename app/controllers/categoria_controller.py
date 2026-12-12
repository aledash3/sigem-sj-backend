from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import obtener_sesion
from app.dependencias import SoloAdministrador, UsuarioActual
from app.schemas.categoria_schema import CategoriaEntrada, CategoriaRespuesta, ErrorCategoria
from app.services import categoria_service

router = APIRouter(prefix="/api/categorias", tags=["Categorías"])
Sesion = Annotated[Session, Depends(obtener_sesion)]


@router.get("", summary="Listar categorías por nombre", response_description="Categorías registradas")
def listar_categorias(sesion: Sesion, _: UsuarioActual) -> list[CategoriaRespuesta]:
    return categoria_service.listar_categorias(sesion)


@router.post(
    "",
    summary="Registrar una categoría",
    status_code=status.HTTP_201_CREATED,
    response_description="Categoría registrada",
    responses={
        401: {"model": ErrorCategoria, "description": "Sin sesión válida"},
        403: {"model": ErrorCategoria, "description": "Requiere rol ADMINISTRADOR"},
        409: {"model": ErrorCategoria, "description": "El nombre ya está registrado"},
        422: {"model": ErrorCategoria, "description": "Datos de entrada inválidos"},
    },
)
def crear_categoria(datos: CategoriaEntrada, sesion: Sesion, _: SoloAdministrador) -> CategoriaRespuesta:
    """Rol: ADMINISTRADOR. El nombre debe ser único, sin distinguir mayúsculas y minúsculas."""
    try:
        return categoria_service.crear_categoria(sesion, datos)
    except categoria_service.CategoriaRepetida as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
