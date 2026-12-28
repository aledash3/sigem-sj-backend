"""Pruebas unitarias aisladas de categoría, producto y parámetros (sin base de datos)."""

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.categoria import Categoria
from app.models.parametro_sistema import ParametroSistema
from app.models.producto import Producto
from app.schemas.categoria_schema import CategoriaEntrada
from app.schemas.parametro_schema import ParametroEntrada
from app.schemas.producto_schema import ProductoCambios, ProductoEntrada
from app.services import categoria_service, parametro_service, producto_service
from app.services.errores import Conflicto, ErrorNegocio, NoEncontrado

CATEGORIAS = "app.repositories.categoria_repository"
PRODUCTOS = "app.repositories.producto_repository"
PARAMETROS = "app.repositories.parametro_repository"
ACTOR = SimpleNamespace(id=1)


def _error_integridad(mensaje: str) -> IntegrityError:
    return IntegrityError("INSERT", {}, Exception(mensaje))


def _categoria(id_categoria: int = 1, tarifa: str = "15") -> Categoria:
    categoria = Categoria(nombre="Lácteos", tarifa_iva=Decimal(tarifa))
    categoria.id = id_categoria
    return categoria


def _producto(**cambios) -> Producto:
    datos = {"codigo_interno": "P01", "nombre": "Leche", "id_categoria": 1, "costo_unitario": Decimal("0.80"),
             "precio_venta": Decimal("1.10"), "unidad_medida": "unidad", "tarifa_iva": Decimal(0), "activo": True}
    producto = Producto(**{**datos, **cambios})
    producto.id = 1
    return producto


def _entrada_producto(**cambios) -> ProductoEntrada:
    return ProductoEntrada(**{"codigo_interno": "P01", "nombre": "Leche", "id_categoria": 1,
                              "precio_venta": "1.10", "unidad_medida": "unidad", **cambios})


@pytest.fixture
def sesion():
    return MagicMock()


@pytest.fixture
def bitacora():
    with patch("app.services.bitacora_service.registrar") as registrar:
        yield registrar


# ------------------------------------------------------------- categoria_service


def test_listar_categorias(sesion):
    with patch(f"{CATEGORIAS}.listar", return_value=["lacteos"]):
        assert categoria_service.listar_categorias(sesion) == ["lacteos"]


def test_crear_categoria_confirma_la_transaccion(sesion):
    with patch(f"{CATEGORIAS}.guardar") as guardar:
        categoria = categoria_service.crear_categoria(sesion, CategoriaEntrada(nombre="Bebidas"))
    assert categoria.nombre == "Bebidas"
    guardar.assert_called_once_with(sesion, categoria)
    sesion.commit.assert_called_once()


def test_crear_categoria_repetida(sesion):
    with (patch(f"{CATEGORIAS}.guardar", side_effect=_error_integridad("uq_categoria_nombre")),
          pytest.raises(categoria_service.CategoriaRepetida)):
        categoria_service.crear_categoria(sesion, CategoriaEntrada(nombre="Bebidas"))
    sesion.rollback.assert_called_once()


def test_crear_categoria_relanza_otros_errores_de_integridad(sesion):
    with (patch(f"{CATEGORIAS}.guardar", side_effect=_error_integridad("otro error")),
          pytest.raises(IntegrityError)):
        categoria_service.crear_categoria(sesion, CategoriaEntrada(nombre="Bebidas"))


# -------------------------------------------------------------- producto_service


def test_registrar_hereda_el_iva_de_la_categoria(sesion):
    with patch(f"{CATEGORIAS}.buscar_por_id", return_value=_categoria(tarifa="15")), patch(f"{PRODUCTOS}.guardar"):
        producto = producto_service.registrar(sesion, _entrada_producto())
    assert producto.tarifa_iva == Decimal(15)
    sesion.refresh.assert_called_once_with(producto)


def test_registrar_respeta_una_tarifa_explicita(sesion):
    with patch(f"{CATEGORIAS}.buscar_por_id", return_value=_categoria(tarifa="15")), patch(f"{PRODUCTOS}.guardar"):
        producto = producto_service.registrar(sesion, _entrada_producto(tarifa_iva="0"))
    assert producto.tarifa_iva == Decimal(0)


def test_registrar_con_categoria_inexistente_no_guarda(sesion):
    with (patch(f"{CATEGORIAS}.buscar_por_id", return_value=None), patch(f"{PRODUCTOS}.guardar") as guardar,
          pytest.raises(NoEncontrado, match="categoría")):
        producto_service.registrar(sesion, _entrada_producto())
    guardar.assert_not_called()


@pytest.mark.parametrize(("columna", "mensaje"), [("codigo_interno", "código interno"),
                                                   ("codigo_barras", "código de barras")])
def test_registrar_codigo_repetido(sesion, columna, mensaje):
    with (patch(f"{CATEGORIAS}.buscar_por_id", return_value=_categoria()),
          patch(f"{PRODUCTOS}.guardar", side_effect=_error_integridad(f"producto.{columna}")),
          pytest.raises(Conflicto, match=mensaje)):
        producto_service.registrar(sesion, _entrada_producto())
    sesion.rollback.assert_called_once()


def test_editar_solo_cambia_los_campos_enviados(sesion):
    producto = _producto()
    with patch(f"{PRODUCTOS}.buscar_por_id", return_value=producto):
        producto_service.editar(sesion, 1, ProductoCambios(nombre="Leche entera"))
    assert producto.nombre == "Leche entera"
    assert producto.precio_venta == Decimal("1.10")


def test_editar_al_cambiar_de_categoria_hereda_su_iva(sesion):
    producto = _producto(tarifa_iva=Decimal(0))
    with (patch(f"{PRODUCTOS}.buscar_por_id", return_value=producto),
          patch(f"{CATEGORIAS}.buscar_por_id", return_value=_categoria(2, tarifa="15"))):
        producto_service.editar(sesion, 1, ProductoCambios(id_categoria=2))
    assert (producto.id_categoria, producto.tarifa_iva) == (2, Decimal(15))


def test_editar_codigo_duplicado_revierte(sesion):
    sesion.flush.side_effect = _error_integridad("producto.codigo_barras")
    with patch(f"{PRODUCTOS}.buscar_por_id", return_value=_producto()), pytest.raises(Conflicto, match="barras"):
        producto_service.editar(sesion, 1, ProductoCambios(codigo_barras="7861234567890"))
    sesion.rollback.assert_called_once()
    sesion.commit.assert_not_called()


def test_editar_producto_inexistente(sesion):
    with patch(f"{PRODUCTOS}.buscar_por_id", return_value=None), pytest.raises(NoEncontrado):
        producto_service.editar(sesion, 99, ProductoCambios(nombre="X"))


def test_cambiar_precio_registra_ambos_valores_en_la_bitacora(sesion, bitacora):
    producto = _producto()
    with patch(f"{PRODUCTOS}.buscar_por_id", return_value=producto):
        producto_service.cambiar_precio(sesion, 1, Decimal("1.25"), ACTOR)
    assert producto.precio_venta == Decimal("1.25")
    _, id_actor, entidad, accion, anterior, nuevo = bitacora.call_args.args
    assert (id_actor, entidad, accion) == (1, "producto", "CAMBIAR_PRECIO")
    assert anterior["precio_venta"] == Decimal("1.10") and nuevo["precio_venta"] == Decimal("1.25")


def test_no_cambia_precio_de_producto_desactivado(sesion, bitacora):
    producto = _producto(activo=False)
    with (patch(f"{PRODUCTOS}.buscar_por_id", return_value=producto),
          pytest.raises(ErrorNegocio, match="desactivado")):
        producto_service.cambiar_precio(sesion, 1, Decimal(2), ACTOR)
    assert producto.precio_venta == Decimal("1.10")
    bitacora.assert_not_called()


def test_desactivar_producto_y_auditar(sesion, bitacora):
    producto = _producto()
    with patch(f"{PRODUCTOS}.buscar_por_id", return_value=producto):
        assert producto_service.desactivar(sesion, 1, ACTOR).activo is False
        producto_service.desactivar(sesion, 1, ACTOR)
    bitacora.assert_called_once()
    assert bitacora.call_args.args[3:] == (
        "DESACTIVAR", {"id": 1, "activo": True}, {"id": 1, "activo": False}
    )


def test_obtener_por_codigo_de_barras(sesion):
    producto = _producto(codigo_barras="7861234567890")
    with patch(f"{PRODUCTOS}.buscar_por_codigo_barras", return_value=producto):
        assert producto_service.obtener_por_codigo_barras(sesion, "7861234567890") is producto
    with patch(f"{PRODUCTOS}.buscar_por_codigo_barras", return_value=None), pytest.raises(NoEncontrado):
        producto_service.obtener_por_codigo_barras(sesion, "000")


# ------------------------------------------------------------- parametro_service


def test_listar_parametros(sesion):
    with patch(f"{PARAMETROS}.listar", return_value=["dias_mora"]):
        assert parametro_service.listar(sesion) == ["dias_mora"]


def test_valor_devuelve_el_guardado_o_el_por_defecto(sesion):
    with patch(f"{PARAMETROS}.buscar", return_value=ParametroSistema(clave="dias_mora", valor="45")):
        assert parametro_service.valor(sesion, "dias_mora", "30") == "45"
    with patch(f"{PARAMETROS}.buscar", return_value=None):
        assert parametro_service.valor(sesion, "dias_mora", "30") == "30"
        assert parametro_service.valor(sesion, "dias_mora") is None


def test_actualizar_crea_y_modifica_en_una_transaccion(sesion, bitacora):
    existente = ParametroSistema(clave="dias_mora", valor="30")
    guardados = {"dias_mora": existente}
    entradas = [ParametroEntrada(clave="dias_mora", valor="45"),
                ParametroEntrada(clave="ruc", valor="1790000000001")]
    with (patch(f"{PARAMETROS}.buscar", side_effect=lambda _s, clave: guardados.get(clave)),
          patch(f"{PARAMETROS}.guardar", side_effect=lambda _s, p: guardados.__setitem__(p.clave, p)),
          patch(f"{PARAMETROS}.listar", side_effect=lambda _s: list(guardados.values()))):
        resultado = parametro_service.actualizar(sesion, entradas, ACTOR)
    assert {p.clave: p.valor for p in resultado} == {"dias_mora": "45", "ruc": "1790000000001"}
    assert guardados["ruc"].descripcion  # toma la descripción del catálogo
    anteriores = [llamada.args[4]["valor"] for llamada in bitacora.call_args_list]
    assert anteriores == ["30", None]
    sesion.commit.assert_called_once()


def test_actualizar_revierte_todo_si_falla_un_parametro(sesion, bitacora):
    with (patch(f"{PARAMETROS}.buscar", return_value=None),
          patch(f"{PARAMETROS}.guardar", side_effect=[None, RuntimeError("falla")]),
          pytest.raises(RuntimeError)):
        parametro_service.actualizar(sesion, [ParametroEntrada(clave="dias_mora", valor="30"),
                                              ParametroEntrada(clave="ruc", valor="1790000000001")], ACTOR)
    sesion.rollback.assert_called_once()
    sesion.commit.assert_not_called()


def test_configurar_iva_guarda_en_la_categoria_y_actualiza_productos(sesion, bitacora):
    categoria = _categoria(tarifa="0")
    with (patch(f"{CATEGORIAS}.buscar_por_id", return_value=categoria),
          patch(f"{PRODUCTOS}.actualizar_iva_de_categoria", return_value=3) as actualizar):
        respuesta = parametro_service.configurar_iva(sesion, 1, Decimal(15), ACTOR)
    assert categoria.tarifa_iva == Decimal(15)
    assert respuesta.productos_actualizados == 3
    actualizar.assert_called_once_with(sesion, 1, Decimal(15))
    anterior, nuevo = bitacora.call_args.args[4:]
    assert anterior["tarifa_iva"] == Decimal(0) and nuevo["tarifa_iva"] == Decimal(15)


def test_configurar_iva_de_categoria_inexistente(sesion, bitacora):
    with (patch(f"{CATEGORIAS}.buscar_por_id", return_value=None),
          patch(f"{PRODUCTOS}.actualizar_iva_de_categoria") as actualizar,
          pytest.raises(NoEncontrado)):
        parametro_service.configurar_iva(sesion, 99, Decimal(15), ACTOR)
    actualizar.assert_not_called()
    bitacora.assert_not_called()
