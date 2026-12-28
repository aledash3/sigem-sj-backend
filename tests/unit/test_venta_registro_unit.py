"""Pruebas unitarias de venta_service.registrar (RF-VEN-06 a 11, DA-01, DA-02 y DA-05).

Sin base de datos: la sesión es un MagicMock y los repositorios e integraciones se reemplazan con
``unittest.mock.patch``. Como ``transaccion`` llama a ``commit`` o ``rollback`` sobre la sesión,
cada prueba de error comprueba además que no se confirmó nada.
"""

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.venta import ZONA_ECUADOR
from app.services import venta_service
from app.services.errores import Conflicto, ErrorNegocio, NoEncontrado
from app.services.sri import Comprador
from tests.unit.ventas_apoyo import (
    CARRITO,
    COMPRADOR,
    SERVICIO,
    un_cajero,
    un_producto,
    una_entrada,
    una_venta_guardada,
)

INTEGRACIONES = "app.services.venta_service.integraciones"


def test_comprador_desde_la_venta_o_desde_clientes():
    sesion = MagicMock()
    comprador = venta_service._comprador(sesion, una_entrada(solicita_factura=True, cliente_factura=COMPRADOR))
    assert comprador == Comprador(**COMPRADOR)

    with patch(f"{INTEGRACIONES}.datos_facturacion", return_value=Comprador(**COMPRADOR)) as datos:
        venta_service._comprador(sesion, una_entrada(solicita_factura=True, id_cliente=8))
    datos.assert_called_once_with(sesion, 8)


@pytest.mark.parametrize("comprador, mensaje", [
    (None, "indique id_cliente o cliente_factura"),
    (Comprador("1712345678", "Ana", "ana@example.org"), "cédula de 10 dígitos o un RUC"),
    (Comprador("1710034065", "Ana", None), "correo: es obligatorio"),
])
def test_comprador_invalido(comprador, mensaje):
    entrada = una_entrada(solicita_factura=True, id_cliente=8 if comprador else None)
    with patch(f"{INTEGRACIONES}.datos_facturacion", return_value=comprador), \
            pytest.raises(ErrorNegocio, match=mensaje):
        venta_service._comprador(MagicMock(), entrada)



# --- Idempotencia (DA-01) ----------------------------------------------------------------------

def test_misma_venta_cuando_todo_coincide():
    assert venta_service._misma_venta(una_venta_guardada(), una_entrada()) is True


@pytest.mark.parametrize("cambio", [
    {"id_turno": 2},
    {"monto_recibido": "25.00"},
    {"detalles": [{"id_producto": 1, "cantidad": 3}]},
    {"medio_pago": "QR", "monto_recibido": None, "referencia_pago": "QR-1", "pago_verificado": True},
    {"solicita_factura": True, "cliente_factura": COMPRADOR},
])
def test_misma_venta_detecta_cualquier_cambio(cambio):
    assert venta_service._misma_venta(una_venta_guardada(), una_entrada(**cambio)) is False


def test_misma_venta_compara_los_datos_de_facturacion():
    comprobante = SimpleNamespace(identificacion_comprador="1710034065", razon_social_comprador="Ana Pérez",
                                  correo_comprador="ana@example.org")
    guardada = una_venta_guardada(tipo_comprobante="FACTURA", comprobante=comprobante)
    assert venta_service._misma_venta(guardada, una_entrada(solicita_factura=True, cliente_factura=COMPRADOR))
    otro = {**COMPRADOR, "razon_social": "Otra persona"}
    assert not venta_service._misma_venta(guardada, una_entrada(solicita_factura=True, cliente_factura=otro))


def test_reenvio_identico_devuelve_la_original_sin_tocar_nada():
    sesion, guardada = MagicMock(), una_venta_guardada()
    with patch(f"{SERVICIO}.venta_repository.buscar_por_origen", return_value=guardada), \
            patch(f"{INTEGRACIONES}.validar_turno") as validar:
        assert venta_service.registrar(sesion, una_entrada(), un_cajero()) == (guardada, False)
    validar.assert_not_called()
    sesion.commit.assert_not_called()


def test_reenvio_con_otro_contenido_es_conflicto():
    with patch(f"{SERVICIO}.venta_repository.buscar_por_origen", return_value=una_venta_guardada()), \
            pytest.raises(Conflicto, match="otro contenido"):
        venta_service.registrar(MagicMock(), una_entrada(monto_recibido="50.00"), un_cajero())


# --- Registro de la venta ----------------------------------------------------------------------

@pytest.fixture
def entorno():
    """Reemplaza repositorios, integraciones y servicios usados por registrar()."""
    producto = un_producto()
    guardadas = []

    def guardar(sesion, venta):
        venta.id = 7
        guardadas.append(venta)

    # venta_service y venta_carrito comparten el mismo mock de integraciones, así la prueba
    # de orden ve en una sola secuencia validar_turno, bloquear_productos y descontar_stock.
    with patch(f"{SERVICIO}.venta_repository") as repositorio, \
            patch(f"{SERVICIO}.integraciones") as integraciones, \
            patch(f"{CARRITO}.integraciones", integraciones), \
            patch(f"{CARRITO}.promocion_service.mejor_descuento", return_value={}), \
            patch(f"{SERVICIO}.cliente_service") as clientes, \
            patch(f"{SERVICIO}.comprobante_service") as comprobantes:
        repositorio.buscar_por_origen.return_value = None
        repositorio.guardar.side_effect = guardar
        repositorio.buscar_por_id.return_value = SimpleNamespace(id=7, comprobante=None)
        integraciones.bloquear_productos.return_value = {1: producto}
        yield SimpleNamespace(repositorio=repositorio, integraciones=integraciones, clientes=clientes,
                              comprobantes=comprobantes, producto=producto, guardadas=guardadas)


def test_registrar_en_efectivo_calcula_vuelto_descuenta_stock_y_registra_en_caja(entorno):
    sesion, cajero = MagicMock(), un_cajero()
    venta, creada = venta_service.registrar(sesion, una_entrada(), cajero)

    assert creada is True and venta.id == 7
    guardada = entorno.guardadas[0]
    assert (guardada.total, guardada.vuelto, guardada.iva) == (Decimal("13.40"), Decimal("6.60"), Decimal("1.75"))
    assert guardada.subtotal == Decimal("11.65") and guardada.tipo_comprobante == "TICKET"
    assert guardada.id_usuario == cajero.id and guardada.fecha_hora.tzinfo == ZONA_ECUADOR
    assert [d.cantidad for d in guardada.detalles] == [Decimal(2)]

    integraciones = entorno.integraciones
    integraciones.descontar_stock.assert_called_once_with(sesion, entorno.producto, Decimal(2), 7, cajero)
    integraciones.registrar_cobro_caja.assert_called_once_with(sesion, 1, cajero, 7, Decimal("13.40"), "EFECTIVO")
    integraciones.registrar_fiado.assert_not_called()
    sesion.commit.assert_called_once()
    sesion.rollback.assert_not_called()


def test_registrar_valida_el_turno_antes_de_bloquear_productos(entorno):
    """DA-02: orden único de bloqueos (turno → productos)."""
    venta_service.registrar(MagicMock(), una_entrada(), un_cajero())
    nombres = [nombre for nombre, *_ in entorno.integraciones.mock_calls]
    assert nombres.index("validar_turno") < nombres.index("bloquear_productos") < nombres.index("descontar_stock")


def test_registrar_con_pago_insuficiente_no_guarda_ni_descuenta(entorno):
    sesion = MagicMock()
    with pytest.raises(ErrorNegocio, match="no cubre el total"):
        venta_service.registrar(sesion, una_entrada(monto_recibido="10.00"), un_cajero())
    entorno.repositorio.guardar.assert_not_called()
    entorno.integraciones.descontar_stock.assert_not_called()
    sesion.rollback.assert_called_once()
    sesion.commit.assert_not_called()


def test_registrar_a_fiado_valida_el_credito_y_registra_la_deuda(entorno):
    sesion, cajero = MagicMock(), un_cajero()
    venta_service.registrar(sesion, una_entrada(medio_pago="FIADO", monto_recibido=None, id_cliente=5), cajero)
    entorno.clientes.validar_venta.assert_called_once_with(sesion, 5, True)
    entorno.integraciones.registrar_fiado.assert_called_once_with(sesion, 5, 7, Decimal("13.40"), cajero)
    guardada = entorno.guardadas[0]
    assert (guardada.monto_recibido, guardada.vuelto) == (Decimal("13.40"), Decimal("0.00"))


def test_si_falla_el_fiado_se_revierte_toda_la_venta(entorno):
    sesion = MagicMock()
    entorno.integraciones.registrar_fiado.side_effect = Conflicto("Crédito insuficiente.")
    with pytest.raises(Conflicto, match="Crédito insuficiente"):
        venta_service.registrar(sesion, una_entrada(medio_pago="FIADO", monto_recibido=None, id_cliente=5), un_cajero())
    sesion.rollback.assert_called_once()
    sesion.commit.assert_not_called()


def test_registrar_con_factura_crea_el_comprobante_y_lo_envia_despues_del_cobro(entorno):
    sesion = MagicMock()
    # Un solo registro de eventos para comparar el commit con el envío al SRI.
    orden = MagicMock()
    orden.attach_mock(sesion.commit, "commit")
    orden.attach_mock(entorno.comprobantes.enviar, "enviar")
    con_comprobante = SimpleNamespace(id=7, comprobante=SimpleNamespace(id=30))
    entorno.repositorio.buscar_por_id.return_value = con_comprobante
    venta_service.registrar(sesion, una_entrada(solicita_factura=True, cliente_factura=COMPRADOR), un_cajero())

    guardada = entorno.guardadas[0]
    assert guardada.tipo_comprobante == "FACTURA"
    entorno.comprobantes.crear_para_venta.assert_called_once_with(sesion, guardada, Comprador(**COMPRADOR))
    entorno.comprobantes.enviar.assert_called_once_with(sesion, 30)
    # DA-05: el envío al SRI ocurre después de confirmar el cobro. Si se enviara dentro de la
    # transacción y luego fallara el commit, saldría una factura de una venta revertida.
    assert orden.mock_calls == [call.commit(), call.enviar(sesion, 30)]


def test_envio_simultaneo_del_mismo_id_origen_devuelve_la_venta_ganadora(entorno):
    original = una_venta_guardada()
    entorno.repositorio.buscar_por_origen.side_effect = [None, original]
    entorno.repositorio.guardar.side_effect = IntegrityError("INSERT", {}, Exception("venta.id_origen duplicado"))
    assert venta_service.registrar(MagicMock(), una_entrada(), un_cajero()) == (original, False)


def test_otro_error_de_integridad_no_se_oculta(entorno):
    entorno.repositorio.guardar.side_effect = IntegrityError("INSERT", {}, Exception("fk_producto"))
    with pytest.raises(IntegrityError):
        venta_service.registrar(MagicMock(), una_entrada(), un_cajero())


def test_obtener_y_listar():
    sesion = MagicMock()
    with patch(f"{SERVICIO}.venta_repository") as repositorio:
        repositorio.buscar_por_id.return_value = None
        with pytest.raises(NoEncontrado, match="La venta no existe"):
            venta_service.obtener(sesion, 99)
        repositorio.listar.return_value = ["v"]
        assert venta_service.listar(sesion, None, None, 1, "ANULADA", 10) == ["v"]
        repositorio.listar.assert_called_once_with(sesion, None, None, 1, "ANULADA", 10)
