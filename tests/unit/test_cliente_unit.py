"""Reglas de crédito y cobros con repositorios simulados."""

from datetime import date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.cliente import Abono, AplicacionAbono, Cliente, Fiado
from app.models.venta import ZONA_ECUADOR, Venta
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


@pytest.mark.parametrize("existente,error", [(1, Conflicto), (None, IntegrityError)])
def test_registro_solo_traduce_identificacion_duplicada(sesion, existente, error):
    sesion.flush.side_effect = IntegrityError("INSERT", {}, Exception("restricción"))
    sesion.scalar.return_value = existente
    with pytest.raises(error):
        servicio.registrar(sesion, DATOS)
    sesion.rollback.assert_called_once()
    sesion.commit.assert_not_called()


def test_saldo_sin_deudas_es_decimal(sesion):
    with patch.object(servicio.repo, "pendientes", return_value=[]):
        saldo = servicio.saldo(sesion, 1)
    assert isinstance(saldo, Decimal)
    assert saldo == 0


def test_limite_igual_al_saldo_audita_ambos_valores(sesion):
    limite = Decimal("12.50")
    with (
        patch.object(servicio.repo, "pendientes", return_value=[deuda(2, 10), deuda(3, "2.50")]),
        patch.object(servicio.bitacora_service, "registrar") as registrar,
    ):
        cliente = servicio.cambiar_limite(sesion, 1, limite, ACTOR)
    sesion.get.assert_called_once_with(Cliente, 1, with_for_update=True, populate_existing=True)
    registrar.assert_called_once_with(
        sesion,
        ACTOR.id,
        "cliente",
        "LIMITE",
        {"id": 1, "limite": Decimal(20)},
        {"id": 1, "limite": limite},
    )
    assert cliente.limite == limite
    sesion.commit.assert_called_once()


@pytest.mark.parametrize("fiado", [True, False])
def test_solo_venta_fiada_bloquea_cliente(sesion, fiado):
    assert servicio.validar_venta(sesion, 1, fiado) is sesion.get.return_value
    sesion.get.assert_called_once_with(Cliente, 1, with_for_update=fiado, populate_existing=fiado)


def test_reversion_cancela_deuda_una_sola_vez(sesion):
    fiado = deuda(9, 12)
    sesion.get.side_effect = [SimpleNamespace(id_cliente=1), sesion.get.return_value, fiado] * 2
    servicio.revertir_fiado(sesion, 9, ACTOR)
    assert fiado.anulado and fiado.pendiente == 0
    with pytest.raises(Conflicto, match="anulado"):
        servicio.revertir_fiado(sesion, 9, ACTOR)
    sesion.commit.assert_not_called()


def test_historial_consulta_ventas_confirmadas(sesion):
    desde = date(2026, 1, 1)
    hasta = date(2026, 1, 31)
    with patch.object(servicio.repo, "confirmadas") as consulta:
        ventas = servicio.historial(sesion, 1, desde, hasta)
    consulta.assert_called_once_with(1, desde, hasta)
    orden = consulta.return_value.order_by
    orden.assert_called_once()
    fecha, identificador = orden.call_args.args
    assert fecha.compare(Venta.fecha_hora.desc())
    assert identificador.compare(Venta.id.desc())
    sesion.scalars.assert_called_once_with(orden.return_value)
    assert ventas is sesion.scalars.return_value.all.return_value


def test_ficha_intercala_abono_y_anulacion_sin_mora(sesion):
    hoy = datetime(2026, 4, 1, tzinfo=ZONA_ECUADOR)
    anulada, vigente = deuda(8, 20), deuda(9, 10)
    anulada.fecha = datetime(2026, 1, 1)
    anulada.anulado = True
    anulada.pendiente = Decimal(0)
    vigente.fecha = hoy - timedelta(days=2)
    vigente.pendiente = Decimal(6)
    abono = Abono(id=3, fecha=hoy, monto=Decimal(4))
    sesion.scalars.side_effect = [SimpleNamespace(all=lambda: [vigente, anulada]), [abono]]
    with (
        patch.object(servicio, "ahora_ecuador", return_value=hoy),
        patch.object(servicio.parametro_service, "valor", side_effect=["5", "20", "4"]),
        patch.object(servicio.repo, "preferencias", return_value=(True, [], None)) as preferencias,
    ):
        ficha = servicio.ficha(sesion, 1)
    preferencias.assert_called_once_with(sesion, 1, hoy.date(), 20, 4)
    assert ficha.frecuente and not ficha.en_mora
    assert ficha.saldo == 6
    assert [(m.tipo, m.referencia, m.monto, m.pendiente) for m in ficha.movimientos] == [
        ("ANULADO", 8, Decimal(20), Decimal(0)),
        ("FIADO", 9, Decimal(10), Decimal(6)),
        ("ABONO", 3, Decimal(4), None),
    ]
