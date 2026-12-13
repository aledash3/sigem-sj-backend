from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.database import obtener_sesion
from app.dependencias import requiere_roles
from app.models.rol import ADMINISTRADOR, CAJERO
from app.models.usuario import Usuario
from app.schemas.error_schema import errores
from app.schemas.venta_schema import ComprobanteRespuesta
from app.services import comprobante_service

router = APIRouter(prefix="/api/comprobantes", tags=["Ventas · Comprobantes SRI"])
Sesion = Annotated[Session, Depends(obtener_sesion)]
Vendedor = Annotated[Usuario, Depends(requiere_roles(ADMINISTRADOR, CAJERO))]
SESION = {"e401": "Sin sesión válida", "e403": "Requiere rol CAJERO o ADMINISTRADOR"}


@router.get("", summary="Listar comprobantes", responses=errores(**SESION))
def listar(
    sesion: Sesion,
    _: Vendedor,
    estado: Literal["PENDIENTE", "AUTORIZADO", "RECHAZADO", "ANULADO"] | None = None,
    limite: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[ComprobanteRespuesta]:
    return comprobante_service.listar(sesion, estado, limite)


@router.post("/pendientes/envio", summary="Reintentar todos los pendientes", responses=errores(**SESION))
def enviar_pendientes(sesion: Sesion, _: Vendedor) -> list[ComprobanteRespuesta]:
    return comprobante_service.enviar_pendientes(sesion)


@router.get("/{id_comprobante}", summary="Consultar un comprobante", responses=errores(**SESION, e404="No existe"))
def obtener(id_comprobante: int, sesion: Sesion, _: Vendedor) -> ComprobanteRespuesta:
    return comprobante_service.obtener(sesion, id_comprobante)


@router.get("/{id_comprobante}/xml", summary="Descargar el XML", response_class=Response,
            responses=errores(**SESION, e404="No existe"))
def xml(id_comprobante: int, sesion: Sesion, _: Vendedor) -> Response:
    comprobante = comprobante_service.obtener(sesion, id_comprobante)
    return Response(comprobante.xml, media_type="application/xml")


@router.post("/{id_comprobante}/envio", summary="Enviar o reenviar al SRI",
             responses=errores(**SESION, e404="No existe", e409="Ya no está pendiente"))
def enviar(id_comprobante: int, sesion: Sesion, _: Vendedor) -> ComprobanteRespuesta:
    """Reintenta con la misma clave de acceso y el mismo número. En esta versión el SRI es simulado."""
    return comprobante_service.enviar(sesion, id_comprobante)
