from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response, status
from sqlalchemy.orm import Session

from app.database import obtener_sesion
from app.dependencias import SoloAdministrador, UsuarioActual, requiere_roles
from app.models.rol import ADMINISTRADOR, BODEGUERO
from app.models.usuario import Usuario
from app.schemas.error_schema import errores
from app.schemas.inventario_schema import (
    AjusteEntrada,
    AjusteRespuesta,
    AlertasRespuesta,
    CodigoBarrasEntrada,
    EtiquetaEntrada,
    EtiquetaRespuesta,
    LoteRespuesta,
    MovimientoRespuesta,
    RecepcionEntrada,
    RecepcionRespuesta,
)
from app.schemas.producto_schema import ProductoRespuesta
from app.services import etiqueta_service, inventario_service

router = APIRouter(prefix="/api/inventario", tags=["Inventario"])
Sesion = Annotated[Session, Depends(obtener_sesion)]
Gestion = Annotated[Usuario, Depends(requiere_roles(ADMINISTRADOR, BODEGUERO))]
PERMISOS = {
    "e401": "Sin sesión válida",
    "e403": "Requiere rol ADMINISTRADOR o BODEGUERO",
}


@router.get(
    "/lotes",
    summary="Consultar lotes",
    responses=errores(e401="Sin sesión válida", e422="Filtros de lote inválidos"),
)
def lotes(
    sesion: Sesion,
    _: UsuarioActual,
    id_producto: int | None = Query(default=None, gt=0),
    solo_disponibles: bool = True,
    hasta: Annotated[
        date | None,
        Query(description="Solo lotes que caducan en esa fecha o antes"),
    ] = None,
) -> list[LoteRespuesta]:
    """RF-INV-02. Incluye cantidad, costo, caducidad y documentos de origen."""
    return inventario_service.listar_lotes(
        sesion, id_producto, solo_disponibles, hasta
    )


@router.get(
    "/kardex",
    summary="Consultar el kardex",
    responses=errores(e401="Sin sesión válida", e422="Rango de fechas inválido"),
)
def kardex(
    sesion: Sesion,
    _: UsuarioActual,
    id_producto: int | None = Query(default=None, gt=0),
    desde: date | None = None,
    hasta: date | None = None,
    tipo: Annotated[
        str | None,
        Query(pattern="^(ENTRADA|SALIDA|AJUSTE|REINTEGRO)$"),
    ] = None,
    limite: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[MovimientoRespuesta]:
    """RF-INV-05. La cantidad es positiva en entradas y negativa en salidas."""
    return inventario_service.kardex(
        sesion, id_producto, desde, hasta, tipo, limite
    )


@router.get(
    "/alertas",
    summary="Consultar alertas de stock y caducidad",
    responses=errores(e401="Sin sesión válida"),
)
def alertas(sesion: Sesion, _: UsuarioActual) -> AlertasRespuesta:
    """RF-INV-06 y 07. Usa el umbral `dias_aviso_caducidad` de Configuración."""
    return inventario_service.alertas(sesion)


@router.post(
    "/recepciones",
    status_code=status.HTTP_201_CREATED,
    summary="Confirmar una recepción",
    responses=errores(
        **PERMISOS,
        e404="Compra, pedido o producto inexistente",
        e409="Documento ya recibido, cancelado o lote repetido",
        e422="Caducidad faltante o inválida",
    ),
)
def recibir(
    datos: RecepcionEntrada, sesion: Sesion, actor: Gestion
) -> RecepcionRespuesta:
    """RF-INV-01. Aumenta el stock y crea lotes a partir de una compra o un pedido."""
    origen, id_documento, movimientos = inventario_service.recibir(
        sesion, datos, actor
    )
    return RecepcionRespuesta(
        origen=origen, id_documento=id_documento, movimientos=movimientos
    )


@router.post(
    "/ajustes",
    status_code=status.HTTP_201_CREATED,
    summary="Registrar un ajuste de inventario",
    responses=errores(
        e401="Sin sesión válida",
        e403="Requiere rol ADMINISTRADOR",
        e404="Producto inexistente",
        e409="Stock insuficiente o lote repetido",
        e422="Cantidad, motivo o caducidad inválidos",
    ),
)
def ajustar(
    datos: AjusteEntrada, sesion: Sesion, actor: SoloAdministrador
) -> AjusteRespuesta:
    """RF-INV-04. Solo el administrador; el motivo es obligatorio y queda en el kardex."""
    movimiento, stock = inventario_service.ajustar(sesion, datos, actor)
    return AjusteRespuesta(movimiento=movimiento, stock_actual=stock)


@router.patch(
    "/productos/{id_producto}/codigo-barras",
    summary="Asignar un código de barras",
    responses=errores(
        **PERMISOS,
        e404="Producto inexistente",
        e409="Código repetido o producto inactivo",
        e422="Código inválido",
    ),
)
def asignar_codigo_barras(
    id_producto: Annotated[int, Path(gt=0)],
    datos: CodigoBarrasEntrada,
    sesion: Sesion,
    actor: Gestion,
) -> ProductoRespuesta:
    """RF-INV-08. Si se omite el código, genera un EAN-13 interno único."""
    return inventario_service.asignar_codigo_barras(sesion, id_producto, datos, actor)


@router.post(
    "/etiquetas",
    status_code=status.HTTP_201_CREATED,
    summary="Generar etiquetas en JSON",
    responses=errores(
        **PERMISOS,
        e404="Producto inexistente",
        e409="Producto inactivo o código repetido",
        e422="Lista de productos o cantidad de copias inválida",
    ),
)
def etiquetas(
    datos: EtiquetaEntrada, sesion: Sesion, actor: Gestion
) -> list[EtiquetaRespuesta]:
    """RF-INV-08. Nombre, precio final con IVA y código de barras."""
    return inventario_service.etiquetas(sesion, datos, actor)


@router.post(
    "/etiquetas/pdf",
    status_code=status.HTTP_201_CREATED,
    summary="Generar etiquetas en PDF",
    response_class=Response,
    responses={
        201: {
            "description": "Etiquetas listas para imprimir",
            "content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}},
        },
        **errores(
            **PERMISOS,
            e404="Producto inexistente",
            e409="Producto inactivo o código repetido",
            e422="Lista de productos o cantidad de copias inválida",
        ),
    },
)
def etiquetas_pdf(
    datos: EtiquetaEntrada, sesion: Sesion, actor: Gestion
) -> Response:
    """Misma información que la versión JSON, lista para imprimir."""
    generadas = inventario_service.etiquetas(sesion, datos, actor)
    return Response(
        content=etiqueta_service.pdf(generadas),
        status_code=status.HTTP_201_CREATED,
        media_type="application/pdf",
        headers={"Content-Disposition": 'inline; filename="etiquetas.pdf"'},
    )
