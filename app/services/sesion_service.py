from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.config import obtener_configuracion
from app.database import transaccion
from app.models.rol import ADMINISTRADOR, ROLES, Rol
from app.models.usuario import Usuario
from app.repositories import usuario_repository
from app.schemas.usuario_schema import AdministradorInicialEntrada, SesionEntrada, SesionRespuesta
from app.seguridad import cifrar_contrasena, crear_token, verificar_contrasena
from app.services.errores import Conflicto, CuentaBloqueada, NoAutenticado, SinPermiso

CREDENCIALES_INCORRECTAS = "Correo o contraseña incorrectos."


def iniciar_sesion(sesion: Session, datos: SesionEntrada) -> SesionRespuesta:
    config = obtener_configuracion()
    ahora = datetime.now(UTC)
    with transaccion(sesion):
        usuario = usuario_repository.buscar_por_correo(sesion, datos.correo)
        if usuario is None:
            raise NoAutenticado(CREDENCIALES_INCORRECTAS)
        if not usuario.activo:
            raise SinPermiso("La cuenta está desactivada.")
        if usuario.esta_bloqueado(ahora):
            raise CuentaBloqueada("La cuenta está bloqueada temporalmente. Intente más tarde.")

        if verificar_contrasena(datos.contrasena, usuario.hash_contrasena):
            usuario.intentos_fallidos = 0
            usuario.bloqueado_hasta = None
            return SesionRespuesta(
                access_token=crear_token(usuario.id, usuario.rol.nombre),
                rol=usuario.rol.nombre,
                nombre_completo=usuario.nombre_completo,
            )

        # RNF-10: tras cinco fallos seguidos se bloquea la cuenta 15 minutos
        usuario.intentos_fallidos += 1
        if usuario.intentos_fallidos >= config.intentos_maximos:
            usuario.intentos_fallidos = 0
            usuario.bloqueado_hasta = ahora + timedelta(minutes=config.minutos_bloqueo)
    # El contador se confirma antes de responder con el error
    raise NoAutenticado(CREDENCIALES_INCORRECTAS)


def crear_administrador_inicial(sesion: Session, datos: AdministradorInicialEntrada) -> Usuario:
    """Primer acceso sin publicar credenciales: solo funciona mientras no exista ningún usuario.

    También registra los tres roles del sistema, que son un catálogo fijo (no datos de prueba).
    """
    with transaccion(sesion):
        if usuario_repository.contar(sesion) > 0:
            raise Conflicto("Ya existe un administrador. Solicite su cuenta al administrador.")
        for nombre in ROLES:
            if usuario_repository.buscar_rol(sesion, nombre) is None:
                usuario_repository.guardar_rol(sesion, Rol(nombre=nombre))
        usuario = Usuario(
            rol=usuario_repository.buscar_rol(sesion, ADMINISTRADOR),
            nombre_completo=datos.nombre_completo,
            cedula=datos.cedula,
            correo=datos.correo.lower(),
            hash_contrasena=cifrar_contrasena(datos.contrasena),
        )
        usuario_repository.guardar(sesion, usuario)
    return usuario
