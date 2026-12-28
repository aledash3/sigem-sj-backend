"""Pruebas unitarias de anulación, totales por turno y ticket de venta_service (RF-VEN-09, 12 y 13)."""

from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.models.venta import ZONA_ECUADOR
from app.services import venta_service
from app.services.errores import Conflicto, NoEncontrado
from tests.unit.ventas_apoyo import SERVICIO, un_cajero, un_producto

# --- Anulación (RF-VEN-12/13) ------------------------------------------------------------------

def _venta_para_anular(medio="EFECTIVO", estado="CONFIRMADA", comprobante=None):
    return SimpleNamespace(id=7, id_turno=1, medio_pago=medio, estado=estado, total=Decimal("26.80"),
                           comprobante=comprobante, motivo_anulacion=None, id_usuario_anulacion=None,
                           fecha_anulacion=None,
                           detalles=[SimpleNamespace(id_producto=2, cantidad=Decimal(1)),
                                     SimpleNamespace(id_producto=1, cantidad=Decimal(3))])


@pytest.fixture
def anulacion():
    with patch(f"{SERVICIO}.venta_repository") as repositorio, \
            patch(f"{SERVICIO}.integraciones") as integraciones, \
            patch(f"{SERVICIO}.bitacora_service") as bitacora:
        integraciones.bloquear_productos.side_effect = lambda s, ids: {i: un_producto(i) for i in ids}
        integraciones.revertir_cobro_caja.return_value = True
        yield SimpleNamespace(repositorio=repositorio, integraciones=integraciones, bitacora=bitacora)


def test_anular_repone_stock_devuelve_efectivo_y_deja_bitacora(anulacion):
    sesion, administrador = MagicMock(), un_cajero(id_usuario=1)
    comprobante = SimpleNamespace(estado="PENDIENTE")
    venta = _venta_para_anular(comprobante=comprobante)
    anulacion.repositorio.buscar_por_id.return_value = venta

    venta_service.anular(sesion, 7, "Devolución del cliente", administrador)

    assert venta.estado == "ANULADA" and venta.motivo_anulacion == "Devolución del cliente"
    assert venta.id_usuario_anulacion == 1 and isinstance(venta.fecha_anulacion, datetime)
    assert comprobante.estado == "ANULADO"  # aún no se había enviado al SRI
    anulacion.repositorio.buscar_por_id.assert_any_call(sesion, 7, bloquear=True)
    anulacion.integraciones.bloquear_productos.assert_called_once_with(sesion, [1, 2])  # en orden de ID
    restituidos = anulacion.integraciones.restituir_stock.call_args_list
    assert [(c.args[1].id, c.args[2]) for c in restituidos] == [(2, Decimal(1)), (1, Decimal(3))]
    anulacion.integraciones.revertir_fiado.assert_not_called()
    _, args, _ = anulacion.bitacora.registrar.mock_calls[0]
    assert args[2:4] == ("venta", "ANULAR") and args[5]["egreso_en_caja"] is True
    sesion.commit.assert_called_once()


def test_anular_bloquea_el_turno_antes_que_los_productos(anulacion):
    """DA-02: el interbloqueo 40P01 aparecía cuando la anulación invertía este orden."""
    anulacion.repositorio.buscar_por_id.return_value = _venta_para_anular()
    venta_service.anular(MagicMock(), 7, "Devolución", un_cajero(1))
    nombres = [nombre for nombre, *_ in anulacion.integraciones.mock_calls]
    assert nombres.index("revertir_cobro_caja") < nombres.index("bloquear_productos")


def test_anular_fiado_revierte_la_deuda_y_conserva_una_factura_autorizada(anulacion):
    autorizada = SimpleNamespace(estado="AUTORIZADO")
    anulacion.repositorio.buscar_por_id.return_value = _venta_para_anular("FIADO", comprobante=autorizada)
    sesion, administrador = MagicMock(), un_cajero(1)
    venta_service.anular(sesion, 7, "Devolución", administrador)
    anulacion.integraciones.revertir_fiado.assert_called_once_with(sesion, 7, administrador)
    assert autorizada.estado == "AUTORIZADO"  # una factura autorizada requiere nota de crédito


@pytest.mark.parametrize("venta, error", [(None, NoEncontrado), (_venta_para_anular(estado="ANULADA"), Conflicto)])
def test_anular_inexistente_o_ya_anulada_no_repone_nada(anulacion, venta, error):
    sesion = MagicMock()
    anulacion.repositorio.buscar_por_id.return_value = venta
    with pytest.raises(error):
        venta_service.anular(sesion, 7, "Devolución", un_cajero(1))
    anulacion.integraciones.restituir_stock.assert_not_called()
    anulacion.bitacora.registrar.assert_not_called()
    sesion.rollback.assert_called_once()


# --- Totales y ticket --------------------------------------------------------------------------

def test_totales_turno_separa_anuladas_y_suma_por_medio_de_pago():
    filas = [("CONFIRMADA", "EFECTIVO", 2, Decimal("20.10")), ("CONFIRMADA", "QR", 1, 6.7),
             ("ANULADA", "EFECTIVO", 1, Decimal("13.40")), ("CONFIRMADA", "FIADO", 1, None)]
    with patch(f"{SERVICIO}.venta_repository.totales_por_turno", return_value=filas):
        totales = venta_service.totales_turno(MagicMock(), 1)
    assert totales.por_medio_pago == {"EFECTIVO": Decimal("20.10"), "TRANSFERENCIA": Decimal("0.00"),
                                      "QR": Decimal("6.70"), "FIADO": Decimal("0.00")}
    assert (totales.ventas_confirmadas, totales.total) == (4, Decimal("26.80"))
    assert (totales.ventas_anuladas, totales.total_anulado) == (1, Decimal("13.40"))


def test_ticket_de_40_columnas_con_descuento_factura_y_anulacion():
    venta = SimpleNamespace(
        id=7, estado="ANULADA", fecha_hora=datetime(2026, 12, 12, 19, 36, tzinfo=ZONA_ECUADOR),
        detalles=[SimpleNamespace(nombre_producto="Queso", cantidad=Decimal("2.000"), precio_unitario=Decimal("6.70"),
                                  total=Decimal("12.06"), descuento=Decimal("1.34"))],
        subtotal_iva_0=Decimal("0.00"), subtotal_gravado=Decimal("10.49"), iva=Decimal("1.57"),
        total=Decimal("12.06"), medio_pago="EFECTIVO", monto_recibido=Decimal("20.00"), vuelto=Decimal("7.94"),
        comprobante=SimpleNamespace(numero="001-001-000000025"),
    )
    with patch(f"{SERVICIO}.venta_repository.buscar_por_id", return_value=venta):
        lineas = venta_service.ticket(MagicMock(), 7).splitlines()
    assert all(len(linea) <= 40 for linea in lineas)
    assert "12/12/2026 19:36" in lineas[2]
    assert "  2 x 6.70" in lineas[5] and lineas[5].endswith("12.06")
    assert lineas[6].startswith("  Descuento") and lineas[6].endswith("-1.34")
    assert any(linea.startswith("TOTAL") and linea.endswith("12.06") for linea in lineas)
    assert any(linea.startswith("Vuelto") and linea.endswith("7.94") for linea in lineas)
    assert "Factura 001-001-000000025" in "\n".join(lineas)
    assert "*** VENTA ANULADA ***" in "\n".join(lineas)
