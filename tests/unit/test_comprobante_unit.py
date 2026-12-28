from unittest.mock import MagicMock, patch

import pytest

from app.models.comprobante_sri import AUTORIZADO, PENDIENTE, ComprobanteSRI
from app.services import comprobante_service as servicio
from app.services.errores import Conflicto, ErrorNegocio

REPO = servicio.venta_repository


def test_reintento_conserva_numero_y_clave():
    db = MagicMock()
    factura = ComprobanteSRI(
        id=9,
        estado=PENDIENTE,
        intentos=0,
        clave_acceso="clave",
        xml="<factura/>",
        establecimiento="001",
        punto_emision="002",
        secuencial=3,
    )
    aprobado = servicio.sri.ResultadoSRI(True, "OK", None, None, True)
    with (
        patch.object(REPO, "buscar_comprobante", return_value=factura),
        patch.object(REPO, "listar_comprobantes", return_value=[factura]),
        patch.object(
            servicio.sri, "enviar", side_effect=[servicio.sri.SinConexionSRI("sin red"), aprobado]
        ) as envio,
    ):
        servicio.enviar(db, 9)
        assert (factura.estado, factura.ultimo_error) == (PENDIENTE, "sin red")
        assert servicio.enviar_pendientes(db) == [factura]
        assert factura.estado == AUTORIZADO and factura.ultimo_error is None
        assert factura.intentos == 2 and factura.numero == "001-002-000000003"
        assert [c.args for c in envio.call_args_list] == [("clave", "<factura/>")] * 2
        with pytest.raises(Conflicto):
            servicio.enviar(db, 9)
    assert envio.call_count == 2


def test_faltan_datos_del_emisor():
    with (
        patch.object(servicio.parametro_service, "valor", return_value=None),
        pytest.raises(ErrorNegocio, match="ruc"),
    ):
        servicio.emisor(MagicMock())


def test_secuencial_agotado_no_avanza():
    parametro = servicio.ParametroSistema(valor="1000000000")
    with (
        patch.object(REPO, "bloquear_parametro", return_value=parametro),
        pytest.raises(ErrorNegocio, match="agotó"),
    ):
        servicio._siguiente_secuencial(MagicMock())
    assert parametro.valor == "1000000000"
