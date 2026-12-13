from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import obtener_sesion
from app.dependencias import SoloAdministrador, UsuarioActual
from app.schemas.error_schema import errores
from app.schemas.promocion_schema import PromocionEntrada, PromocionRespuesta
from app.services import promocion_service

router = APIRouter(
    prefix="/api/promociones",
    tags=["Ventas · Promociones"],
    responses=errores(e422="Filtro o identificador de promoción inválido"),
)
Sesion = Annotated[Session, Depends(obtener_sesion)]
PERMISOS = {"e401": "Sin sesión válida", "e403": "Requiere rol ADMINISTRADOR"}


@router.get("", summary="Listar promociones", responses=errores(e401="Sin sesión válida"))
def listar(sesion: Sesion, _: UsuarioActual, solo_vigentes: bool = True) -> list[PromocionRespuesta]:
    """Cualquier sesión puede consultar las promociones. Por defecto solo aparecen las vigentes."""
    return promocion_service.listar(sesion, solo_vigentes)


@router.post("", summary="Crear una promoción", status_code=status.HTTP_201_CREATED,
             responses=errores(**PERMISOS, e404="Producto o categoría inexistente", e422="Datos inválidos"))
def crear(datos: PromocionEntrada, sesion: Sesion, administrador: SoloAdministrador) -> PromocionRespuesta:
    """RF-VEN-05. Descuento porcentual sobre un producto o una categoría entre dos fechas
    (inclusive). Si varias aplican a la misma línea, se usa la de mayor porcentaje."""
    return promocion_service.crear(sesion, datos, administrador)


@router.patch("/{id_promocion}/desactivar", summary="Desactivar una promoción",
              responses=errores(**PERMISOS, e404="No existe"))
def desactivar(id_promocion: int, sesion: Sesion, administrador: SoloAdministrador) -> PromocionRespuesta:
    """El administrador retira la promoción de las próximas cotizaciones y ventas."""
    return promocion_service.desactivar(sesion, id_promocion, administrador)
