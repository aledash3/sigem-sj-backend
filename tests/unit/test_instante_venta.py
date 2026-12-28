from datetime import UTC, datetime

import pytest

from app.models.venta import ZONA_ECUADOR, InstanteVenta


def test_venta_en_el_cambio_de_anio_conserva_el_instante_y_el_dia_local():
    tipo = InstanteVenta()
    local = datetime(2026, 12, 31, 23, 59, 59, 999999, tzinfo=ZONA_ECUADOR)
    guardado = tipo.process_bind_param(local, None)
    assert guardado.tzinfo is UTC
    assert guardado == datetime(2027, 1, 1, 4, 59, 59, 999999, tzinfo=UTC)
    for valor in (guardado, guardado.replace(tzinfo=None)):
        leido = tipo.process_result_value(valor, None)
        assert leido.isoformat() == local.isoformat()


def test_venta_rechaza_instante_sin_zona_al_escribir():
    with pytest.raises(ValueError, match="zona horaria"):
        InstanteVenta().process_bind_param(datetime(2026, 1, 1), None)


def test_anulacion_ausente_se_conserva_nula():
    tipo = InstanteVenta()
    assert tipo.process_bind_param(None, None) is None
    assert tipo.process_result_value(None, None) is None
