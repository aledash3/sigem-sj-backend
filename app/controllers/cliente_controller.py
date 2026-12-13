from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import obtener_sesion
from app.dependencias import SoloAdministrador, requiere_roles
from app.models.usuario import Usuario
from app.schemas.cliente_schema import (
    AbonoEntrada,
    ClienteEntrada,
    ClienteSalida,
    Compra,
    Ficha,
    Limite,
)
from app.schemas.error_schema import errores
from app.services import cliente_service

router = APIRouter(
    prefix="/api/clientes",
    tags=["Clientes"],
    responses=errores(
        e401="Sin sesión válida",
        e403="Rol o turno no autorizado",
        e422="Datos o filtros inválidos",
    ),
)
Sesion = Annotated[Session, Depends(obtener_sesion)]
Operador = Annotated[Usuario, Depends(requiere_roles("ADMINISTRADOR", "CAJERO"))]


@router.post(
    "",
    status_code=201,
    summary="Registrar cliente con identificación única",
    responses=errores(e409="La cédula o el RUC ya están registrados"),
)
def crear(datos: ClienteEntrada, sesion: Sesion, _: Operador) -> ClienteSalida:
    """El cajero o administrador registra un cliente con límite de fiado inicial de cero."""
    return cliente_service.registrar(sesion, datos)


@router.get("", summary="Buscar hasta 100 clientes por nombre o inicio de identificación")
def buscar(sesion: Sesion, _: Operador, q: str = Query("", max_length=150)) -> list[ClienteSalida]:
    """Busca por nombre o prefijo de identificación. Sin filtro devuelve hasta 100 clientes
    ordenados por nombre e identificador. Requiere rol de cajero o administrador.
    """
    return cliente_service.buscar(sesion, q)


@router.get(
    "/{cliente_id}",
    summary="Consultar saldo, mora, movimientos y preferencias",
    responses=errores(e404="Cliente inexistente"),
)
def ficha(cliente_id: int, sesion: Sesion, _: Operador) -> Ficha:
    """El cajero o administrador consulta la deuda, los abonos y los hábitos de compra."""
    return cliente_service.ficha(sesion, cliente_id)


@router.put(
    "/{cliente_id}/limite",
    summary="Configurar límite de fiado como administrador",
    responses=errores(e404="Cliente inexistente", e409="El límite es menor que la deuda actual"),
)
def limite(
    cliente_id: int, datos: Limite, sesion: Sesion, actor: SoloAdministrador
) -> ClienteSalida:
    """Solo el administrador puede modificar el límite. El cambio queda en la bitácora."""
    return cliente_service.cambiar_limite(sesion, cliente_id, datos.limite, actor)


@router.post(
    "/{cliente_id}/abonos",
    status_code=201,
    summary="Abonar en efectivo al fiado más antiguo y registrar en caja",
    responses=errores(
        e404="Cliente o turno inexistente", e409="Abono superior a la deuda o turno cerrado"
    ),
)
def abonar(cliente_id: int, datos: AbonoEntrada, sesion: Sesion, actor: Operador) -> Ficha:
    """Aplica el abono por antigüedad y registra un único ingreso en el turno propio abierto."""
    cliente_service.abonar(sesion, cliente_id, datos, actor)
    return cliente_service.ficha(sesion, cliente_id)


@router.get(
    "/{cliente_id}/compras",
    summary="Listar compras confirmadas entre fechas inclusivas de Ecuador",
    responses=errores(e404="Cliente inexistente", e422="Fechas inválidas o intervalo invertido"),
)
def historial(
    cliente_id: int,
    sesion: Sesion,
    _: Operador,
    desde: date | None = None,
    hasta: date | None = None,
) -> list[Compra]:
    """Permite filtrar por fecha inicial, final o ambas. Excluye las ventas anuladas."""
    return cliente_service.historial(sesion, cliente_id, desde, hasta)
