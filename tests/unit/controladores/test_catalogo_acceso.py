"""Contratos del catálogo, permisos y parámetros sin conectarse a PostgreSQL."""

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch, sentinel

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app import dependencias
from app.config import Configuracion
from app.controllers import categoria_controller as categorias
from app.controllers import parametro_controller as parametros
from app.controllers import producto_controller as productos
from app.controllers import usuario_controller as usuarios
from app.models.rol import ADMINISTRADOR, CAJERO
from app.services.errores import NoAutenticado, SinPermiso

DB, ACTOR, DATOS = sentinel.db, sentinel.actor, sentinel.datos


def configuracion(secreto):
    return Configuracion(
        _env_file=None,
        postgres_db="pruebas",
        postgres_host="localhost",
        postgres_port=5433,
        postgres_user="operador",
        postgres_password="clave@ficticia",
        jwt_secreto=secreto,
    )


def test_secreto_corto_no_se_completa_con_espacios():
    with pytest.raises(ValidationError, match="al menos 32"):
        configuracion(" " + "x" * 31 + " ")


def test_configuracion_acepta_limite_y_conserva_puerto_y_caracteres_especiales():
    url = configuracion("x" * 32).url_base_datos
    assert (url.host, url.port, url.database) == ("localhost", 5433, "pruebas")
    assert url.username == "operador"
    assert url.password == "clave@ficticia"
    assert url.password not in str(url)


def test_rol_requerido_rechaza_cajero_y_devuelve_administrador():
    verificar = dependencias.requiere_roles(ADMINISTRADOR)
    administrador = SimpleNamespace(rol=SimpleNamespace(nombre=ADMINISTRADOR))
    assert verificar(administrador) is administrador
    with pytest.raises(SinPermiso):
        verificar(SimpleNamespace(rol=SimpleNamespace(nombre=CAJERO)))


@pytest.mark.parametrize("usuario", [None, SimpleNamespace(activo=False)])
def test_sesion_valida_no_habilita_una_cuenta_ausente_o_inactiva(usuario):
    credencial = SimpleNamespace(credentials="token-de-prueba")
    with (
        patch.object(dependencias, "leer_token", return_value=5),
        patch.object(
            dependencias.usuario_repository, "buscar_por_id", return_value=usuario
        ) as buscar,
        pytest.raises(NoAutenticado),
    ):
        dependencias.obtener_usuario_actual(credencial, DB)
    buscar.assert_called_once_with(DB, 5)


def test_categoria_repetida_se_traduce_a_conflicto():
    error = categorias.categoria_service.CategoriaRepetida("nombre duplicado")
    with (
        patch.object(categorias.categoria_service, "crear_categoria", side_effect=error),
        pytest.raises(HTTPException) as captura,
    ):
        categorias.crear_categoria(DATOS, DB, ACTOR)
    assert captura.value.status_code == 409
    assert captura.value.detail == "nombre duplicado"
    assert captura.value.__cause__ is error


@pytest.mark.parametrize(
    "accion,entrada,metodo,argumentos",
    [
        (productos.buscar, (DB, ACTOR, "café", 6, False), "buscar", (DB, "café", 6, False)),
        (productos.por_codigo_barras, ("001", DB, ACTOR), "obtener_por_codigo_barras", (DB, "001")),
        (productos.obtener, (12, DB, ACTOR), "obtener", (DB, 12)),
        (productos.registrar, (DATOS, DB, ACTOR), "registrar", (DB, DATOS)),
        (productos.editar, (12, DATOS, DB, ACTOR), "editar", (DB, 12, DATOS)),
        (
            productos.cambiar_precio,
            (12, SimpleNamespace(precio_venta=Decimal("1.25")), DB, ACTOR),
            "cambiar_precio",
            (DB, 12, Decimal("1.25"), ACTOR),
        ),
        (productos.desactivar, (12, DB, ACTOR), "desactivar", (DB, 12, ACTOR)),
    ],
)
def test_catalogo_separa_codigo_id_precio_y_actor(accion, entrada, metodo, argumentos):
    with patch.object(productos.producto_service, metodo, autospec=True) as servicio:
        resultado = accion(*entrada)
    servicio.assert_called_once_with(*argumentos)
    assert resultado is servicio.return_value


def test_configurar_iva_cero_es_una_tarifa_valida():
    datos = SimpleNamespace(tarifa_iva=Decimal(0))
    with patch.object(parametros.parametro_service, "configurar_iva", autospec=True) as configurar:
        salida = parametros.configurar_iva(7, datos, DB, ACTOR)
    configurar.assert_called_once_with(DB, 7, Decimal(0), ACTOR)
    assert salida is configurar.return_value


def test_bitacora_pasa_entidad_y_limite_minimo():
    with patch.object(parametros.bitacora_service, "listar", autospec=True) as listar:
        salida = parametros.bitacora(DB, ACTOR, "producto", 1)
    listar.assert_called_once_with(DB, "producto", 1)
    assert salida is listar.return_value


@pytest.mark.parametrize(
    "accion,entrada,argumentos",
    [
        (usuarios.listar, (DB, ACTOR, True), (DB, True)),
        (usuarios.registrar, (DATOS, DB, ACTOR), (DB, DATOS, ACTOR)),
        (usuarios.editar, (42, DATOS, DB, ACTOR), (DB, 42, DATOS, ACTOR)),
        (usuarios.desactivar, (42, DB, ACTOR), (DB, 42, ACTOR)),
    ],
)
def test_usuario_afectado_es_distinto_del_administrador(accion, entrada, argumentos):
    with patch.object(usuarios.usuario_service, accion.__name__, autospec=True) as servicio:
        resultado = accion(*entrada)
    servicio.assert_called_once_with(*argumentos)
    assert resultado is servicio.return_value
