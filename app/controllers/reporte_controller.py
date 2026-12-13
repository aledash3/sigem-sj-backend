from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.database import obtener_sesion
from app.dependencias import SoloAdministrador, requiere_roles
from app.models.rol import ADMINISTRADOR, CAJERO
from app.models.usuario import Usuario
from app.schemas.error_schema import errores
from app.schemas.reporte_schema import Formato, Reporte
from app.services import exportacion_service, reporte_service
from app.services.errores import SinPermiso

PDF = "application/pdf"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
ARCHIVO = {"schema": {"type": "string", "format": "binary"}}
router = APIRouter(
    prefix="/api/reportes",
    tags=["Reportes"],
    responses={
        200: {"content": {PDF: ARCHIVO, XLSX: ARCHIVO}},
        **errores(
            e401="Sin sesión válida", e403="Informe restringido", e422="Filtros o fechas inválidos"
        ),
    },
)
Sesion = Annotated[Session, Depends(obtener_sesion)]
Operador = Annotated[Usuario, Depends(requiere_roles(ADMINISTRADOR, CAJERO))]
Positivo = Annotated[int | None, Query(gt=0)]
Fecha = Annotated[date, Query(le=date(9998, 12, 31))]


def _salida(reporte: Reporte, formato: Formato, nombre: str):
    if formato == "json":
        return reporte
    contenido = (
        exportacion_service.pdf(reporte) if formato == "pdf" else exportacion_service.excel(reporte)
    )
    return Response(
        contenido,
        media_type=PDF if formato == "pdf" else XLSX,
        headers={"Content-Disposition": f'attachment; filename="{nombre}.{formato}"'},
    )


@router.get("/diario", summary="RF-REP-01 · Panel diario", response_model=Reporte)
def diario(
    sesion: Sesion, _: SoloAdministrador, dia: Fecha | None = None, formato: Formato = "json"
):
    """Ventas del día y alertas de stock y caducidad actuales. Por defecto usa hoy en Ecuador."""
    return _salida(reporte_service.diario(sesion, dia), formato, "diario")


@router.get("/inventario", summary="RF-REP-02 · Inventario por categoría", response_model=Reporte)
def inventario(
    sesion: Sesion, _: SoloAdministrador, id_categoria: Positivo = None, formato: Formato = "json"
):
    """Productos activos con existencias, costo unitario y valor. Solo administrador."""
    return _salida(reporte_service.inventario(sesion, id_categoria), formato, "inventario")


@router.get("/sin-movimiento", summary="RF-REP-03 · Productos sin ventas", response_model=Reporte)
def sin_movimiento(
    sesion: Sesion,
    _: SoloAdministrador,
    dias: Positivo = None,
    dia: Fecha | None = None,
    formato: Formato = "json",
):
    """Incluye productos sin ventas previas. Si se omite el umbral usa dias_sin_movimiento."""
    return _salida(reporte_service.sin_movimiento(sesion, dias, dia), formato, "sin-movimiento")


@router.get(
    "/ventas",
    summary="RF-REP-04 · Ventas y utilidad por producto y categoría",
    response_model=Reporte,
)
def ventas(
    desde: Fecha, hasta: Fecha, sesion: Sesion, _: SoloAdministrador, formato: Formato = "json"
):
    """Suma los importes de cada línea confirmada con su descuento e IVA.

    La utilidad bruta es la base sin IVA menos el costo histórico. Las fechas son inclusivas.
    """
    return _salida(reporte_service.ventas_producto(sesion, desde, hasta), formato, "ventas")


@router.get("/horarios", summary="RF-REP-05 · Ventas por día y hora", response_model=Reporte)
def horarios(
    desde: Fecha, hasta: Fecha, sesion: Sesion, _: SoloAdministrador, formato: Formato = "json"
):
    """Número de ventas e importe por día de la semana y hora de Ecuador."""
    return _salida(reporte_service.horarios(sesion, desde, hasta), formato, "horarios")


@router.get("/cierres", summary="RF-REP-06 · Cierres de caja y anulaciones", response_model=Reporte)
def cierres(
    desde: Fecha,
    hasta: Fecha,
    sesion: Sesion,
    actor: Operador,
    id_cajero: Positivo = None,
    formato: Formato = "json",
):
    """El cajero ve sus cierres y el administrador puede consultar todos o filtrar por cajero.

    Los fiados anulados antes del cierre se excluyen del subtotal. Las anulaciones posteriores
    conservan el arqueo original. Ambas se muestran en la sección de anulaciones.
    """
    if actor.rol.nombre != ADMINISTRADOR:
        if id_cajero is not None and id_cajero != actor.id:
            raise SinPermiso("Solo puede consultar sus propios cierres.")
        id_cajero = actor.id
    return _salida(reporte_service.cierres(sesion, desde, hasta, id_cajero), formato, "cierres")


@router.get(
    "/clientes-frecuentes",
    summary="RF-REP-07 · Clientes por monto de compras",
    response_model=Reporte,
)
def clientes(
    desde: Fecha,
    hasta: Fecha,
    sesion: Sesion,
    _: SoloAdministrador,
    minimo_visitas: Positivo = None,
    formato: Formato = "json",
):
    """Número de compras en el período. El mínimo predeterminado viene de compras_cliente_frecuente."""
    return _salida(
        reporte_service.frecuentes(sesion, desde, hasta, minimo_visitas), formato, "clientes"
    )


@router.get("/mensual", summary="RF-REP-08 · Resumen para contabilidad", response_model=Reporte)
def mensual(
    anio: Annotated[int, Query(ge=1900, le=9998)],
    mes: Annotated[int, Query(ge=1, le=12)],
    sesion: Sesion,
    _: SoloAdministrador,
    formato: Formato = "json",
):
    """Base imponible, IVA y ventas por comprobante junto con compras por proveedor."""
    return _salida(reporte_service.mensual(sesion, anio, mes), formato, "mensual")
