"""Pruebas unitarias aisladas de sesion_service y usuario_service (sin base de datos).

La sesión de SQLAlchemy y los repositorios se reemplazan con unittest.mock.
"""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.rol import ADMINISTRADOR, ROLES, Rol
from app.models.usuario import Usuario
from app.schemas.usuario_schema import (
    AdministradorInicialEntrada,
    SesionEntrada,
    UsuarioCambios,
    UsuarioEntrada,
)
from app.services import sesion_service, usuario_service
from app.services.errores import (
    Conflicto,
    CuentaBloqueada,
    ErrorNegocio,
    NoAutenticado,
    NoEncontrado,
    SinPermiso,
)

REPO = "app.repositories.usuario_repository"
CONFIG = SimpleNamespace(intentos_maximos=5, minutos_bloqueo=15)
CREDENCIALES = SesionEntrada(correo="cajero@example.org", contrasena="Clave.Segura1")


def _usuario(id_usuario: int = 2, rol: str = "CAJERO", **cambios) -> Usuario:
    datos = {"nombre_completo": "Cajero de Prueba", "cedula": "1700000002", "correo": "cajero@example.org",
             "hash_contrasena": "hash", "intentos_fallidos": 0, "bloqueado_hasta": None, "activo": True}
    usuario = Usuario(rol=Rol(nombre=rol), **{**datos, **cambios})
    usuario.id = id_usuario
    return usuario


def _actor() -> Usuario:
    return _usuario(id_usuario=1, rol=ADMINISTRADOR, correo="admin@example.org")


def _duplicado(columna: str) -> IntegrityError:
    return IntegrityError("INSERT", {}, Exception(f"UNIQUE constraint failed: usuario.{columna}"))


@pytest.fixture
def sesion():
    return MagicMock()


@pytest.fixture(autouse=True)
def configuracion():
    with patch("app.services.sesion_service.obtener_configuracion", return_value=CONFIG):
        yield


@pytest.fixture
def bitacora():
    with patch("app.services.bitacora_service.registrar") as registrar:
        yield registrar


# ---------------------------------------------------------------- iniciar_sesion


def test_iniciar_sesion_correcta_reinicia_intentos_y_devuelve_token(sesion):
    usuario = _usuario(intentos_fallidos=3)
    with (patch(f"{REPO}.buscar_por_correo", return_value=usuario),
          patch("app.services.sesion_service.verificar_contrasena", return_value=True),
          patch("app.services.sesion_service.crear_token", return_value="token") as crear_token):
        respuesta = sesion_service.iniciar_sesion(sesion, CREDENCIALES)
    assert (respuesta.access_token, respuesta.rol) == ("token", "CAJERO")
    assert usuario.intentos_fallidos == 0 and usuario.bloqueado_hasta is None
    crear_token.assert_called_once_with(2, "CAJERO")
    sesion.commit.assert_called_once()


def test_iniciar_sesion_con_correo_inexistente(sesion):
    with patch(f"{REPO}.buscar_por_correo", return_value=None), pytest.raises(NoAutenticado):
        sesion_service.iniciar_sesion(sesion, CREDENCIALES)
    sesion.rollback.assert_called_once()


def test_iniciar_sesion_con_cuenta_desactivada(sesion):
    with (patch(f"{REPO}.buscar_por_correo", return_value=_usuario(activo=False)),
          pytest.raises(SinPermiso, match="desactivada")):
        sesion_service.iniciar_sesion(sesion, CREDENCIALES)


def test_iniciar_sesion_con_cuenta_bloqueada_no_verifica_la_clave(sesion):
    bloqueado = _usuario(bloqueado_hasta=datetime.now(UTC) + timedelta(minutes=10))
    with (patch(f"{REPO}.buscar_por_correo", return_value=bloqueado),
          patch("app.services.sesion_service.verificar_contrasena") as verificar,
          pytest.raises(CuentaBloqueada)):
        sesion_service.iniciar_sesion(sesion, CREDENCIALES)
    verificar.assert_not_called()


def test_clave_incorrecta_suma_un_intento_y_lo_confirma(sesion):
    usuario = _usuario(intentos_fallidos=2)
    with (patch(f"{REPO}.buscar_por_correo", return_value=usuario),
          patch("app.services.sesion_service.verificar_contrasena", return_value=False),
          pytest.raises(NoAutenticado)):
        sesion_service.iniciar_sesion(sesion, CREDENCIALES)
    assert usuario.intentos_fallidos == 3 and usuario.bloqueado_hasta is None
    # El contador se guarda aunque la respuesta sea un error
    sesion.commit.assert_called_once()


def test_quinto_fallo_bloquea_15_minutos(sesion):
    usuario = _usuario(intentos_fallidos=4)
    antes = datetime.now(UTC)
    with (patch(f"{REPO}.buscar_por_correo", return_value=usuario),
          patch("app.services.sesion_service.verificar_contrasena", return_value=False),
          pytest.raises(NoAutenticado)):
        sesion_service.iniciar_sesion(sesion, CREDENCIALES)
    assert usuario.intentos_fallidos == 0
    assert timedelta(minutes=14, seconds=59) < usuario.bloqueado_hasta - antes <= timedelta(minutes=15, seconds=1)


# ---------------------------------------------------- crear_administrador_inicial

ADMIN = AdministradorInicialEntrada(nombre_completo="Carmen Pillajo", cedula="1700000001",
                                    correo="Admin@Example.org", contrasena="Clave.Segura1")


def test_administrador_inicial_registra_roles_y_cifra_la_clave(sesion):
    roles: dict[str, Rol] = {}
    with (patch(f"{REPO}.contar", return_value=0),
          patch(f"{REPO}.buscar_rol", side_effect=lambda _s, nombre: roles.get(nombre)),
          patch(f"{REPO}.guardar_rol", side_effect=lambda _s, rol: roles.setdefault(rol.nombre, rol)),
          patch(f"{REPO}.guardar") as guardar,
          patch("app.services.sesion_service.cifrar_contrasena", return_value="$2b$12$hash")):
        usuario = sesion_service.crear_administrador_inicial(sesion, ADMIN)
    assert set(roles) == set(ROLES)
    assert usuario.rol.nombre == ADMINISTRADOR
    assert usuario.correo == "admin@example.org"
    assert usuario.hash_contrasena == "$2b$12$hash"
    guardar.assert_called_once_with(sesion, usuario)


def test_administrador_inicial_solo_si_no_hay_usuarios(sesion):
    with (patch(f"{REPO}.contar", return_value=1), patch(f"{REPO}.guardar") as guardar,
          pytest.raises(Conflicto)):
        sesion_service.crear_administrador_inicial(sesion, ADMIN)
    guardar.assert_not_called()


# ------------------------------------------------------------- usuario_service

NUEVO = UsuarioEntrada(nombre_completo="Bodeguero de Prueba", cedula="1700000003",
                       correo="Bodega@Example.org", contrasena="Clave.Segura1", rol="BODEGUERO")


def test_obtener_usuario_existente_e_inexistente(sesion):
    usuario = _usuario()
    with patch(f"{REPO}.buscar_por_id", return_value=usuario):
        assert usuario_service.obtener(sesion, 2) is usuario
    with patch(f"{REPO}.buscar_por_id", return_value=None), pytest.raises(NoEncontrado):
        usuario_service.obtener(sesion, 99)


def test_registrar_usuario_cifra_clave_y_audita(sesion, bitacora):
    with (patch(f"{REPO}.buscar_rol", return_value=Rol(nombre="BODEGUERO")),
          patch(f"{REPO}.guardar") as guardar,
          patch("app.services.usuario_service.cifrar_contrasena", return_value="hash-seguro")):
        usuario = usuario_service.registrar(sesion, NUEVO, _actor())
    assert usuario.correo == "bodega@example.org" and usuario.hash_contrasena == "hash-seguro"
    guardar.assert_called_once()
    _, id_actor, entidad, accion, anterior, nuevo = bitacora.call_args.args
    assert (id_actor, entidad, accion, anterior) == (1, "usuario", "CREAR", None)
    assert "hash" not in str(nuevo)


def test_registrar_con_rol_no_registrado(sesion, bitacora):
    with patch(f"{REPO}.buscar_rol", return_value=None), pytest.raises(ErrorNegocio, match="BODEGUERO"):
        usuario_service.registrar(sesion, NUEVO, _actor())
    bitacora.assert_not_called()


@pytest.mark.parametrize(("columna", "mensaje"), [("cedula", "cédula"), ("correo", "correo")])
def test_registrar_duplicado_responde_conflicto(sesion, bitacora, columna, mensaje):
    with (patch(f"{REPO}.buscar_rol", return_value=Rol(nombre="BODEGUERO")),
          patch(f"{REPO}.guardar", side_effect=_duplicado(columna)),
          patch("app.services.usuario_service.cifrar_contrasena", return_value="hash"),
          pytest.raises(Conflicto, match=mensaje)):
        usuario_service.registrar(sesion, NUEVO, _actor())
    sesion.rollback.assert_called_once()


def test_registrar_relanza_errores_de_integridad_desconocidos(sesion, bitacora):
    with (patch(f"{REPO}.buscar_rol", return_value=Rol(nombre="BODEGUERO")),
          patch(f"{REPO}.guardar", side_effect=_duplicado("otra_columna")),
          patch("app.services.usuario_service.cifrar_contrasena", return_value="hash"),
          pytest.raises(IntegrityError)):
        usuario_service.registrar(sesion, NUEVO, _actor())


def test_editar_cambia_datos_y_guarda_antes_y_despues(sesion, bitacora):
    usuario = _usuario()
    cambios = UsuarioCambios(nombre_completo="Nombre Nuevo", correo="NUEVO@example.org",
                             contrasena="Otra.Clave2", rol="BODEGUERO")
    with (patch(f"{REPO}.buscar_por_id", return_value=usuario),
          patch(f"{REPO}.buscar_rol", return_value=Rol(nombre="BODEGUERO")),
          patch("app.services.usuario_service.cifrar_contrasena", return_value="hash-nuevo")):
        usuario_service.editar(sesion, 2, cambios, _actor())
    assert (usuario.nombre_completo, usuario.correo, usuario.rol.nombre, usuario.hash_contrasena) == (
        "Nombre Nuevo", "nuevo@example.org", "BODEGUERO", "hash-nuevo")
    anterior, nuevo = bitacora.call_args.args[4:]
    assert anterior["rol"] == "CAJERO" and nuevo["rol"] == "BODEGUERO"


def test_editar_sin_cambios_no_vuelve_a_cifrar(sesion, bitacora):
    with (patch(f"{REPO}.buscar_por_id", return_value=_usuario()),
          patch("app.services.usuario_service.cifrar_contrasena") as cifrar):
        usuario_service.editar(sesion, 2, UsuarioCambios(), _actor())
    cifrar.assert_not_called()


def test_administrador_no_cambia_su_propio_rol(sesion, bitacora):
    actor = _actor()
    with (patch(f"{REPO}.buscar_por_id", return_value=actor),
          pytest.raises(ErrorNegocio, match="propio rol")):
        usuario_service.editar(sesion, 1, UsuarioCambios(rol="CAJERO"), actor)
    assert actor.rol.nombre == ADMINISTRADOR
    bitacora.assert_not_called()


def test_editar_correo_repetido(sesion, bitacora):
    sesion.flush.side_effect = _duplicado("correo")
    with (patch(f"{REPO}.buscar_por_id", return_value=_usuario()),
          pytest.raises(Conflicto, match="correo")):
        usuario_service.editar(sesion, 2, UsuarioCambios(correo="admin@example.org"), _actor())


def test_desactivar_usuario_y_auditar(sesion, bitacora):
    usuario = _usuario()
    with patch(f"{REPO}.buscar_por_id", return_value=usuario):
        assert usuario_service.desactivar(sesion, 2, _actor()).activo is False
        usuario_service.desactivar(sesion, 2, _actor())
    bitacora.assert_called_once()
    assert bitacora.call_args.args[3:] == (
        "DESACTIVAR", {"id": 2, "activo": True}, {"id": 2, "activo": False}
    )


def test_no_se_desactiva_la_propia_cuenta(sesion, bitacora):
    actor = _actor()
    with patch(f"{REPO}.buscar_por_id", return_value=actor), pytest.raises(ErrorNegocio, match="propia cuenta"):
        usuario_service.desactivar(sesion, 1, actor)
    assert actor.activo is True


def test_listar_usuarios_y_roles_delegan_en_el_repositorio(sesion):
    with patch(f"{REPO}.listar", return_value=["u"]) as listar, patch(f"{REPO}.listar_roles", return_value=["r"]):
        assert usuario_service.listar(sesion, True) == ["u"]
        assert usuario_service.listar_roles(sesion) == ["r"]
    listar.assert_called_once_with(sesion, True)
