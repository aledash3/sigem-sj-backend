from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status
from sqlalchemy.orm import Session

from app.database import obtener_sesion
from app.dependencias import UsuarioActual, requiere_roles
from app.models.rol import ADMINISTRADOR, BODEGUERO
from app.models.usuario import Usuario
from app.schemas.error_schema import errores
from app.schemas.proveedor_schema import (
    PedidoEntrada,
    PedidoEstadoEntrada,
    PedidoRespuesta,
)
from app.services import pedido_service

router = APIRouter(
    prefix="/api/pedidos",
    tags=["Proveedores · Pedidos"],
    responses=errores(e422="Filtros, intervalo o identificador de pedido inválidos"),
)
Sesion = Annotated[Session, Depends(obtener_sesion)]
Gestion = Annotated[Usuario, Depends(requiere_roles(ADMINISTRADOR, BODEGUERO))]
PERMISOS = {
    "e401": "Sin sesión válida",
    "e403": "Requiere rol ADMINISTRADOR o BODEGUERO",
}
PEDIDO = {**PERMISOS, "e404": "Pedido inexistente"}


@router.get("", summary="Consultar pedidos", responses=errores(e401="Sin sesión válida"))
def buscar(
    sesion: Sesion,
    _: UsuarioActual,
    id_proveedor: int | None = Query(default=None, gt=0),
    desde: date | None = None,
    hasta: date | None = None,
    estado: Annotated[
        str | None, Query(pattern="^(PENDIENTE|RECIBIDO|CANCELADO)$")
    ] = None,
) -> list[PedidoRespuesta]:
    """RF-PROV-04. Filtros por proveedor, rango de fechas y estado."""
    return pedido_service.buscar(sesion, id_proveedor, desde, hasta, estado)


@router.get(
    "/{id_pedido}",
    summary="Consultar pedido",
    responses=errores(e401="Sin sesión válida", e404="Pedido inexistente"),
)
def obtener(id_pedido: Annotated[int, Path(gt=0)], sesion: Sesion, _: UsuarioActual) -> PedidoRespuesta:
    """Consulta las líneas y el estado de un pedido con cualquier sesión válida."""
    return pedido_service.obtener(sesion, id_pedido)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Registrar pedido",
    responses=errores(**PERMISOS, e404="Proveedor o producto inexistente", e409="Proveedor inactivo", e422="Datos inválidos"),
)
def registrar(
    datos: PedidoEntrada, sesion: Sesion, actor: Gestion
) -> PedidoRespuesta:
    """RF-PROV-03. El pedido nace PENDIENTE y no modifica el stock."""
    return pedido_service.registrar(sesion, datos, actor)


@router.patch(
    "/{id_pedido}/estado",
    summary="Cambiar estado del pedido",
    responses=errores(**PEDIDO, e409="El pedido ya no está pendiente", e422="Estado inválido"),
)
def cambiar_estado(
    id_pedido: Annotated[int, Path(gt=0)],
    datos: PedidoEstadoEntrada,
    sesion: Sesion,
    actor: Gestion,
) -> PedidoRespuesta:
    """RF-PROV-04. Solo PENDIENTE puede pasar a RECIBIDO o CANCELADO."""
    return pedido_service.cambiar_estado(sesion, id_pedido, datos, actor)
