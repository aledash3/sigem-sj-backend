"""Reglas de crédito y cobros con repositorios simulados."""

from datetime import date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.models.cliente import Abono, AplicacionAbono, Fiado
from app.models.venta import ZONA_ECUADOR
from app.schemas.cliente_schema import AbonoEntrada, ClienteEntrada
from app.services import cliente_service as servicio
from app.services.errores import Conflicto, ErrorNegocio, NoEncontrado

ACTOR = SimpleNamespace(id=7)
DATOS = ClienteEntrada(
    identificacion="1710034065",
    nombre_completo="Ana Paz",
    correo="ana@example.org",
    telefono="0991112222",
)


@pytest.fixture
def sesion():
    db = MagicMock()
    db.get.return_value = SimpleNamespace(**DATOS.model_dump(), id=1, limite=Decimal(20))
    return db


def deuda(venta, monto):
    return Fiado(
        id_cliente=1, id_venta=venta, monto=Decimal(monto), pendiente=Decimal(monto), anulado=False
    )


def test_registro_y_busqueda_sin_espacios(sesion):
    cliente = servicio.registrar(sesion, DATOS)
    assert cliente.identificacion == DATOS.identificacion
    sesion.add.assert_called_once_with(cliente)
    sesion.commit.assert_called_once()
    with patch.object(servicio.repo, "buscar", return_value=[cliente]) as buscar:
        assert servicio.buscar(sesion, " Ana ") == [cliente]
        buscar.assert_called_once_with(sesion, "Ana")


def test_factura_usa_los_datos_del_cliente(sesion):
    comprador = servicio.datos_facturacion(sesion, 1)
    assert comprador.identificacion == DATOS.identificacion
    assert comprador.razon_social == DATOS.nombre_completo
    assert comprador.correo == DATOS.correo


@pytest.mark.parametrize("fiado,error", [(True, Conflicto), (False, NoEncontrado)])
def test_venta_con_cliente_inexistente(sesion, fiado, error):
    sesion.get.return_value = None
    with pytest.raises(error):
        servicio.validar_venta(sesion, 99, fiado)


def test_fiado_al_limite_sin_confirmar_transaccion_de_ventas(sesion):
    with patch.object(servicio.repo, "pendientes", return_value=[deuda(3, 12)]):
        servicio.registrar_fiado(sesion, 1, 4, Decimal(8), ACTOR)
    fiado = sesion.add.call_args.args[0]
    assert (fiado.id_cliente, fiado.id_venta, fiado.pendiente, fiado.monto) == (1, 4, 8, 8)
    sesion.commit.assert_not_called()


def test_un_centavo_sobre_limite_no_genera_deuda(sesion):
    with (
        patch.object(servicio.repo, "pendientes", return_value=[deuda(3, 12)]),
        pytest.raises(Conflicto, match="límite"),
    ):
        servicio.registrar_fiado(sesion, 1, 4, Decimal("8.01"), ACTOR)
    sesion.add.assert_not_called()


def test_limite_inferior_al_saldo_no_cambia(sesion):
    with (
        patch.object(servicio.repo, "pendientes", return_value=[deuda(3, 12)]),
        pytest.raises(Conflicto, match="saldo pendiente"),
    ):
        servicio.cambiar_limite(sesion, 1, Decimal(11), ACTOR)
    assert sesion.get.return_value.limite == 20
    sesion.rollback.assert_called_once()


def test_abono_se_reparte_en_orden_y_se_cobra_una_vez(sesion):
    deudas = [deuda(9, 6), deuda(10, 8)]

    def asignar_id(objeto):
        if isinstance(objeto, Abono):
            objeto.id = 43

    sesion.add.side_effect = asignar_id
    with (
        patch.object(servicio.caja_service, "_turno"),
        patch.object(servicio.repo, "pendientes", return_value=deudas),
        patch.object(servicio.caja_service, "registrar_abono") as cobrar,
    ):
        servicio.abonar(sesion, 1, AbonoEntrada(monto=10, id_turno=5), ACTOR)
    aplicaciones = [
        c.args[0] for c in sesion.add.call_args_list if isinstance(c.args[0], AplicacionAbono)
    ]
    assert [(a.id_abono, a.id_venta, a.monto) for a in aplicaciones] == [(43, 9, 6), (43, 10, 4)]
    assert [d.pendiente for d in deudas] == [0, 4]
    cobrar.assert_called_once_with(sesion, 5, ACTOR, 43, Decimal(10))
    sesion.commit.assert_called_once()


def test_no_cobra_si_abono_excede_deuda(sesion):
    with (
        patch.object(servicio.caja_service, "_turno"),
        patch.object(servicio.repo, "pendientes", return_value=[deuda(7, 2)]),
        patch.object(servicio.caja_service, "registrar_abono") as cobrar,
        pytest.raises(Conflicto, match="supera"),
    ):
        servicio.abonar(sesion, 1, AbonoEntrada(monto=3, id_turno=5), ACTOR)
    cobrar.assert_not_called()
    sesion.add.assert_not_called()
    sesion.rollback.assert_called_once()


def test_no_anula_fiado_con_abonos(sesion):
    fiado = deuda(9, 12)
    fiado.pendiente = Decimal(5)
    sesion.get.side_effect = [SimpleNamespace(id_cliente=1), sesion.get.return_value, fiado]
    with pytest.raises(Conflicto, match="abonos"):
        servicio.revertir_fiado(sesion, 9, ACTOR)
    assert (fiado.anulado, fiado.pendiente) == (False, 5)


def test_historial_rechaza_rango_invertido(sesion):
    with pytest.raises(ErrorNegocio, match="fecha inicial"):
        servicio.historial(sesion, 1, date(2026, 1, 2), date(2026, 1, 1))
    sesion.scalars.assert_not_called()


@pytest.mark.parametrize("dias,mora", [(30, False), (31, True)])
def test_mora_se_cuenta_por_dia_local(sesion, dias, mora):
    ahora = datetime(2026, 3, 1, 1, tzinfo=ZONA_ECUADOR)
    fiado = deuda(9, 5)
    fiado.fecha = ahora - timedelta(days=dias)
    sesion.scalars.side_effect = [SimpleNamespace(all=lambda: [fiado]), []]
    with (
        patch.object(servicio, "ahora_ecuador", return_value=ahora),
        patch.object(
            servicio.parametro_service, "valor", side_effect=lambda db, k, defecto: defecto
        ),
        patch.object(servicio.repo, "preferencias", return_value=(False, [], None)),
    ):
        ficha = servicio.ficha(sesion, 1)
    assert ficha.en_mora is mora
    assert ficha.saldo == 5
    assert ficha.movimientos[0].referencia == 9
