from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import obtener_sesion
from app.dependencias import SoloAdministrador, requiere_roles
from app.models.usuario import Usuario
from app.repositories import cliente_repository
from app.schemas.cliente_schema import (
    AbonoEntrada,
    ClienteEntrada,
    ClienteSalida,
    Compra,
    Ficha,
    Limite,
)
from app.services import cliente_service

router = APIRouter(
    prefix="/api/clientes",
    tags=["Clientes"],
    responses={
        401: {"description": "Sesión inválida"},
        403: {"description": "Rol o turno no autorizado"},
        404: {"description": "Cliente o turno inexistente"},
        409: {
            "description": "Identificación duplicada, límite insuficiente, abono excesivo o turno cerrado"
        },
        422: {"description": "Datos o intervalo inválidos"},
    },
)
Sesion = Annotated[Session, Depends(obtener_sesion)]
Operador = Annotated[Usuario, Depends(requiere_roles("ADMINISTRADOR", "CAJERO"))]


@router.post("", status_code=201, summary="Registrar cliente con identificación única")
def crear(datos: ClienteEntrada, sesion: Sesion, _: Operador) -> ClienteSalida:
    return cliente_service.registrar(sesion, datos)


@router.get("", summary="Buscar hasta 100 clientes por nombre o inicio de identificación")
def buscar(sesion: Sesion, _: Operador, q: str = Query("", max_length=150)) -> list[ClienteSalida]:
    return cliente_repository.buscar(sesion, q.strip())


@router.get("/{cliente_id}", summary="Consultar saldo, mora, movimientos y preferencias")
def ficha(cliente_id: int, sesion: Sesion, _: Operador) -> Ficha:
    return cliente_service.ficha(sesion, cliente_id)


@router.put("/{cliente_id}/limite", summary="Configurar límite de fiado como administrador")
def limite(
    cliente_id: int, datos: Limite, sesion: Sesion, actor: SoloAdministrador
) -> ClienteSalida:
    return cliente_service.cambiar_limite(sesion, cliente_id, datos.limite, actor)


@router.post(
    "/{cliente_id}/abonos",
    status_code=201,
    summary="Abonar en efectivo al fiado más antiguo y registrar en caja",
)
def abonar(cliente_id: int, datos: AbonoEntrada, sesion: Sesion, actor: Operador) -> Ficha:
    cliente_service.abonar(sesion, cliente_id, datos, actor)
    return cliente_service.ficha(sesion, cliente_id)


@router.get(
    "/{cliente_id}/compras", summary="Listar compras confirmadas entre fechas inclusivas de Ecuador"
)
def historial(
    cliente_id: int,
    sesion: Sesion,
    _: Operador,
    desde: date | None = None,
    hasta: date | None = None,
) -> list[Compra]:
    return cliente_service.historial(sesion, cliente_id, desde, hasta)
