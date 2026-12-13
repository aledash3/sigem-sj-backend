from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.database import obtener_sesion
from app.dependencias import SoloAdministrador, UsuarioActual
from app.schemas.error_schema import errores
from app.schemas.producto_schema import (
    PrecioEntrada,
    ProductoCambios,
    ProductoEntrada,
    ProductoRespuesta,
)
from app.services import producto_service

router = APIRouter(
    prefix="/api/productos",
    tags=["Configuración · Productos"],
    responses=errores(e422="Filtros, código o identificador de producto inválidos"),
)
Sesion = Annotated[Session, Depends(obtener_sesion)]
PERMISOS = {"e401": "Sin sesión válida", "e403": "Requiere rol ADMINISTRADOR"}


@router.get("", summary="Buscar productos", responses=errores(e401="Sin sesión válida"))
def buscar(
    sesion: Sesion,
    _: UsuarioActual,
    texto: Annotated[str | None, Query(description="Parte del nombre o código exacto", examples=["leche"])] = None,
    id_categoria: int | None = None,
    solo_activos: bool = True,
) -> list[ProductoRespuesta]:
    """Cualquier rol autenticado (RF-VEN-01)."""
    return producto_service.buscar(sesion, texto, id_categoria, solo_activos)


@router.get(
    "/codigo-barras/{codigo}",
    summary="Buscar por código de barras",
    responses=errores(e401="Sin sesión válida", e404="No existe"),
)
def por_codigo_barras(codigo: str, sesion: Sesion, _: UsuarioActual) -> ProductoRespuesta:
    """Cualquier rol autenticado. Pensado para el lector de la caja."""
    return producto_service.obtener_por_codigo_barras(sesion, codigo)


@router.get("/{id_producto}", summary="Consultar producto", responses=errores(e401="Sin sesión válida", e404="No existe"))
def obtener(id_producto: int, sesion: Sesion, _: UsuarioActual) -> ProductoRespuesta:
    """Cualquier rol autenticado."""
    return producto_service.obtener(sesion, id_producto)


@router.post(
    "",
    summary="Registrar producto",
    status_code=status.HTTP_201_CREATED,
    responses=errores(**PERMISOS, e404="La categoría no existe", e409="Código repetido", e422="Datos inválidos"),
)
def registrar(datos: ProductoEntrada, sesion: Sesion, _: SoloAdministrador) -> ProductoRespuesta:
    """Rol: ADMINISTRADOR. Códigos interno y de barras únicos; montos no negativos (RF-CF-03, RN-CF-01)."""
    return producto_service.registrar(sesion, datos)


@router.patch(
    "/{id_producto}",
    summary="Editar producto",
    responses=errores(**PERMISOS, e404="No existe", e409="Código repetido", e422="Datos inválidos"),
)
def editar(id_producto: int, datos: ProductoCambios, sesion: Sesion, _: SoloAdministrador) -> ProductoRespuesta:
    """Rol: ADMINISTRADOR. El precio se cambia en PATCH /api/productos/{id}/precio."""
    return producto_service.editar(sesion, id_producto, datos)


@router.patch(
    "/{id_producto}/precio",
    summary="Cambiar precio de venta",
    responses=errores(**PERMISOS, e404="No existe", e422="Precio inválido o producto desactivado"),
)
def cambiar_precio(id_producto: int, datos: PrecioEntrada, sesion: Sesion, actor: SoloAdministrador) -> ProductoRespuesta:
    """Rol: ADMINISTRADOR. Otro rol recibe 403 y el precio no cambia. La bitácora guarda el precio
    anterior y el nuevo (RF-CF-04, RN-CF-02)."""
    return producto_service.cambiar_precio(sesion, id_producto, datos.precio_venta, actor)


@router.patch(
    "/{id_producto}/desactivar",
    summary="Desactivar producto",
    responses=errores(**PERMISOS, e404="No existe"),
)
def desactivar(id_producto: int, sesion: Sesion, actor: SoloAdministrador) -> ProductoRespuesta:
    """Rol: ADMINISTRADOR. Queda en la bitácora (RF-CF-04)."""
    return producto_service.desactivar(sesion, id_producto, actor)
