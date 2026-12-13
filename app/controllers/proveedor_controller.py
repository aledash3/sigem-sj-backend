from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status
from sqlalchemy.orm import Session

from app.database import obtener_sesion
from app.dependencias import UsuarioActual, requiere_roles
from app.models.rol import ADMINISTRADOR, BODEGUERO
from app.models.usuario import Usuario
from app.schemas.error_schema import errores
from app.schemas.proveedor_schema import (
    ProveedorCambios,
    ProveedorEntrada,
    ProveedorRespuesta,
)
from app.services import proveedor_service

router = APIRouter(
    prefix="/api/proveedores",
    tags=["Proveedores"],
    responses=errores(e422="Filtros o identificador de proveedor inválidos"),
)
Sesion = Annotated[Session, Depends(obtener_sesion)]
Gestion = Annotated[Usuario, Depends(requiere_roles(ADMINISTRADOR, BODEGUERO))]
PERMISOS = {
    "e401": "Sin sesión válida",
    "e403": "Requiere rol ADMINISTRADOR o BODEGUERO",
}


@router.get("", summary="Buscar proveedores", responses=errores(e401="Sin sesión válida"))
def buscar(
    sesion: Sesion,
    _: UsuarioActual,
    texto: Annotated[
        str | None,
        Query(
            max_length=150,
            description="Parte de la razón social o RUC exacto",
            examples=["Andina"],
        ),
    ] = None,
    activo: bool | None = None,
) -> list[ProveedorRespuesta]:
    """Cualquier sesión puede consultar el catálogo de proveedores."""
    return proveedor_service.buscar(sesion, texto, activo)


@router.get(
    "/{id_proveedor}",
    summary="Consultar proveedor",
    responses=errores(e401="Sin sesión válida", e404="No existe"),
)
def obtener(id_proveedor: Annotated[int, Path(gt=0)], sesion: Sesion, _: UsuarioActual) -> ProveedorRespuesta:
    """Cualquier usuario autenticado puede consultar los datos de contacto y el plazo de pago."""
    return proveedor_service.obtener(sesion, id_proveedor)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Registrar proveedor",
    responses=errores(**PERMISOS, e409="RUC repetido", e422="Datos inválidos"),
)
def registrar(
    datos: ProveedorEntrada, sesion: Sesion, _: Gestion
) -> ProveedorRespuesta:
    """RF-PROV-01 y 02. RUC único de 13 dígitos; plazo de pago no negativo."""
    return proveedor_service.registrar(sesion, datos)


@router.patch(
    "/{id_proveedor}",
    summary="Editar proveedor",
    responses=errores(**PERMISOS, e404="No existe", e409="RUC repetido", e422="Datos inválidos"),
)
def editar(
    id_proveedor: Annotated[int, Path(gt=0)],
    datos: ProveedorCambios,
    sesion: Sesion,
    _: Gestion,
) -> ProveedorRespuesta:
    """RF-PROV-02. Los campos omitidos conservan su valor; ninguno admite null."""
    return proveedor_service.editar(sesion, id_proveedor, datos)
