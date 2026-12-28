"""Pruebas unitarias aisladas de promocion_service (RF-VEN-05), sin base de datos."""

from datetime import date, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.models.venta import ZONA_ECUADOR
from app.schemas.promocion_schema import PromocionEntrada
from app.services import promocion_service
from app.services.errores import NoEncontrado

SERVICIO = "app.services.promocion_service"
ADMINISTRADOR = SimpleNamespace(id=1)


def _entrada(**cambios):
    datos = {"nombre": "Queso 10 %", "id_producto": 1, "porcentaje": "10",
             "fecha_inicio": "2026-12-01", "fecha_fin": "2026-12-31"}
    datos.update(cambios)
    return PromocionEntrada(**datos)


def _promocion(id_promocion, porcentaje, id_producto=None, id_categoria=None, minima="1"):
    return SimpleNamespace(id=id_promocion, porcentaje=Decimal(porcentaje), id_producto=id_producto,
                           id_categoria=id_categoria, cantidad_minima=Decimal(minima))


def test_hoy_es_la_fecha_de_ecuador():
    # A las 23:30 en Ecuador ya es el día siguiente en UTC: debe valer la fecha local.
    with patch(f"{SERVICIO}.ahora_ecuador", return_value=datetime(2026, 12, 31, 23, 30, tzinfo=ZONA_ECUADOR)):
        assert promocion_service.hoy() == date(2026, 12, 31)


def test_listar_filtra_con_la_fecha_de_hoy():
    sesion = MagicMock()
    with patch(f"{SERVICIO}.hoy", return_value=date(2026, 12, 15)), \
            patch(f"{SERVICIO}.promocion_repository.listar", return_value=["p"]) as listar:
        assert promocion_service.listar(sesion, solo_vigentes=True) == ["p"]
    listar.assert_called_once_with(sesion, True, date(2026, 12, 15))


@pytest.mark.parametrize("cambios, repositorio, mensaje", [
    ({}, "producto_repository", "El producto no existe"),
    ({"id_producto": None, "id_categoria": 4}, "categoria_repository", "La categoría no existe"),
])
def test_crear_rechaza_producto_o_categoria_inexistente(cambios, repositorio, mensaje):
    sesion = MagicMock()
    with patch(f"{SERVICIO}.{repositorio}.buscar_por_id", return_value=None), \
            patch(f"{SERVICIO}.promocion_repository.guardar") as guardar, \
            pytest.raises(NoEncontrado, match=mensaje):
        promocion_service.crear(sesion, _entrada(**cambios), ADMINISTRADOR)
    guardar.assert_not_called()
    sesion.rollback.assert_called_once()


def test_crear_guarda_la_promocion_y_la_bitacora():
    sesion = MagicMock()
    with patch(f"{SERVICIO}.producto_repository.buscar_por_id", return_value=SimpleNamespace(id=1)), \
            patch(f"{SERVICIO}.promocion_repository.guardar") as guardar, \
            patch(f"{SERVICIO}.bitacora_service.registrar") as bitacora:
        promocion = promocion_service.crear(sesion, _entrada(), ADMINISTRADOR)
    guardar.assert_called_once_with(sesion, promocion)
    assert (promocion.porcentaje, promocion.id_usuario, promocion.id_categoria) == (Decimal(10), 1, None)
    args = bitacora.call_args.args
    assert args[1:5] == (1, "promocion", "CREAR", None) and args[5]["porcentaje"] == Decimal(10)
    sesion.commit.assert_called_once()
    sesion.refresh.assert_called_once_with(promocion)


def test_desactivar():
    sesion = MagicMock()
    promocion = SimpleNamespace(id=3, activa=True)
    with patch(f"{SERVICIO}.promocion_repository.buscar_por_id", return_value=promocion), \
            patch(f"{SERVICIO}.bitacora_service.registrar") as bitacora:
        assert promocion_service.desactivar(sesion, 3, ADMINISTRADOR) is promocion
    assert promocion.activa is False
    assert bitacora.call_args.args[3:] == ("DESACTIVAR", {"id": 3, "activa": True}, {"id": 3, "activa": False})
    with patch(f"{SERVICIO}.promocion_repository.buscar_por_id", return_value=None), \
            pytest.raises(NoEncontrado, match="La promoción no existe"):
        promocion_service.desactivar(sesion, 9, ADMINISTRADOR)


# --- Elección de la promoción ------------------------------------------------------------------

def _mejor(vigentes, cantidades):
    productos = {1: SimpleNamespace(id=1, id_categoria=10), 2: SimpleNamespace(id=2, id_categoria=20)}
    productos = {i: productos[i] for i in cantidades}
    with patch(f"{SERVICIO}.promocion_repository.vigentes_para", return_value=vigentes) as vigentes_para, \
            patch(f"{SERVICIO}.hoy", return_value=date(2026, 12, 15)):
        elegidas = promocion_service.mejor_descuento(MagicMock(), productos,
                                                     {i: Decimal(c) for i, c in cantidades.items()})
    return elegidas, vigentes_para


def test_elige_el_mayor_porcentaje_sin_acumular():
    elegidas, vigentes_para = _mejor([_promocion(1, "5", id_producto=1), _promocion(2, "15", id_categoria=10),
                                      _promocion(3, "50", id_producto=2)], {1: "1"})
    assert elegidas[1].id == 2  # la de categoría gana porque da más descuento
    assert vigentes_para.call_args.args[1:] == ({1}, {10}, date(2026, 12, 15))


def test_respeta_la_cantidad_minima():
    vigentes = [_promocion(1, "20", id_producto=1, minima="3"), _promocion(2, "5", id_producto=1)]
    assert _mejor(vigentes, {1: "2"})[0][1].id == 2
    assert _mejor(vigentes, {1: "3"})[0][1].id == 1


def test_con_el_mismo_porcentaje_gana_la_mas_antigua():
    elegidas, _ = _mejor([_promocion(8, "10", id_producto=1), _promocion(4, "10", id_categoria=10)], {1: "1"})
    assert elegidas[1].id == 4


def test_productos_sin_promocion_no_aparecen():
    elegidas, _ = _mejor([_promocion(1, "10", id_producto=1)], {1: "1", 2: "1"})
    assert set(elegidas) == {1}
