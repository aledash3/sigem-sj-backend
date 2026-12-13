from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response, status
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.database import obtener_sesion
from app.dependencias import SoloAdministrador, requiere_roles
from app.models.rol import ADMINISTRADOR, CAJERO
from app.models.usuario import Usuario
from app.schemas.error_schema import errores
from app.schemas.venta_schema import (
    AnulacionEntrada,
    CarritoEntrada,
    CotizacionRespuesta,
    TotalesTurno,
    VentaEntrada,
    VentaRespuesta,
)
from app.services import venta_service

router = APIRouter(
    prefix="/api/ventas",
    tags=["Ventas"],
    responses=errores(e422="Filtros o identificadores de venta o turno inválidos"),
)
Sesion = Annotated[Session, Depends(obtener_sesion)]
Vendedor = Annotated[Usuario, Depends(requiere_roles(ADMINISTRADOR, CAJERO))]
SESION = {"e401": "Sin sesión válida", "e403": "Requiere rol CAJERO o ADMINISTRADOR"}


@router.post("/cotizacion", summary="Calcular el carrito sin confirmar",
             responses=errores(**SESION, e404="Producto inexistente", e422="Datos inválidos o producto desactivado"))
def cotizar(datos: CarritoEntrada, sesion: Sesion, _: Vendedor) -> CotizacionRespuesta:
    """RF-VEN-02 a 05. El cliente reenvía el carrito al cambiar cantidades o quitar líneas; el
    servidor calcula IVA, descuentos de promociones vigentes y total. No guarda ni reserva stock."""
    return venta_service.cotizar(sesion, datos)


@router.post(
    "",
    summary="Confirmar y cobrar una venta",
    status_code=status.HTTP_201_CREATED,
    responses={
        200: {"description": "Reenvío del mismo id_origen: se devuelve la venta original sin cobrar otra vez",
              "model": VentaRespuesta},
        **errores(**SESION, e404="Producto inexistente",
                  e409="Stock insuficiente, crédito no disponible, turno inválido o id_origen de otra venta",
                  e422="Datos inválidos, pago insuficiente o falta configuración para facturar"),
    },
)
def registrar(datos: VentaEntrada, sesion: Sesion, cajero: Vendedor, respuesta: Response) -> VentaRespuesta:
    """RF-VEN-06 a 11. Efectivo exige monto_recibido; transferencia y QR exigen referencia y
    pago_verificado; fiado exige id_cliente. Con solicita_factura se genera el XML y se simula
    el envío al SRI. Si falla la conexión, la venta se confirma y la factura queda PENDIENTE."""
    venta, creada = venta_service.registrar(sesion, datos, cajero)
    if not creada:
        respuesta.status_code = status.HTTP_200_OK
    return venta


@router.get("", summary="Listar ventas", responses=errores(**SESION))
def listar(
    sesion: Sesion,
    _: Vendedor,
    desde: date | None = None,
    hasta: date | None = None,
    id_turno: int | None = None,
    estado: Literal["CONFIRMADA", "ANULADA"] | None = None,
    limite: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[VentaRespuesta]:
    """Filtra los cobros por fechas, turno o estado. Devuelve hasta 100 ventas por defecto."""
    return venta_service.listar(sesion, desde, hasta, id_turno, estado, limite)


@router.get("/turnos/{id_turno}/totales", summary="Totales de un turno por medio de pago",
            responses=errores(**SESION))
def totales_turno(id_turno: int, sesion: Sesion, _: Vendedor) -> TotalesTurno:
    """Lectura para Caja (#5) y Reportes (#7). Las ventas anuladas se informan aparte."""
    return venta_service.totales_turno(sesion, id_turno)


@router.get("/{id_venta}", summary="Consultar una venta", responses=errores(**SESION, e404="No existe"))
def obtener(id_venta: int, sesion: Sesion, _: Vendedor) -> VentaRespuesta:
    """El cajero o administrador consulta las líneas, los importes y el estado de la venta."""
    return venta_service.obtener(sesion, id_venta)


@router.get(
    "/{id_venta}/ticket",
    summary="Ticket para imprimir",
    response_class=Response,
    responses={
        200: {
            "description": "Ticket de venta en texto plano",
            "content": {"text/plain": {"schema": {"type": "string"}}},
        },
        **errores(**SESION, e404="Venta inexistente"),
    },
)
def ticket(id_venta: int, sesion: Sesion, _: Vendedor) -> PlainTextResponse:
    """RF-VEN-09. Texto de 40 columnas para la impresora térmica."""
    return PlainTextResponse(venta_service.ticket(sesion, id_venta))


@router.post(
    "/{id_venta}/anulacion",
    summary="Anular una venta",
    responses=errores(e401="Sin sesión válida", e403="Requiere rol ADMINISTRADOR", e404="No existe",
                      e409="La venta ya estaba anulada", e422="Falta el motivo"),
)
def anular(id_venta: int, datos: AnulacionEntrada, sesion: Sesion, administrador: SoloAdministrador) -> VentaRespuesta:
    """RF-VEN-12 y 13. Repone las unidades al inventario y registra la bitácora una sola vez."""
    return venta_service.anular(sesion, id_venta, datos.motivo, administrador)
