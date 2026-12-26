"""Pruebas unitarias aisladas para el servicio de caja (sin base de datos)."""

from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.rol import ADMINISTRADOR
from app.schemas.caja_schema import Apertura, Arqueo, MovimientoEntrada
from app.services import caja_service
from app.services.errores import Conflicto, ErrorNegocio, NoEncontrado, SinPermiso


def _actor(id_usuario: int = 10, rol: str = "CAJERO") -> SimpleNamespace:
    return SimpleNamespace(id=id_usuario, rol=SimpleNamespace(nombre=rol))


def _turno_obj(
    id_turno: int = 1,
    id_usuario: int = 10,
    estado: str = "ABIERTO",
    monto_inicial: Decimal = Decimal("50.00"),
) -> SimpleNamespace:
    return SimpleNamespace(
        id=id_turno,
        id_usuario=id_usuario,
        estado=estado,
        fecha_apertura=datetime(2026, 12, 1, 8, 0, tzinfo=UTC),
        fecha_cierre=None,
        monto_inicial=monto_inicial,
        efectivo_contado=None,
        transferencias_verificadas=None,
        diferencia=None,
        observacion=None,
    )


def _integrity_error(mensaje: str) -> IntegrityError:
    return IntegrityError("INSERT", {}, Exception(mensaje))


def test_turno_no_encontrado():
    sesion = MagicMock()
    with (
        patch("app.services.caja_service.repositorio.buscar", return_value=None),
        pytest.raises(NoEncontrado, match="no existe"),
    ):
        caja_service._turno(sesion, 99, _actor())


def test_turno_permisos_lectura_y_escritura():
    sesion = MagicMock()
    turno = _turno_obj(id_usuario=10, estado="ABIERTO")

    with patch("app.services.caja_service.repositorio.buscar", return_value=turno):
        with pytest.raises(SinPermiso):
            caja_service._turno(sesion, 1, _actor(id_usuario=20, rol="CAJERO"))

        admin = _actor(id_usuario=1, rol=ADMINISTRADOR)
        assert caja_service._turno(sesion, 1, admin, escribir=False) is turno

        with pytest.raises(SinPermiso):
            caja_service._turno(sesion, 1, admin, escribir=True)


def test_turno_cerrado_al_escribir_lanza_conflicto():
    sesion = MagicMock()
    turno = _turno_obj(id_usuario=10, estado="CERRADO")
    with (
        patch("app.services.caja_service.repositorio.buscar", return_value=turno),
        pytest.raises(Conflicto, match="cerrado"),
    ):
        caja_service._turno(sesion, 1, _actor(10), escribir=True)


def test_abrir_turno_exitoso_y_conflicto():
    sesion = MagicMock()
    actor = _actor(10)
    datos = Apertura(monto_inicial=Decimal("50.00"))

    def simular_guardar(_s, turno):
        turno.id = 7
        turno.estado = "ABIERTO"
        turno.fecha_apertura = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)

    with patch("app.services.caja_service.repositorio.guardar", side_effect=simular_guardar):
        resumen = caja_service.abrir(sesion, datos, actor)

    assert resumen.id == 7
    assert resumen.estado == "ABIERTO"
    assert resumen.efectivo_esperado == Decimal("50.00")
    sesion.commit.assert_called_once()

    sesion_err = MagicMock()
    with patch(
        "app.services.caja_service.repositorio.guardar",
        side_effect=_integrity_error("duplicate uq_caja_abierta"),
    ), pytest.raises(Conflicto, match="turno abierto"):
        caja_service.abrir(sesion_err, datos, actor)
    sesion_err.rollback.assert_called_once()

    sesion_otro = MagicMock()
    with patch(
        "app.services.caja_service.repositorio.guardar",
        side_effect=_integrity_error("otro error"),
    ), pytest.raises(IntegrityError):
        caja_service.abrir(sesion_otro, datos, actor)


def test_consultar_acumula_totales_y_efectivo_esperado():
    sesion = MagicMock()
    turno = _turno_obj(id_turno=3, id_usuario=10, monto_inicial=Decimal("100.00"))
    filas = [
        (3, "VENTA", "EFECTIVO", Decimal("45.50")),
        (3, "VENTA", "TRANSFERENCIA", Decimal("20.00")),
        (3, "VENTA", "QR", Decimal("10.00")),
        (3, "VENTA", "FIADO", Decimal("15.00")),
        (3, "INGRESO", "EFECTIVO", Decimal("12.00")),
        (3, "ABONO", "EFECTIVO", Decimal("8.00")),
        (3, "EGRESO", "EFECTIVO", Decimal("5.50")),
    ]
    with (
        patch("app.services.caja_service.repositorio.buscar", return_value=turno),
        patch("app.services.caja_service.repositorio.totales_por_turno", return_value=filas),
    ):
        resumen = caja_service.consultar(sesion, 3, _actor(10))

    assert resumen.ventas_efectivo == Decimal("45.50")
    assert resumen.ventas_transferencia == Decimal("30.00")
    assert resumen.ventas_fiado == Decimal("15.00")
    assert resumen.ingresos == Decimal("20.00")
    assert resumen.egresos == Decimal("5.50")
    assert resumen.efectivo_esperado == Decimal("160.00")


def test_mover_registra_movimiento_en_turno_abierto():
    sesion = MagicMock()
    turno = _turno_obj(id_turno=2, id_usuario=10)
    datos = MovimientoEntrada(tipo="INGRESO", monto=Decimal("25.00"), concepto="Cambio")

    with (
        patch("app.services.caja_service.repositorio.buscar", return_value=turno),
        patch("app.services.caja_service.repositorio.guardar") as guardar_mock,
    ):
        mov = caja_service.mover(sesion, 2, _actor(10), datos)

    assert mov.id_turno == 2
    assert mov.tipo == "INGRESO"
    assert mov.monto == Decimal("25.00")
    guardar_mock.assert_called_once()
    sesion.commit.assert_called_once()


def test_registrar_venta_y_abono_validaciones_y_duplicado():
    sesion = MagicMock()
    turno = _turno_obj(id_turno=4, id_usuario=10)
    actor = _actor(10)

    with (
        patch("app.services.caja_service.repositorio.buscar", return_value=turno),
        patch("app.services.caja_service.repositorio.guardar") as guardar_mock,
    ):
        caja_service.registrar_venta(sesion, 4, actor, 101, Decimal("12.34"), "QR")
        caja_service.registrar_abono(sesion, 4, actor, "abono-1", Decimal("5.00"))
        assert guardar_mock.call_count == 2
        sesion.commit.assert_not_called()

        with pytest.raises(ErrorNegocio, match="identificador"):
            caja_service.registrar_venta(sesion, 4, actor, "   ", Decimal("1.00"), "EFECTIVO")

        with pytest.raises(ErrorNegocio, match="identificador"):
            caja_service.registrar_venta(sesion, 4, actor, "x" * 65, Decimal("1.00"), "EFECTIVO")

        with pytest.raises(ErrorNegocio, match="Medio de pago"):
            caja_service.registrar_venta(sesion, 4, actor, 1, Decimal("1.00"), "BITCOIN")

        for monto_malo in (Decimal(0), Decimal("-1.00"), Decimal("1.234"), Decimal("NaN")):
            with pytest.raises(ErrorNegocio, match="monto"):
                caja_service.registrar_venta(sesion, 4, actor, 1, monto_malo, "EFECTIVO")

    with (
        patch("app.services.caja_service.repositorio.buscar", return_value=turno),
        patch(
            "app.services.caja_service.repositorio.guardar",
            side_effect=_integrity_error("uq_caja_origen"),
        ),pytest.raises(Conflicto, match="ya se registró")
    ):
        caja_service.registrar_venta(sesion, 4, actor, 101, Decimal("10.00"), "EFECTIVO")


def test_registrar_anulacion_venta():
    sesion = MagicMock()
    admin = _actor(99, rol=ADMINISTRADOR)

    with (
        patch("app.services.caja_service.repositorio.buscar", return_value=None),
        pytest.raises(NoEncontrado),
    ):
        caja_service.registrar_anulacion_venta(sesion, 1, admin, 55, Decimal("10.00"))

    cerrado = _turno_obj(estado="CERRADO")
    with (
        patch("app.services.caja_service.repositorio.buscar", return_value=cerrado),
        patch("app.services.caja_service.repositorio.guardar") as guardar_mock,
    ):
        assert caja_service.registrar_anulacion_venta(sesion, 1, admin, 55, Decimal("10.00")) is False
        guardar_mock.assert_not_called()

    abierto = _turno_obj(id_turno=5, id_usuario=10, estado="ABIERTO")
    with (
        patch("app.services.caja_service.repositorio.buscar", return_value=abierto),
        patch("app.services.caja_service.repositorio.guardar") as guardar_mock,
    ):
        assert caja_service.registrar_anulacion_venta(sesion, 5, admin, 55, Decimal("10.00")) is True
        mov = guardar_mock.call_args[0][1]
        assert mov.tipo == "EGRESO"
        assert mov.id_origen == "anulacion-55"


def test_cerrar_turno_exacto_y_con_diferencia():
    sesion = MagicMock()
    actor = _actor(10)
    turno = _turno_obj(id_turno=6, id_usuario=10, monto_inicial=Decimal("50.00"))

    with (
        patch("app.services.caja_service.repositorio.buscar", return_value=turno),
        patch("app.services.caja_service.repositorio.totales_por_turno", return_value=[]),
        patch("app.services.caja_service.bitacora_service.registrar") as bitacora_mock,
    ):
        with pytest.raises(ErrorNegocio, match="Justifique"):
            caja_service.cerrar(
                sesion,
                6,
                actor,
                Arqueo(
                    efectivo_contado=Decimal("45.00"),
                    transferencias_verificadas=Decimal("0.00"),
                    observacion=None,
                ),
            )

        cierre = caja_service.cerrar(
            sesion,
            6,
            actor,
            Arqueo(
                efectivo_contado=Decimal("50.00"),
                transferencias_verificadas=Decimal("0.00"),
                observacion=None,
            ),
        )

    assert cierre.estado == "CERRADO"
    assert cierre.diferencia == Decimal("0.00")
    bitacora_mock.assert_called_once()
    sesion.commit.assert_called_once()
