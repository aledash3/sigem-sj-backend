"""Serialización y persistencia de la auditoría dentro de la transacción del solicitante."""

import json
from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from app.models.bitacora_auditoria import BitacoraAuditoria
from app.services import bitacora_service as servicio


@pytest.mark.parametrize("detalle", [None, "", "acción manual", '{"id": 7}'])
def test_texto_y_nulos_no_se_codifican_dos_veces(detalle):
    assert servicio._como_texto(detalle) == detalle


def test_detalles_conservan_unicode_precision_y_fecha():
    texto = servicio._como_texto(
        {"acción": "crédito", "valores": [Decimal("10.50"), date(2026, 3, 1), False, None]}
    )
    assert "crédito" in texto
    assert json.loads(texto) == {
        "acción": "crédito",
        "valores": ["10.50", "2026-03-01", False, None],
    }


def test_registrar_delega_sin_confirmar_la_transaccion():
    sesion = MagicMock()
    with patch.object(servicio.bitacora_repository, "agregar") as agregar:
        servicio.registrar(sesion, 7, "cliente", "LIMITE", {"limite": 10}, {"limite": 15})
    agregar.assert_called_once()
    db, evento = agregar.call_args.args
    assert db is sesion
    assert isinstance(evento, BitacoraAuditoria)
    assert (evento.id_usuario, evento.entidad, evento.accion) == (7, "cliente", "LIMITE")
    assert json.loads(evento.detalle_anterior) == {"limite": 10}
    assert json.loads(evento.detalle_nuevo) == {"limite": 15}
    sesion.commit.assert_not_called()
    sesion.rollback.assert_not_called()


@pytest.mark.parametrize("entidad", [None, "pedido_proveedor"])
def test_listar_respeta_filtro_limite_y_orden(entidad):
    sesion = MagicMock()
    eventos = [BitacoraAuditoria(id_usuario=7), BitacoraAuditoria(id_usuario=2)]
    with patch.object(servicio.bitacora_repository, "listar", return_value=eventos) as listar:
        assert servicio.listar(sesion, entidad, 2) == eventos
    listar.assert_called_once_with(sesion, entidad, 2)
