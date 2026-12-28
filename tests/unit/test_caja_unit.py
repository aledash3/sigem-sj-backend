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


@pytest.fixture
def cobros():
    with (
        patch.object(caja_service.repositorio, "buscar", return_value=_turno_obj(4)),
        patch.object(caja_service.repositorio, "guardar") as guardar,
    ):
        yield guardar


def test_venta_qr_conserva_medio_y_origen(cobros):
    sesion = MagicMock()
    caja_service.registrar_venta(sesion, 4, _actor(), 101, Decimal("12.34"), "QR")
    cobros.assert_called_once()
    mov = cobros.call_args.args[1]
    assert (mov.tipo, mov.medio_pago, mov.id_origen) == ("VENTA", "QR", "101")
    assert (mov.id_turno, mov.monto) == (4, Decimal("12.34"))
    sesion.commit.assert_not_called()


def test_abono_se_registra_como_ingreso_de_efectivo(cobros):
    sesion = MagicMock()
    caja_service.registrar_abono(sesion, 4, _actor(), "abono-1", Decimal("5.00"))
    cobros.assert_called_once()
    mov = cobros.call_args.args[1]
    assert (mov.tipo, mov.medio_pago, mov.id_origen) == ("ABONO", "EFECTIVO", "abono-1")
    assert (mov.id_turno, mov.monto) == (4, Decimal("5.00"))
    sesion.commit.assert_not_called()


@pytest.mark.parametrize("origen,medio,monto,error", [
    ("   ", "EFECTIVO", "1", "identificador"),
    ("x" * 65, "EFECTIVO", "1", "identificador"),
    ("1", "BITCOIN", "1", "Medio de pago"),
    *(("1", "EFECTIVO", valor, "monto") for valor in ("0", "-1", "1.234", "NaN")),
])
def test_venta_invalida_no_guarda(cobros, origen, medio, monto, error):
    with pytest.raises(ErrorNegocio, match=error):
        caja_service.registrar_venta(MagicMock(), 4, _actor(), origen, Decimal(monto), medio)
    cobros.assert_not_called()


@pytest.mark.parametrize("detalle,excepcion", [("uq_caja_origen", Conflicto), ("otro", IntegrityError)])
def test_solo_un_origen_duplicado_es_conflicto(cobros, detalle, excepcion):
    cobros.side_effect = _integrity_error(detalle)
    with pytest.raises(excepcion):
        caja_service.registrar_venta(MagicMock(), 4, _actor(), 101, Decimal(10), "EFECTIVO")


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


@pytest.fixture
def arqueo():
    with (
        patch.object(caja_service.repositorio, "buscar", return_value=_turno_obj(6)),
        patch.object(caja_service.repositorio, "totales_por_turno", return_value=[]),
        patch.object(caja_service.bitacora_service, "registrar") as bitacora,
    ):
        yield bitacora


def test_cierre_sin_justificar_revierte(arqueo):
    sesion = MagicMock()
    datos = Arqueo(efectivo_contado=45, transferencias_verificadas=0)
    with pytest.raises(ErrorNegocio, match="Justifique"):
        caja_service.cerrar(sesion, 6, _actor(), datos)
    arqueo.assert_not_called()
    sesion.rollback.assert_called_once()
    sesion.commit.assert_not_called()


@pytest.mark.parametrize("contado,nota,diferencia", [(50, None, 0), (45, "Faltante", -5), (51, "Sobra", 1)])
def test_cierre_registra_diferencia_y_observacion(arqueo, contado, nota, diferencia):
    sesion = MagicMock()
    datos = Arqueo(efectivo_contado=contado, transferencias_verificadas=0, observacion=nota)
    cierre = caja_service.cerrar(sesion, 6, _actor(), datos)
    assert cierre.estado == "CERRADO"
    assert cierre.diferencia == Decimal(diferencia)
    arqueo.assert_called_once()
    anterior, nuevo = arqueo.call_args.args[-2:]
    assert anterior["estado"] == "ABIERTO"
    assert nuevo["diferencia"] == diferencia
    assert nuevo["observacion"] == nota
    sesion.commit.assert_called_once()
