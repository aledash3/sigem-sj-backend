"""Pruebas unitarias aisladas de comprobante_service (RF-VEN-10 y 11), sin base de datos."""

from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.models.venta import ZONA_ECUADOR
from app.services import comprobante_service, sri
from app.services.errores import Conflicto, ErrorNegocio, NoEncontrado

SERVICIO = "app.services.comprobante_service"
PARAMETROS = {"ruc": "1790012345001", "razon_social": "Minimarket San José"}


def _valor(parametros):
    """Imita parametro_service.valor(sesion, clave, por_defecto) con un diccionario."""
    return lambda sesion, clave, por_defecto=None: parametros.get(clave, por_defecto)


def _comprobante(estado="PENDIENTE", intentos=0):
    return SimpleNamespace(id=30, estado=estado, intentos=intentos, clave_acceso="1" * 49, xml="<factura/>",
                           ultimo_error=None, simulado=False, numero_autorizacion=None, fecha_autorizacion=None)


# --- Emisor y numeración -----------------------------------------------------------------------

def test_emisor_usa_los_valores_por_defecto_de_la_serie():
    with patch(f"{SERVICIO}.parametro_service.valor", side_effect=_valor(PARAMETROS)):
        emisor = comprobante_service.emisor(MagicMock())
    assert emisor == sri.Emisor(ruc="1790012345001", razon_social="Minimarket San José", direccion="S/N",
                                establecimiento="001", punto_emision="001", ambiente="1")


@pytest.mark.parametrize("faltante", ["ruc", "razon_social"])
def test_emisor_sin_ruc_o_razon_social_no_puede_facturar(faltante):
    parametros = {k: v for k, v in PARAMETROS.items() if k != faltante}
    with patch(f"{SERVICIO}.parametro_service.valor", side_effect=_valor(parametros)), \
            pytest.raises(ErrorNegocio, match="Configure los parámetros ruc y razon_social"):
        comprobante_service.emisor(MagicMock())


def test_secuencial_usa_el_siguiente_numero_y_lo_avanza():
    parametro = SimpleNamespace(valor="25")
    with patch(f"{SERVICIO}.venta_repository.bloquear_parametro", return_value=parametro) as bloquear:
        assert comprobante_service._siguiente_secuencial(MagicMock()) == 25
    assert parametro.valor == "26"
    assert bloquear.call_args.args[1] == "secuencial_factura"


def test_secuencial_sin_configurar_empieza_en_uno_y_crea_el_parametro():
    sesion = MagicMock()
    with patch(f"{SERVICIO}.venta_repository.bloquear_parametro", return_value=None):
        assert comprobante_service._siguiente_secuencial(sesion) == 1
    creado = sesion.add.call_args.args[0]
    assert (creado.clave, creado.valor) == ("secuencial_factura", "2")


def test_secuencial_agotado():
    parametro = SimpleNamespace(valor=str(comprobante_service.MAXIMO_SECUENCIAL + 1))
    with patch(f"{SERVICIO}.venta_repository.bloquear_parametro", return_value=parametro), \
            pytest.raises(ErrorNegocio, match="Se agotó la numeración"):
        comprobante_service._siguiente_secuencial(MagicMock())
    assert parametro.valor == str(comprobante_service.MAXIMO_SECUENCIAL + 1)  # no se avanzó


def test_crear_para_venta_arma_clave_xml_y_queda_pendiente():
    sesion = MagicMock()
    venta = SimpleNamespace(
        fecha_hora=datetime(2026, 12, 12, 19, 0, tzinfo=ZONA_ECUADOR), medio_pago="EFECTIVO",
        subtotal_iva_0=Decimal("0.00"), subtotal_gravado=Decimal("11.65"), descuento=Decimal("0.00"),
        total=Decimal("13.40"),
        detalles=[SimpleNamespace(id_producto=1, nombre_producto="Queso", cantidad=Decimal(2),
                                  tarifa_iva=Decimal(15), base_imponible=Decimal("11.65"),
                                  iva=Decimal("1.75"), descuento=Decimal("0.00"))],
    )
    comprador = sri.Comprador("1710034065", "Ana Pérez", "ana@example.org")
    with patch(f"{SERVICIO}.parametro_service.valor", side_effect=_valor(PARAMETROS)), \
            patch(f"{SERVICIO}._siguiente_secuencial", return_value=7), \
            patch(f"{SERVICIO}.ComprobanteSRI") as modelo:
        comprobante_service.crear_para_venta(sesion, venta, comprador)

    datos = modelo.call_args.kwargs
    assert (datos["estado"], datos["secuencial"], datos["tipo_identificacion"]) == ("PENDIENTE", 7, "05")
    assert datos["clave_acceso"].startswith("12122026011790012345001" + "1" + "001001000000007")
    assert len(datos["clave_acceso"]) == 49
    assert f"<claveAcceso>{datos['clave_acceso']}</claveAcceso>" in datos["xml"]
    sesion.add.assert_called_once_with(modelo.return_value)
    sesion.flush.assert_called_once()
    sesion.commit.assert_not_called()  # se confirma junto con la venta


def test_obtener_y_listar():
    sesion = MagicMock()
    with patch(f"{SERVICIO}.venta_repository") as repositorio:
        repositorio.buscar_comprobante.return_value = None
        with pytest.raises(NoEncontrado, match="El comprobante no existe"):
            comprobante_service.obtener(sesion, 9)
        repositorio.listar_comprobantes.return_value = ["c"]
        assert comprobante_service.listar(sesion, "PENDIENTE", 5) == ["c"]
        repositorio.listar_comprobantes.assert_called_once_with(sesion, "PENDIENTE", 5)


# --- Envío al SRI (DA-05) ----------------------------------------------------------------------

def _enviar(comprobante, resultado=None, error=None):
    sesion = MagicMock()
    with patch(f"{SERVICIO}.venta_repository.buscar_comprobante", return_value=comprobante) as buscar, \
            patch(f"{SERVICIO}.sri.enviar", return_value=resultado, side_effect=error) as enviar:
        devuelto = comprobante_service.enviar(sesion, 30)
    return sesion, devuelto, buscar, enviar


def test_sri_sin_conexion_deja_pendiente_y_registra_el_intento():
    comprobante = _comprobante(intentos=1)
    sesion, devuelto, buscar, _ = _enviar(comprobante, error=sri.SinConexionSRI("Tiempo agotado"))
    assert devuelto is comprobante
    assert (comprobante.estado, comprobante.intentos, comprobante.ultimo_error) == ("PENDIENTE", 2, "Tiempo agotado")
    buscar.assert_any_call(sesion, 30, bloquear=True)
    sesion.commit.assert_called_once()  # el intento queda guardado


def test_sri_sin_mensaje_usa_un_error_generico():
    comprobante = _comprobante()
    _enviar(comprobante, error=sri.SinConexionSRI())
    assert comprobante.ultimo_error == "El SRI no respondió."


def test_autorizacion_guarda_numero_y_limpia_el_error():
    comprobante = _comprobante()
    comprobante.ultimo_error = "Intento anterior fallido"
    fecha = datetime(2026, 12, 12, 20, 0, tzinfo=ZONA_ECUADOR)
    _, _, _, enviar = _enviar(comprobante, sri.ResultadoSRI(True, "AUT-123", fecha, None, simulado=True))
    enviar.assert_called_once_with("1" * 49, "<factura/>")  # misma clave en cada reintento
    assert (comprobante.estado, comprobante.numero_autorizacion) == ("AUTORIZADO", "AUT-123")
    assert comprobante.fecha_autorizacion == fecha and comprobante.ultimo_error is None
    assert comprobante.simulado is True


def test_autorizacion_sin_fecha_usa_la_hora_de_ecuador():
    comprobante = _comprobante()
    _enviar(comprobante, sri.ResultadoSRI(True, "AUT-1", None, None, simulado=False))
    assert comprobante.fecha_autorizacion.tzinfo == ZONA_ECUADOR


def test_rechazo_guarda_el_motivo_recortado():
    comprobante = _comprobante()
    _enviar(comprobante, sri.ResultadoSRI(False, None, None, "X" * 600, simulado=False))
    assert comprobante.estado == "RECHAZADO" and len(comprobante.ultimo_error) == 500
    otro = _comprobante()
    _enviar(otro, sri.ResultadoSRI(False, None, None, None, simulado=False))
    assert otro.ultimo_error == "Rechazado por el SRI."


@pytest.mark.parametrize("comprobante, error", [(None, NoEncontrado), (_comprobante("AUTORIZADO"), Conflicto)])
def test_solo_se_envian_comprobantes_pendientes(comprobante, error):
    sesion = MagicMock()
    with patch(f"{SERVICIO}.venta_repository.buscar_comprobante", return_value=comprobante), \
            patch(f"{SERVICIO}.sri.enviar") as enviar, pytest.raises(error):
        comprobante_service.enviar(sesion, 30)
    enviar.assert_not_called()
    sesion.rollback.assert_called_once()


def test_enviar_pendientes_procesa_cada_uno_en_su_propia_transaccion():
    sesion = MagicMock()
    pendientes = [SimpleNamespace(id=3), SimpleNamespace(id=5)]
    with patch(f"{SERVICIO}.venta_repository.listar_comprobantes", return_value=pendientes) as listar, \
            patch(f"{SERVICIO}.enviar", side_effect=lambda s, i: f"enviado-{i}") as enviar:
        assert comprobante_service.enviar_pendientes(sesion, limite=10) == ["enviado-3", "enviado-5"]
    listar.assert_called_once_with(sesion, "PENDIENTE", 10)
    assert [c.args[1] for c in enviar.call_args_list] == [3, 5]
