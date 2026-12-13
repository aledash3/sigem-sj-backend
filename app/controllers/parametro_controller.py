from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import obtener_sesion
from app.dependencias import SoloAdministrador, UsuarioActual
from app.schemas.error_schema import errores
from app.schemas.parametro_schema import (
    BitacoraRespuesta,
    IvaCategoriaEntrada,
    IvaCategoriaRespuesta,
    ParametroRespuesta,
    ParametrosEntrada,
)
from app.services import bitacora_service, parametro_service

router = APIRouter(prefix="/api", tags=["Configuración · Parámetros y bitácora"])
Sesion = Annotated[Session, Depends(obtener_sesion)]
PERMISOS = {"e401": "Sin sesión válida", "e403": "Requiere rol ADMINISTRADOR"}


@router.get("/parametros", summary="Listar parámetros", responses=errores(e401="Sin sesión válida"))
def listar(sesion: Sesion, _: UsuarioActual) -> list[ParametroRespuesta]:
    """Cualquier rol autenticado (RF-CF-07)."""
    return parametro_service.listar(sesion)


@router.patch("/parametros", summary="Configurar parámetros del negocio",
              responses=errores(**PERMISOS, e422="Datos inválidos"))
def actualizar(datos: ParametrosEntrada, sesion: Sesion, actor: SoloAdministrador) -> list[ParametroRespuesta]:
    """Rol: ADMINISTRADOR. Crea o actualiza datos del negocio, numeración y umbrales de caducidad,
    mora y frecuencia (RF-CF-05, RF-CF-07). Cada cambio queda en la bitácora."""
    return parametro_service.actualizar(sesion, datos.parametros, actor)


@router.patch("/categorias/{id_categoria}/iva", summary="Configurar IVA por categoría",
              responses=errores(**PERMISOS, e404="La categoría no existe", e422="Tarifa inválida"))
def configurar_iva(id_categoria: int, datos: IvaCategoriaEntrada, sesion: Sesion,
                   actor: SoloAdministrador) -> IvaCategoriaRespuesta:
    """Rol: ADMINISTRADOR. Guarda la tarifa en la categoría para que la hereden los productos nuevos
    y la aplica a los productos existentes (RF-CF-05)."""
    return parametro_service.configurar_iva(sesion, id_categoria, datos.tarifa_iva, actor)


@router.get(
    "/bitacora",
    summary="Consultar la bitácora de auditoría",
    responses=errores(**PERMISOS, e422="El límite debe ser un entero entre 1 y 1000"),
)
def bitacora(
    sesion: Sesion,
    _: SoloAdministrador,
    entidad: Annotated[str | None, Query(examples=["producto"])] = None,
    limite: Annotated[int, Query(ge=1, le=1000)] = 100,
) -> list[BitacoraRespuesta]:
    """Rol: ADMINISTRADOR. Registro inmutable de acciones sensibles (RNF-11)."""
    return bitacora_service.listar(sesion, entidad, limite)
