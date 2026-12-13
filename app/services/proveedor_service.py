from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import transaccion
from app.models.proveedor import Proveedor
from app.repositories import proveedor_repository
from app.schemas.proveedor_schema import ProveedorCambios, ProveedorEntrada
from app.services.errores import Conflicto, NoEncontrado


def _duplicado(error: IntegrityError) -> Conflicto:
    if "ruc" in str(error.orig).lower():
        return Conflicto("Ya existe un proveedor con ese RUC.")
    raise error


def obtener(sesion: Session, id_proveedor: int) -> Proveedor:
    proveedor = proveedor_repository.buscar_por_id(sesion, id_proveedor)
    if proveedor is None:
        raise NoEncontrado("El proveedor no existe.")
    return proveedor


def obtener_activo(sesion: Session, id_proveedor: int) -> Proveedor:
    proveedor = obtener(sesion, id_proveedor)
    if not proveedor.activo:
        raise Conflicto("El proveedor está inactivo.")
    return proveedor


def buscar(
    sesion: Session, texto: str | None, activo: bool | None
) -> list[Proveedor]:
    return proveedor_repository.buscar(sesion, texto, activo)


def registrar(sesion: Session, datos: ProveedorEntrada) -> Proveedor:
    """RF-PROV-01: el RUC es único y la validación de formato ocurre en el esquema."""
    try:
        with transaccion(sesion):
            proveedor = Proveedor(**datos.model_dump())
            proveedor_repository.guardar(sesion, proveedor)
    except IntegrityError as error:
        raise _duplicado(error) from error
    sesion.refresh(proveedor)
    return proveedor


def editar(
    sesion: Session, id_proveedor: int, datos: ProveedorCambios
) -> Proveedor:
    try:
        with transaccion(sesion):
            proveedor = obtener(sesion, id_proveedor)
            for campo, valor in datos.model_dump(exclude_unset=True).items():
                setattr(proveedor, campo, valor)
            sesion.flush()
    except IntegrityError as error:
        raise _duplicado(error) from error
    sesion.refresh(proveedor)
    return proveedor
