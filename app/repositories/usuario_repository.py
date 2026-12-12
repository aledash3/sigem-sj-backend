from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.rol import Rol
from app.models.usuario import Usuario


def buscar_por_id(sesion: Session, id_usuario: int) -> Usuario | None:
    return sesion.get(Usuario, id_usuario)


def buscar_por_correo(sesion: Session, correo: str) -> Usuario | None:
    return sesion.scalar(select(Usuario).where(func.lower(Usuario.correo) == correo.lower()))


def listar(sesion: Session, solo_activos: bool) -> list[Usuario]:
    consulta = select(Usuario).order_by(Usuario.id)
    if solo_activos:
        consulta = consulta.where(Usuario.activo.is_(True))
    return list(sesion.scalars(consulta))


def contar(sesion: Session) -> int:
    return sesion.scalar(select(func.count()).select_from(Usuario)) or 0


def guardar(sesion: Session, usuario: Usuario) -> None:
    sesion.add(usuario)
    sesion.flush()


def buscar_rol(sesion: Session, nombre: str) -> Rol | None:
    return sesion.scalar(select(Rol).where(Rol.nombre == nombre))


def listar_roles(sesion: Session) -> list[Rol]:
    return list(sesion.scalars(select(Rol).order_by(Rol.id)))


def guardar_rol(sesion: Session, rol: Rol) -> None:
    sesion.add(rol)
    sesion.flush()
