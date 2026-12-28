"""Cobro, reenvío y anulación sin motor de base de datos."""

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.models.venta import DetalleVenta, Venta
from app.schemas.venta_schema import CarritoEntrada, VentaEntrada
from app.services import venta_carrito
from app.services import venta_service as servicio
from app.services.errores import Conflicto, ErrorNegocio, NoEncontrado

ACTOR = SimpleNamespace(id=7)
REPO = servicio.venta_repository
CAJA = servicio.integraciones.caja_service
INVENTARIO = servicio.integraciones.inventario_service


def entrada(**cambios):
    return VentaEntrada(
        **{
            "id_origen": "caja-7",
            "id_turno": 2,
            "medio_pago": "EFECTIVO",
            "monto_recibido": 20,
            "detalles": [{"id_producto": 1, "cantidad": 2}],
            **cambios,
        }
    )


@pytest.fixture
def venta():
    return Venta(
        id=4,
        id_turno=2,
        medio_pago="EFECTIVO",
        tipo_comprobante="TICKET",
        monto_recibido=Decimal(20),
        total=Decimal(10),
        estado="CONFIRMADA",
        detalles=[DetalleVenta(id_producto=1, cantidad=Decimal(2))],
    )


@pytest.fixture
def producto():
    return SimpleNamespace(
        id=1,
        id_categoria=3,
        nombre="Arroz",
        activo=True,
        precio_venta=5,
        costo_unitario=2,
        tarifa_iva=0,
    )


def test_cotizar_reune_lineas_y_aplica_solo_el_mayor_descuento(producto):
    db = MagicMock()
    carrito = CarritoEntrada(detalles=[{"id_producto": 1, "cantidad": 1}] * 2)
    ofertas = [
        SimpleNamespace(id=4, id_producto=1, id_categoria=None, cantidad_minima=2, porcentaje=10),
        SimpleNamespace(id=5, id_producto=None, id_categoria=3, cantidad_minima=1, porcentaje=5),
        SimpleNamespace(id=6, id_producto=1, id_categoria=None, cantidad_minima=3, porcentaje=40),
    ]
    with (
        patch.object(venta_carrito.producto_repository, "buscar_por_ids", return_value={1: producto}),
        patch.object(
            venta_carrito.promocion_service.promocion_repository, "vigentes_para", return_value=ofertas
        ),
    ):
        resultado = servicio.cotizar(db, carrito)
    assert len(resultado.detalles) == 1
    assert resultado.detalles[0].cantidad == 2
    assert (resultado.descuento, resultado.total) == (1, 9)
    db.commit.assert_not_called()


def test_reenvio_identico_no_vuelve_a_descontar_ni_cobrar(venta):
    db = MagicMock()
    with patch.object(REPO, "buscar_por_origen", return_value=venta):
        assert servicio.registrar(db, entrada(), ACTOR) == (venta, False)
    db.commit.assert_not_called()
    db.add.assert_not_called()


def test_reenvio_con_distinto_monto_es_conflicto(venta):
    with patch.object(REPO, "buscar_por_origen", return_value=venta), pytest.raises(Conflicto):
        servicio.registrar(MagicMock(), entrada(monto_recibido=15), ACTOR)


def test_cobro_registra_solo_el_total_no_el_efectivo_recibido(producto):
    db = MagicMock()
    db.scalars.return_value = [producto]
    with (
        patch.object(REPO, "buscar_por_origen", return_value=None),
        patch.object(REPO, "guardar") as guardar,
        patch.object(REPO, "buscar_por_id") as buscar,
        patch.object(CAJA, "_turno"),
        patch.object(CAJA, "registrar_venta") as cobrar,
        patch.object(INVENTARIO, "consumir") as consumir,
        patch.object(
            venta_carrito.promocion_service.promocion_repository, "vigentes_para", return_value=[]
        ),
    ):

        def asignar_id(sesion, venta):
            venta.id = 42
            buscar.return_value = venta

        guardar.side_effect = asignar_id
        guardada, nueva = servicio.registrar(db, entrada(), ACTOR)
    assert nueva and guardada.total == 10 and guardada.vuelto == 10
    consumir.assert_called_once_with(db, 1, Decimal(2), ACTOR, referencia="VENTA-42")
    cobrar.assert_called_once_with(db, 2, ACTOR, 42, Decimal(10), "EFECTIVO")
    db.commit.assert_called_once()


def test_anulacion_devuelve_stock_y_efectivo_una_sola_vez(venta, producto):
    db = MagicMock()
    db.scalars.return_value = [producto]
    with (
        patch.object(REPO, "buscar_por_id", return_value=venta),
        patch.object(CAJA, "registrar_anulacion_venta", return_value=True) as anular,
        patch.object(INVENTARIO, "reintegrar") as reintegrar,
        patch.object(servicio.bitacora_service.bitacora_repository, "agregar") as registrar,
    ):
        servicio.anular(db, 4, "Devolución", ACTOR)
        with pytest.raises(Conflicto, match="ya fue anulada"):
            servicio.anular(db, 4, "Reintento", ACTOR)
    assert venta.estado == "ANULADA" and venta.motivo_anulacion == "Devolución"
    reintegrar.assert_called_once_with(db, 1, Decimal(2), ACTOR, referencia="VENTA-4")
    anular.assert_called_once_with(db, 2, ACTOR, 4, Decimal(10))
    assert registrar.call_args.args[1].accion == "ANULAR"
    db.commit.assert_called_once()
    db.rollback.assert_called_once()


def test_anulacion_sin_stock_reintegrable_revierte(venta, producto):
    db = MagicMock()
    db.scalars.return_value = [producto]
    with (
        patch.object(REPO, "buscar_por_id", return_value=venta),
        patch.object(CAJA, "registrar_anulacion_venta"),
        patch.object(INVENTARIO, "reintegrar", side_effect=ErrorNegocio("lote inválido")),
        pytest.raises(ErrorNegocio, match="lote inválido"),
    ):
        servicio.anular(db, 4, "Devolución", ACTOR)
    db.rollback.assert_called_once()
    db.commit.assert_not_called()
    assert venta.estado == "CONFIRMADA"


def test_totales_separan_anulaciones_y_medios():
    filas = [("CONFIRMADA", "QR", 2, 7), ("ANULADA", "QR", 1, 9), ("CONFIRMADA", "FIADO", 1, 4)]
    with patch.object(REPO, "totales_por_turno", return_value=filas):
        totales = servicio.totales_turno(MagicMock(), 2)
    assert (totales.ventas_confirmadas, totales.total, totales.total_anulado) == (3, 11, 9)
    assert totales.por_medio_pago["QR"] == 7


def test_comprador_faltante_no_emite_factura():
    with pytest.raises(ErrorNegocio, match="id_cliente"):
        servicio._comprador(MagicMock(), entrada(solicita_factura=True))


def test_ticket_inexistente():
    with patch.object(REPO, "buscar_por_id", return_value=None), pytest.raises(NoEncontrado):
        servicio.ticket(MagicMock(), 99)
