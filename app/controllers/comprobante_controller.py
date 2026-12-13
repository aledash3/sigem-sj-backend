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
POR_ID = {**SESION, "e404": "Comprobante inexistente", "e422": "Identificador inválido"}


@router.get(
    "",
    summary="Listar comprobantes",
    responses=errores(**SESION, e422="Estado o límite inválido"),
)
def listar(
    sesion: Sesion,
    _: Vendedor,
    estado: Literal["PENDIENTE", "AUTORIZADO", "RECHAZADO", "ANULADO"] | None = None,
    limite: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[ComprobanteRespuesta]:
    """Filtra por estado de autorización. El límite de resultados admite de 1 a 500."""
    return comprobante_service.listar(sesion, estado, limite)


@router.post("/pendientes/envio", summary="Reintentar comprobantes pendientes", responses=errores(**SESION))
def enviar_pendientes(sesion: Sesion, _: Vendedor) -> list[ComprobanteRespuesta]:
    """Reintenta el envío simulado de hasta 50 comprobantes con sus claves originales."""
    return comprobante_service.enviar_pendientes(sesion)


@router.get("/{id_comprobante}", summary="Consultar un comprobante", responses=errores(**POR_ID))
def obtener(id_comprobante: int, sesion: Sesion, _: Vendedor) -> ComprobanteRespuesta:
    """Consulta el estado, los intentos y el resultado de la autorización simulada."""
    return comprobante_service.obtener(sesion, id_comprobante)


@router.get(
    "/{id_comprobante}/xml",
    summary="Descargar el XML",
    response_class=Response,
    responses={
        200: {
            "description": "Factura en formato XML",
            "content": {"application/xml": {"schema": {"type": "string"}}},
        },
        **errores(**POR_ID),
    },
)
def xml(id_comprobante: int, sesion: Sesion, _: Vendedor) -> Response:
    """Devuelve el XML almacenado. La descarga no inicia otro envío al SRI."""
    comprobante = comprobante_service.obtener(sesion, id_comprobante)
    return Response(comprobante.xml, media_type="application/xml")


@router.post("/{id_comprobante}/envio", summary="Enviar o reenviar al SRI",
             responses=errores(**POR_ID, e409="Ya no está pendiente"))
def enviar(id_comprobante: int, sesion: Sesion, _: Vendedor) -> ComprobanteRespuesta:
    """Reintenta con la misma clave de acceso y el mismo número. En esta versión el SRI es simulado."""
    return comprobante_service.enviar(sesion, id_comprobante)
