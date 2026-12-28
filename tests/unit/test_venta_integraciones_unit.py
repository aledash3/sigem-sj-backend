"""Pruebas unitarias de venta_integraciones: Caja (#5), Inventario (#3) y bloqueo de productos."""

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch

import pytest
from sqlalchemy.dialects import postgresql

from app.services import venta_integraciones
from tests.unit.ventas_apoyo import un_cajero, un_producto

# --- venta_integraciones -----------------------------------------------------------------------

MODULO = "app.services.venta_integraciones"


def test_validar_turno_exige_escritura_en_caja():
    sesion, cajero = MagicMock(), un_cajero()
    with patch(f"{MODULO}.caja_service._turno") as turno:
        venta_integraciones.validar_turno(sesion, 3, cajero)
    turno.assert_called_once_with(sesion, 3, cajero, escribir=True)


@pytest.mark.parametrize("monto, llamadas", [(Decimal("0.00"), 0), (Decimal("13.40"), 1)])
def test_registrar_cobro_caja_omite_las_ventas_de_total_cero(monto, llamadas):
    sesion, cajero = MagicMock(), un_cajero()
    with patch(f"{MODULO}.caja_service.registrar_venta") as registrar:
        venta_integraciones.registrar_cobro_caja(sesion, 1, cajero, 7, monto, "EFECTIVO")
    if llamadas:
        # El importe exacto: contar llamadas dejaría pasar $14,40 en vez de $13,40.
        registrar.assert_called_once_with(sesion, 1, cajero, 7, monto, "EFECTIVO")
    else:
        registrar.assert_not_called()


def test_revertir_cobro_caja_segun_el_medio_de_pago():
    sesion, usuario = MagicMock(), un_cajero(1)
    with patch(f"{MODULO}.caja_service.registrar_anulacion_venta", return_value=True) as anular, \
            patch(f"{MODULO}.turno_caja_repository.buscar") as buscar_turno:
        efectivo = SimpleNamespace(id=7, id_turno=1, medio_pago="EFECTIVO", total=Decimal("13.40"))
        assert venta_integraciones.revertir_cobro_caja(sesion, efectivo, usuario) is True
        anular.assert_called_once_with(sesion, 1, usuario, 7, Decimal("13.40"))

        qr = SimpleNamespace(id=8, id_turno=1, medio_pago="QR", total=Decimal(5))
        cero = SimpleNamespace(id=9, id_turno=1, medio_pago="EFECTIVO", total=Decimal(0))
        assert venta_integraciones.revertir_cobro_caja(sesion, qr, usuario) is False
        assert venta_integraciones.revertir_cobro_caja(sesion, cero, usuario) is False

        fiado = SimpleNamespace(id=10, id_turno=4, medio_pago="FIADO", total=Decimal(5))
        assert venta_integraciones.revertir_cobro_caja(sesion, fiado, usuario) is False
        buscar_turno.assert_called_once_with(sesion, 4, bloquear=True)  # serializa con el cierre
    assert anular.call_count == 1


def test_bloquear_productos_usa_for_update_ordenado_por_id():
    sesion = MagicMock()
    sesion.scalars.return_value = [un_producto(1), un_producto(3)]
    assert list(venta_integraciones.bloquear_productos(sesion, [3, 1])) == [1, 3]
    consulta = sesion.scalars.call_args.args[0]
    sql = str(consulta.compile(dialect=postgresql.dialect())).upper()
    assert "ORDER BY PRODUCTO.ID" in sql and "FOR UPDATE OF PRODUCTO" in sql


def test_stock_se_delega_a_inventario_con_la_referencia_de_la_venta():
    sesion, usuario, producto = MagicMock(), un_cajero(), un_producto(5)
    with patch(f"{MODULO}.inventario_service") as inventario:
        venta_integraciones.descontar_stock(sesion, producto, Decimal(2), 7, usuario)
        venta_integraciones.restituir_stock(sesion, producto, Decimal(2), 7, usuario)
    assert inventario.mock_calls == [
        call.consumir(sesion, 5, Decimal(2), usuario, referencia="VENTA-7"),
        call.reintegrar(sesion, 5, Decimal(2), usuario, referencia="VENTA-7"),
    ]
