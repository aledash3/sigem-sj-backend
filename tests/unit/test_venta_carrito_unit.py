"""Pruebas unitarias de venta_carrito (RF-VEN-02 a 05): agrupación, productos y cotización.

Sin base de datos: la sesión es un MagicMock y el repositorio y las integraciones se simulan.
"""

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.schemas.venta_schema import CarritoEntrada
from app.services import venta_carrito
from app.services.errores import ErrorNegocio, NoEncontrado
from tests.unit.ventas_apoyo import CARRITO, un_producto

# --- Funciones auxiliares ----------------------------------------------------------------------

def test_agrupar_suma_lineas_repetidas_y_conserva_el_orden():
    carrito = CarritoEntrada(detalles=[{"id_producto": 5, "cantidad": 1}, {"id_producto": 2, "cantidad": 3},
                                       {"id_producto": 5, "cantidad": "0.5"}])
    assert venta_carrito._agrupar(carrito.detalles) == {5: Decimal("1.5"), 2: Decimal(3)}
    assert list(venta_carrito._agrupar(carrito.detalles)) == [5, 2]


def test_cargar_productos_inexistente_o_desactivado():
    sesion = MagicMock()
    with patch(f"{CARRITO}.producto_repository.buscar_por_ids", return_value={}), \
            pytest.raises(NoEncontrado, match="El producto 9 no existe"):
        venta_carrito._cargar_productos(sesion, [9], bloquear=False)
    with patch(f"{CARRITO}.producto_repository.buscar_por_ids", return_value={1: un_producto(activo=False)}), \
            pytest.raises(ErrorNegocio, match="Queso está desactivado"):
        venta_carrito._cargar_productos(sesion, [1], bloquear=False)
    with patch(f"{CARRITO}.producto_repository.buscar_por_ids", return_value={1: un_producto()}) as buscar:
        assert list(venta_carrito._cargar_productos(sesion, [1], bloquear=False)) == [1]
    buscar.assert_called_once_with(sesion, [1])


def test_cargar_productos_con_bloqueo_usa_la_integracion_y_no_el_repositorio():
    sesion, producto = MagicMock(), un_producto()
    with patch(f"{CARRITO}.integraciones.bloquear_productos", return_value={1: producto}) as bloquear, \
            patch(f"{CARRITO}.producto_repository.buscar_por_ids") as buscar:
        assert venta_carrito._cargar_productos(sesion, [1], bloquear=True) == {1: producto}
    bloquear.assert_called_once_with(sesion, [1])
    buscar.assert_not_called()


def test_cotizar_aplica_la_promocion_y_separa_el_iva():
    sesion = MagicMock()
    promocion = SimpleNamespace(id=4, porcentaje=Decimal(10))
    with patch(f"{CARRITO}.producto_repository.buscar_por_ids", return_value={1: un_producto()}), \
            patch(f"{CARRITO}.promocion_service.mejor_descuento", return_value={1: promocion}):
        cotizacion = venta_carrito.cotizar(sesion, CarritoEntrada(detalles=[{"id_producto": 1, "cantidad": 2}]))
    assert cotizacion.descuento == Decimal("1.34")
    assert cotizacion.total == Decimal("12.06")
    assert cotizacion.subtotal_gravado == Decimal("10.49")
    assert cotizacion.iva == Decimal("1.57")
    assert cotizacion.detalles[0].id_promocion == 4
    sesion.commit.assert_not_called()  # cotizar no guarda nada
