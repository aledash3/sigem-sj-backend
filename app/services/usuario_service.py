from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import transaccion
from app.models.rol import Rol
from app.models.usuario import Usuario
from app.repositories import usuario_repository
from app.schemas.usuario_schema import UsuarioCambios, UsuarioEntrada
from app.seguridad import cifrar_contrasena
from app.services import bitacora_service
from app.services.errores import Conflicto, ErrorNegocio, NoEncontrado


def _resumen(usuario: Usuario) -> dict:
    return {"nombre_completo": usuario.nombre_completo, "correo": usuario.correo,
            "rol": usuario.rol.nombre, "activo": usuario.activo}


def _rol(sesion: Session, nombre: str) -> Rol:
    rol = usuario_repository.buscar_rol(sesion, nombre)
    if rol is None:
        raise ErrorNegocio(f"El rol {nombre} no está registrado.")
    return rol


def _duplicado(error: IntegrityError) -> Conflicto:
    texto = str(error.orig).lower()
    if "cedula" in texto:
        return Conflicto("Ya existe un usuario con esa cédula.")
    if "correo" in texto:
        return Conflicto("Ya existe un usuario con ese correo.")
    raise error


def obtener(sesion: Session, id_usuario: int) -> Usuario:
    usuario = usuario_repository.buscar_por_id(sesion, id_usuario)
    if usuario is None:
        raise NoEncontrado("El usuario no existe.")
    return usuario


def listar(sesion: Session, solo_activos: bool) -> list[Usuario]:
    return usuario_repository.listar(sesion, solo_activos)


def listar_roles(sesion: Session) -> list[Rol]:
    return usuario_repository.listar_roles(sesion)


def registrar(sesion: Session, datos: UsuarioEntrada, actor: Usuario) -> Usuario:
    try:
        with transaccion(sesion):
            usuario = Usuario(
                rol=_rol(sesion, datos.rol),
                nombre_completo=datos.nombre_completo,
                cedula=datos.cedula,
                correo=datos.correo.lower(),
                hash_contrasena=cifrar_contrasena(datos.contrasena),
            )
            usuario_repository.guardar(sesion, usuario)
            bitacora_service.registrar(sesion, actor.id, "usuario", "CREAR", None, {"id": usuario.id, **_resumen(usuario)})
    except IntegrityError as error:
        raise _duplicado(error) from error
    return usuario


def editar(sesion: Session, id_usuario: int, datos: UsuarioCambios, actor: Usuario) -> Usuario:
    try:
        with transaccion(sesion):
            usuario = obtener(sesion, id_usuario)
            anterior = _resumen(usuario)
            if datos.rol is not None and datos.rol != usuario.rol.nombre:
                if usuario.id == actor.id:
                    raise ErrorNegocio("No puede cambiar su propio rol.")
                usuario.rol = _rol(sesion, datos.rol)
            if datos.nombre_completo is not None:
                usuario.nombre_completo = datos.nombre_completo
            if datos.correo is not None:
                usuario.correo = datos.correo.lower()
            if datos.contrasena is not None:
                usuario.hash_contrasena = cifrar_contrasena(datos.contrasena)
            sesion.flush()
            bitacora_service.registrar(sesion, actor.id, "usuario", "EDITAR", anterior, _resumen(usuario))
    except IntegrityError as error:
        raise _duplicado(error) from error
    return usuario


def desactivar(sesion: Session, id_usuario: int, actor: Usuario) -> Usuario:
    with transaccion(sesion):
        usuario = obtener(sesion, id_usuario)
        if usuario.id == actor.id:
            raise ErrorNegocio("No puede desactivar su propia cuenta.")
        if not usuario.activo:
            return usuario
        usuario.activo = False
        bitacora_service.registrar(sesion, actor.id, "usuario", "DESACTIVAR", {"id": usuario.id, "activo": True},
                                   {"id": usuario.id, "activo": False})
    return usuario
