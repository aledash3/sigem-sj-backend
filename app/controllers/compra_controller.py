from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status
from sqlalchemy.orm import Session

from app.database import obtener_sesion
from app.dependencias import SoloAdministrador, UsuarioActual, requiere_roles
from app.models.rol import ADMINISTRADOR, BODEGUERO
from app.models.usuario import Usuario
from app.schemas.error_schema import errores
from app.schemas.proveedor_schema import CompraEntrada, CompraRespuesta
from app.services import compra_service

router = APIRouter(
    prefix="/api/compras",
    tags=["Proveedores · Compras"],
    responses=errores(e422="Filtros, intervalo o identificador de compra inválidos"),
)
Sesion = Annotated[Session, Depends(obtener_sesion)]
Gestion = Annotated[Usuario, Depends(requiere_roles(ADMINISTRADOR, BODEGUERO))]
PERMISOS = {
    "e401": "Sin sesión válida",
    "e403": "Requiere rol ADMINISTRADOR o BODEGUERO",
}


@router.get("", summary="Consultar compras", responses=errores(e401="Sin sesión válida"))
def buscar(
    sesion: Sesion,
    _: UsuarioActual,
    id_proveedor: int | None = Query(default=None, gt=0),
    desde: date | None = None,
    hasta: date | None = None,
    estado_pago: Annotated[
        str | None, Query(pattern="^(PENDIENTE|PAGADA)$")
    ] = None,
) -> list[CompraRespuesta]:
    """RF-PROV-06. Historial por proveedor, fechas y estado de pago."""
    return compra_service.buscar(sesion, id_proveedor, desde, hasta, estado_pago)


@router.get(
    "/{id_compra}",
    summary="Consultar factura de compra",
    responses=errores(e401="Sin sesión válida", e404="Factura inexistente"),
)
def obtener(id_compra: Annotated[int, Path(gt=0)], sesion: Sesion, _: UsuarioActual) -> CompraRespuesta:
    """Consulta los detalles de la factura y los estados independientes de pago y recepción."""
    return compra_service.obtener(sesion, id_compra)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Registrar factura de compra",
    responses=errores(**PERMISOS, e404="Proveedor, pedido o producto inexistente", e409="Número repetido o proveedor inactivo", e422="Datos inválidos"),
)
def registrar(
    datos: CompraEntrada, sesion: Sesion, actor: Gestion
) -> CompraRespuesta:
    """RF-PROV-05. El subtotal y el total se calculan en el servidor. No mueve stock."""
    return compra_service.registrar(sesion, datos, actor)


@router.patch(
    "/{id_compra}/pago",
    summary="Registrar el pago de una factura",
    responses=errores(
        e401="Sin sesión válida",
        e403="Requiere rol ADMINISTRADOR",
        e404="Factura inexistente",
        e409="La factura ya está pagada",
    ),
)
def pagar(
    id_compra: Annotated[int, Path(gt=0)],
    sesion: Sesion,
    actor: SoloAdministrador,
) -> CompraRespuesta:
    """RF-PROV-06. Marca la factura como PAGADA; la recepción sigue siendo independiente."""
    return compra_service.pagar(sesion, id_compra, actor)
