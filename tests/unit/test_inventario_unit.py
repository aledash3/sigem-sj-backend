"""Pruebas unitarias aisladas de inventario (sin base de datos)."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.exc import IntegrityError

from app.schemas.inventario_schema import (
    AjusteEntrada,
    CaducidadEntrada,
    CodigoBarrasEntrada,
    EtiquetaEntrada,
    RecepcionEntrada,
)
from app.services import inventario_service
from app.services.errores import Conflicto, ErrorNegocio, NoEncontrado

LOTE = "app.services.inventario_service.lote_repository"
MOV = "app.services.inventario_service.movimiento_repository"
PROD = "app.services.inventario_service.producto_repository"
COMPRA = "app.services.inventario_service.compra_repository"
PEDIDO = "app.services.inventario_service.pedido_repository"
BITACORA = "app.services.inventario_service.bitacora_service"
PARAM = "app.services.inventario_service.parametro_service"
HOY = date(2026, 12, 27)
ACTOR = SimpleNamespace(id=5, nombre_completo="Bodega")
LIMITE = inventario_service.LIMITE_CANTIDAD


def _integrity(mensaje: str = "duplicado") -> IntegrityError:
    return IntegrityError("INSERT", {}, Exception(mensaje))


def _asignar_id_lote(id_lote: int):
    def guardar(_sesion, lote):
        lote.id = id_lote

    return guardar


def _producto(
    id_producto: int = 1,
    *,
    nombre: str = "Leche",
    codigo_interno: str = "P01",
    codigo_barras: str | None = None,
    activo: bool = True,
    es_perecible: bool = False,
    stock_actual: str | Decimal = "0",
    stock_minimo: str | Decimal = "5",
    costo_unitario: str | Decimal = "0.80",
    precio_venta: str | Decimal = "1.10",
) -> SimpleNamespace:
    return SimpleNamespace(
        id=id_producto,
        nombre=nombre,
        codigo_interno=codigo_interno,
        codigo_barras=codigo_barras,
        activo=activo,
        es_perecible=es_perecible,
        stock_actual=Decimal(stock_actual),
        stock_minimo=Decimal(stock_minimo),
        costo_unitario=Decimal(costo_unitario),
        precio_venta=Decimal(precio_venta),
    )


def _lote(
    id_lote: int = 1,
    id_producto: int = 1,
    *,
    disponible: str | Decimal = "5",
    inicial: str | Decimal = "10",
    codigo: str | None = "L-1",
    fecha_caducidad: date | None = None,
    costo: str | Decimal = "0.80",
    producto: SimpleNamespace | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        id=id_lote,
        id_producto=id_producto,
        cantidad_disponible=Decimal(disponible),
        cantidad_inicial=Decimal(inicial),
        codigo_lote=codigo,
        fecha_caducidad=fecha_caducidad,
        costo_unitario=Decimal(costo),
        fecha_ingreso=HOY,
        producto=producto,
    )


def _detalle(id_producto: int = 1, cantidad: str = "5", costo: str = "0.80") -> SimpleNamespace:
    return SimpleNamespace(
        id_producto=id_producto,
        cantidad=Decimal(cantidad),
        costo_unitario=Decimal(costo),
    )


def _compra(
    id_compra: int = 10,
    *,
    id_pedido: int | None = None,
    estado_recepcion: str = "PENDIENTE",
    detalles: list[SimpleNamespace] | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        id=id_compra,
        id_pedido=id_pedido,
        estado_recepcion=estado_recepcion,
        detalles=detalles if detalles is not None else [_detalle(1, "5")],
    )


def _pedido(
    id_pedido: int = 20,
    *,
    estado: str = "PENDIENTE",
    estado_recepcion: str = "PENDIENTE",
    detalles: list[SimpleNamespace] | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        id=id_pedido,
        estado=estado,
        estado_recepcion=estado_recepcion,
        detalles=detalles if detalles is not None else [_detalle(1, "5")],
    )


# ---------------------------------------------------------------- _hoy_ecuador


@pytest.mark.parametrize(
    ("instante_utc", "fecha_esperada"),
    [
        (datetime(2026, 1, 2, 2, 0, tzinfo=UTC), date(2026, 1, 1)),
        (datetime(2026, 1, 2, 5, 0, tzinfo=UTC), date(2026, 1, 2)),
    ],
)
def test_hoy_ecuador_usa_guayaquil(instante_utc, fecha_esperada):
    with patch.object(inventario_service, "datetime") as reloj:
        reloj.now.side_effect = lambda zona: instante_utc.astimezone(zona)
        assert inventario_service._hoy_ecuador() == fecha_esperada

    reloj.now.assert_called_once_with(ZoneInfo("America/Guayaquil"))


# ----------------------------------------------------------- _validar_caducidad


def test_validar_caducidad_perecedero_exige_fecha_y_rechaza_el_pasado():
    perecedero = _producto(es_perecible=True, nombre="Leche")
    with patch("app.services.inventario_service._hoy_ecuador", return_value=HOY):
        with pytest.raises(ErrorNegocio, match="Leche: la fecha de caducidad es obligatoria"):
            inventario_service._validar_caducidad(perecedero, None)
        with pytest.raises(ErrorNegocio, match="no puede estar en el pasado"):
            inventario_service._validar_caducidad(perecedero, HOY - timedelta(days=1))
        inventario_service._validar_caducidad(perecedero, HOY)
        inventario_service._validar_caducidad(perecedero, HOY + timedelta(days=1))


def test_validar_caducidad_no_perecedero_permite_sin_fecha_pero_no_pasado():
    no_perecedero = _producto(es_perecible=False, nombre="Arroz")
    with patch("app.services.inventario_service._hoy_ecuador", return_value=HOY):
        inventario_service._validar_caducidad(no_perecedero, None)
        inventario_service._validar_caducidad(no_perecedero, HOY + timedelta(days=10))
        with pytest.raises(ErrorNegocio, match="Arroz: la fecha de caducidad no puede estar en el pasado"):
            inventario_service._validar_caducidad(no_perecedero, HOY - timedelta(days=1))


# ----------------------------------------------------------- _descontar_lotes


def test_descontar_lotes_consume_fefo_hasta_cubrir_la_cantidad():
    sesion = MagicMock()
    primero = _lote(1, disponible="4", inicial="10")
    segundo = _lote(2, disponible="6", inicial="10")
    tercero = _lote(3, disponible="10", inicial="10")
    with patch(f"{LOTE}.disponibles_fefo", return_value=[primero, segundo, tercero]) as disponibles:
        usados = inventario_service._descontar_lotes(sesion, 1, Decimal(7))

    disponibles.assert_called_once_with(sesion, 1)
    assert usados == [(primero, Decimal(4)), (segundo, Decimal(3))]
    assert primero.cantidad_disponible == Decimal(0)
    assert segundo.cantidad_disponible == Decimal(3)
    assert tercero.cantidad_disponible == Decimal(10)


def test_descontar_lotes_se_detiene_cuando_ya_no_hace_falta():
    sesion = MagicMock()
    primero = _lote(1, disponible="5")
    segundo = _lote(2, disponible="5")
    with patch(f"{LOTE}.disponibles_fefo", return_value=[primero, segundo]):
        usados = inventario_service._descontar_lotes(sesion, 1, Decimal(2))

    assert usados == [(primero, Decimal(2))]
    assert primero.cantidad_disponible == Decimal(3)
    assert segundo.cantidad_disponible == Decimal(5)


def test_descontar_lotes_sin_lotes_devuelve_vacio():
    sesion = MagicMock()
    with patch(f"{LOTE}.disponibles_fefo", return_value=[]):
        assert inventario_service._descontar_lotes(sesion, 1, Decimal(2)) == []


# ------------------------------------------------------------------- _producto


def test_producto_inexistente_lanza_no_encontrado():
    sesion = MagicMock()
    with (
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=None),
        pytest.raises(NoEncontrado, match="producto no existe"),
    ):
        inventario_service._producto(sesion, 99)


# --------------------------------------------------------------------- recibir


def test_recibir_compra_sin_pedido_ingresa_lote_y_actualiza_stock():
    sesion = MagicMock()
    producto = _producto(
        es_perecible=True, stock_actual=Decimal(2), costo_unitario=Decimal("0.50")
    )
    compra = _compra(id_compra=10, detalles=[_detalle(1, "5", "0.80")])
    vencimiento = HOY + timedelta(days=30)
    datos = RecepcionEntrada(
        id_compra=10,
        caducidades=[
            CaducidadEntrada(id_producto=1, fecha_caducidad=vencimiento, codigo_lote="LOTE-1")
        ],
    )
    with (
        patch("app.services.inventario_service._hoy_ecuador", return_value=HOY),
        patch(f"{COMPRA}.buscar_id_pedido", return_value=None),
        patch(f"{COMPRA}.buscar_por_id", return_value=compra),
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto),
        patch(f"{LOTE}.buscar_por_codigo", return_value=None),
        patch(f"{LOTE}.guardar", side_effect=_asignar_id_lote(77)) as guardar_lote,
        patch(f"{MOV}.guardar") as guardar_movimiento,
        patch(f"{BITACORA}.registrar") as registrar,
    ):
        origen, id_documento, movimientos = inventario_service.recibir(sesion, datos, ACTOR)

    assert (origen, id_documento) == ("COMPRA", 10)
    assert len(movimientos) == 1
    movimiento = movimientos[0]
    assert movimiento.tipo == "ENTRADA"
    assert movimiento.cantidad == Decimal(5)
    assert movimiento.saldo == Decimal(7)
    assert movimiento.id_producto == 1
    assert movimiento.id_usuario == 5
    assert movimiento.id_lote == 77
    assert movimiento.motivo is None
    assert movimiento.referencia == "Recepción COMPRA 10"
    assert movimiento.detalle_lotes is None
    assert producto.stock_actual == Decimal(7)
    assert producto.costo_unitario == Decimal("0.80")

    lote = guardar_lote.call_args.args[1]
    assert lote.id_compra == 10
    assert lote.id_pedido is None
    assert lote.codigo_lote == "LOTE-1"
    assert lote.cantidad_inicial == Decimal(5)
    assert lote.cantidad_disponible == Decimal(5)
    assert lote.costo_unitario == Decimal("0.80")
    assert lote.fecha_ingreso == HOY
    assert lote.fecha_caducidad == vencimiento
    assert lote.id == 77

    assert compra.estado_recepcion == "RECIBIDA"
    guardar_movimiento.assert_called_once_with(sesion, movimiento)
    registrar.assert_called_once_with(
        sesion,
        5,
        "inventario",
        "RECEPCION",
        None,
        {"origen": "COMPRA", "id_documento": 10, "productos": [1]},
    )
    sesion.commit.assert_called_once_with()
    sesion.rollback.assert_not_called()
    sesion.refresh.assert_called_once_with(movimiento)


def test_recibir_compra_con_pedido_sincroniza_ambos_estados():
    sesion = MagicMock()
    producto = _producto(stock_actual=Decimal(1))
    pedido = _pedido(id_pedido=20, detalles=[_detalle(1, "4")])
    compra = _compra(id_compra=10, id_pedido=20, detalles=[_detalle(1, "4")])
    datos = RecepcionEntrada(id_compra=10)
    with (
        patch("app.services.inventario_service._hoy_ecuador", return_value=HOY),
        patch(f"{COMPRA}.buscar_id_pedido", return_value=20),
        patch(f"{PEDIDO}.buscar_por_id", return_value=pedido) as buscar_pedido,
        patch(f"{COMPRA}.listar_por_pedido", return_value=[compra]) as listar_compras,
        patch(f"{COMPRA}.buscar_por_id", return_value=compra),
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto),
        patch(f"{LOTE}.buscar_por_codigo", return_value=None),
        patch(f"{LOTE}.guardar", side_effect=_asignar_id_lote(78)) as guardar_lote,
        patch(f"{MOV}.guardar"),
        patch(f"{BITACORA}.registrar"),
    ):
        origen, id_documento, movimientos = inventario_service.recibir(sesion, datos, ACTOR)

    assert (origen, id_documento) == ("COMPRA", 10)
    assert len(movimientos) == 1
    lote = guardar_lote.call_args.args[1]
    assert lote.codigo_lote == "C-10-1"
    assert lote.id_compra == 10
    assert lote.id_pedido is None
    assert compra.estado_recepcion == "RECIBIDA"
    assert pedido.estado == "RECIBIDO"
    assert pedido.estado_recepcion == "RECIBIDA"
    assert producto.stock_actual == Decimal(5)
    listar_compras.assert_any_call(sesion, 20, bloquear=True)
    listar_compras.assert_any_call(sesion, 20)
    buscar_pedido.assert_any_call(sesion, 20, bloquear=True)
    buscar_pedido.assert_any_call(sesion, 20)
    sesion.commit.assert_called_once_with()
    sesion.rollback.assert_not_called()


def test_recibir_pedido_sin_factura_ingresa_sus_detalles():
    sesion = MagicMock()
    p1 = _producto(id_producto=1, nombre="Leche", stock_actual=Decimal(0))
    p2 = _producto(
        id_producto=2, nombre="Pan", codigo_interno="P02", stock_actual=Decimal(3)
    )
    productos = {1: p1, 2: p2}
    pedido = _pedido(
        id_pedido=20, detalles=[_detalle(2, "2", "0.50"), _detalle(1, "3", "0.80")]
    )
    datos = RecepcionEntrada(id_pedido=20)
    with (
        patch("app.services.inventario_service._hoy_ecuador", return_value=HOY),
        patch(f"{PEDIDO}.buscar_por_id", return_value=pedido),
        patch(f"{COMPRA}.listar_por_pedido", return_value=[]) as listar_compras,
        patch(
            f"{PROD}.buscar_por_id_bloqueado",
            side_effect=lambda _sesion, id_producto: productos[id_producto],
        ),
        patch(f"{LOTE}.buscar_por_codigo", return_value=None),
        patch(f"{LOTE}.guardar", side_effect=_asignar_id_lote(101)),
        patch(f"{MOV}.guardar"),
        patch(f"{BITACORA}.registrar"),
    ):
        origen, id_documento, movimientos = inventario_service.recibir(sesion, datos, ACTOR)

    assert (origen, id_documento) == ("PEDIDO", 20)
    assert [m.id_producto for m in movimientos] == [1, 2]
    assert [m.cantidad for m in movimientos] == [Decimal(3), Decimal(2)]
    assert [m.saldo for m in movimientos] == [Decimal(3), Decimal(5)]
    assert [m.referencia for m in movimientos] == [
        "Recepción PEDIDO 20",
        "Recepción PEDIDO 20",
    ]
    assert [m.detalle_lotes for m in movimientos] == [None, None]
    assert p1.stock_actual == Decimal(3)
    assert p2.stock_actual == Decimal(5)
    assert pedido.estado == "RECIBIDO"
    assert pedido.estado_recepcion == "RECIBIDA"
    listar_compras.assert_any_call(sesion, 20, bloquear=True)
    assert sesion.refresh.call_count == 2
    sesion.commit.assert_called_once_with()


def test_recibir_pedido_con_factura_usa_lineas_de_factura_y_la_marca_recibida():
    sesion = MagicMock()
    producto = _producto(stock_actual=Decimal(1))
    pedido = _pedido(id_pedido=20, detalles=[_detalle(1, "4")])
    compra = _compra(id_compra=10, id_pedido=20, detalles=[_detalle(1, "4", "0.75")])
    datos = RecepcionEntrada(id_pedido=20)
    with (
        patch("app.services.inventario_service._hoy_ecuador", return_value=HOY),
        patch(f"{PEDIDO}.buscar_por_id", return_value=pedido),
        patch(f"{COMPRA}.listar_por_pedido", return_value=[compra]),
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto),
        patch(f"{LOTE}.buscar_por_codigo", return_value=None),
        patch(f"{LOTE}.guardar", side_effect=_asignar_id_lote(79)) as guardar_lote,
        patch(f"{MOV}.guardar"),
        patch(f"{BITACORA}.registrar"),
    ):
        origen, id_documento, movimientos = inventario_service.recibir(sesion, datos, ACTOR)

    assert (origen, id_documento) == ("PEDIDO", 20)
    assert len(movimientos) == 1
    lote = guardar_lote.call_args.args[1]
    assert lote.id_pedido == 20
    assert lote.id_compra is None
    assert lote.codigo_lote == "P-20-1"
    assert movimientos[0].cantidad == Decimal(4)
    assert compra.estado_recepcion == "RECIBIDA"
    assert pedido.estado == "RECIBIDO"
    assert pedido.estado_recepcion == "RECIBIDA"


def test_recibir_rechaza_caducidad_de_producto_ajeno_al_documento():
    sesion = MagicMock()
    compra = _compra(detalles=[_detalle(1, "5")])
    datos = RecepcionEntrada(
        id_compra=10, caducidades=[CaducidadEntrada(id_producto=2)]
    )
    with (
        patch("app.services.inventario_service._hoy_ecuador", return_value=HOY),
        patch(f"{COMPRA}.buscar_id_pedido", return_value=None),
        patch(f"{COMPRA}.buscar_por_id", return_value=compra),
        patch(f"{PROD}.buscar_por_id_bloqueado") as buscar_producto,
        patch(f"{LOTE}.guardar") as guardar_lote,
        patch(f"{MOV}.guardar") as guardar_movimiento,
        pytest.raises(ErrorNegocio, match="no pertenece al documento"),
    ):
        inventario_service.recibir(sesion, datos, ACTOR)

    buscar_producto.assert_not_called()
    guardar_lote.assert_not_called()
    guardar_movimiento.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.commit.assert_not_called()
    sesion.refresh.assert_not_called()


def test_recibir_convierte_integridad_en_conflicto_y_revierte():
    sesion = MagicMock()
    producto = _producto(stock_actual=Decimal(0))
    compra = _compra(detalles=[_detalle(1, "5")])
    datos = RecepcionEntrada(id_compra=10)
    with (
        patch("app.services.inventario_service._hoy_ecuador", return_value=HOY),
        patch(f"{COMPRA}.buscar_id_pedido", return_value=None),
        patch(f"{COMPRA}.buscar_por_id", return_value=compra),
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto),
        patch(f"{LOTE}.buscar_por_codigo", return_value=None),
        patch(f"{LOTE}.guardar", side_effect=_integrity("uq_lote_codigo")),
        patch(f"{MOV}.guardar") as guardar_movimiento,
        patch(f"{BITACORA}.registrar") as registrar,
        pytest.raises(Conflicto, match="repite un lote o un producto"),
    ):
        inventario_service.recibir(sesion, datos, ACTOR)

    guardar_movimiento.assert_not_called()
    registrar.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.commit.assert_not_called()
    sesion.refresh.assert_not_called()
    assert producto.stock_actual == Decimal(0)


def test_recepcion_de_compra_rechaza_pedido_o_factura_inexistente():
    sesion = MagicMock()
    with (
        patch(f"{COMPRA}.buscar_id_pedido", return_value=20),
        patch(f"{PEDIDO}.buscar_por_id", return_value=None),
        pytest.raises(NoEncontrado, match="pedido asociado a la factura no existe"),
    ):
        inventario_service._recepcion_de_compra(sesion, 10)

    with (
        patch(f"{COMPRA}.buscar_id_pedido", return_value=None),
        patch(f"{COMPRA}.buscar_por_id", return_value=None),
        pytest.raises(NoEncontrado, match="factura de compra no existe"),
    ):
        inventario_service._recepcion_de_compra(sesion, 10)

    with (
        patch(f"{COMPRA}.buscar_id_pedido", return_value=20),
        patch(f"{PEDIDO}.buscar_por_id", return_value=_pedido(id_pedido=20)),
        patch(f"{COMPRA}.listar_por_pedido", return_value=[]),
        pytest.raises(NoEncontrado, match="factura de compra no existe"),
    ):
        inventario_service._recepcion_de_compra(sesion, 10)


def test_recepcion_de_compra_valida_asociacion_y_estado_de_factura():
    sesion = MagicMock()
    compra_ajena = _compra(id_compra=10, id_pedido=20)
    with (
        patch(f"{COMPRA}.buscar_id_pedido", return_value=None),
        patch(f"{COMPRA}.buscar_por_id", return_value=compra_ajena),
        pytest.raises(Conflicto, match="asociación entre pedido y factura cambió"),
    ):
        inventario_service._recepcion_de_compra(sesion, 10)

    compra_recibida = _compra(id_compra=10, estado_recepcion="RECIBIDA")
    with (
        patch(f"{COMPRA}.buscar_id_pedido", return_value=None),
        patch(f"{COMPRA}.buscar_por_id", return_value=compra_recibida),
        pytest.raises(Conflicto, match="ya fue recibida"),
    ):
        inventario_service._recepcion_de_compra(sesion, 10)


def test_recepcion_de_compra_rechaza_pedido_cancelado_recibido_o_inconsistente():
    sesion = MagicMock()
    compra = _compra(id_compra=10, id_pedido=20)

    pedido_cancelado = _pedido(id_pedido=20, estado="CANCELADO")
    with (
        patch(f"{COMPRA}.buscar_id_pedido", return_value=20),
        patch(f"{PEDIDO}.buscar_por_id", return_value=pedido_cancelado),
        patch(f"{COMPRA}.listar_por_pedido", return_value=[compra]),
        pytest.raises(Conflicto, match="pedido de esta factura está cancelado"),
    ):
        inventario_service._recepcion_de_compra(sesion, 10)

    pedido_recibido = _pedido(id_pedido=20, estado="RECIBIDO", estado_recepcion="RECIBIDA")
    with (
        patch(f"{COMPRA}.buscar_id_pedido", return_value=20),
        patch(f"{PEDIDO}.buscar_por_id", return_value=pedido_recibido),
        patch(f"{COMPRA}.listar_por_pedido", return_value=[compra]),
        pytest.raises(Conflicto, match="ya fue recibido"),
    ):
        inventario_service._recepcion_de_compra(sesion, 10)

    otra = _compra(id_compra=11, id_pedido=20)
    with (
        patch(f"{COMPRA}.buscar_id_pedido", return_value=20),
        patch(f"{PEDIDO}.buscar_por_id", return_value=_pedido(id_pedido=20)),
        patch(f"{COMPRA}.listar_por_pedido", return_value=[compra, otra]),
        pytest.raises(Conflicto, match="facturas asociadas inconsistentes"),
    ):
        inventario_service._recepcion_de_compra(sesion, 10)


def test_recepcion_de_compra_valida_detalles_y_devuelve_lineas():
    sesion = MagicMock()
    pedido = _pedido(id_pedido=20, detalles=[_detalle(1, "5")])
    compra = _compra(id_compra=10, id_pedido=20, detalles=[_detalle(1, "5", "0.75")])
    with (
        patch(f"{COMPRA}.buscar_id_pedido", return_value=20),
        patch(f"{PEDIDO}.buscar_por_id", return_value=pedido),
        patch(f"{COMPRA}.listar_por_pedido", return_value=[compra]),
    ):
        resultado = inventario_service._recepcion_de_compra(sesion, 10)

    assert resultado == ("COMPRA", 10, [(1, Decimal(5), Decimal("0.75"))])

    compra_distinta = _compra(id_compra=10, id_pedido=20, detalles=[_detalle(1, "4")])
    with (
        patch(f"{COMPRA}.buscar_id_pedido", return_value=20),
        patch(f"{PEDIDO}.buscar_por_id", return_value=pedido),
        patch(f"{COMPRA}.listar_por_pedido", return_value=[compra_distinta]),
        pytest.raises(Conflicto, match="deben coincidir con el pedido"),
    ):
        inventario_service._recepcion_de_compra(sesion, 10)


def test_recepcion_de_pedido_rechaza_inexistente_cancelado_o_recibido():
    sesion = MagicMock()
    cancelado = _pedido(id_pedido=20, estado="CANCELADO")
    recibido = _pedido(id_pedido=20, estado="RECIBIDO", estado_recepcion="RECIBIDA")
    with (
        patch(f"{PEDIDO}.buscar_por_id", side_effect=[None, cancelado, recibido]),
        patch(f"{COMPRA}.listar_por_pedido") as listar_compras,
    ):
        with pytest.raises(NoEncontrado, match="pedido no existe"):
            inventario_service._recepcion_de_pedido(sesion, 20)
        with pytest.raises(Conflicto, match="pedido cancelado"):
            inventario_service._recepcion_de_pedido(sesion, 20)
        with pytest.raises(Conflicto, match="ya fue recibido"):
            inventario_service._recepcion_de_pedido(sesion, 20)
    listar_compras.assert_not_called()


def test_recepcion_de_pedido_rechaza_varias_facturas_o_detalles_distintos():
    sesion = MagicMock()
    pedido = _pedido(id_pedido=20, detalles=[_detalle(1, "5")])
    primera = _compra(id_compra=10, id_pedido=20)
    segunda = _compra(id_compra=11, id_pedido=20)
    distinta = _compra(id_compra=10, id_pedido=20, detalles=[_detalle(1, "4")])
    with (
        patch(f"{PEDIDO}.buscar_por_id", return_value=pedido),
        patch(f"{COMPRA}.listar_por_pedido", side_effect=[[primera, segunda], [distinta]]),
    ):
        with pytest.raises(Conflicto, match="más de una factura asociada"):
            inventario_service._recepcion_de_pedido(sesion, 20)
        with pytest.raises(Conflicto, match="deben coincidir con el pedido"):
            inventario_service._recepcion_de_pedido(sesion, 20)


# ------------------------------------------------------------ _marcar_recibido


def test_marcar_recibido_rechaza_documentos_inexistentes():
    sesion = MagicMock()
    with (
        patch(f"{COMPRA}.buscar_por_id", return_value=None),
        pytest.raises(Conflicto, match="factura de compra ya no existe"),
    ):
        inventario_service._marcar_recibido(sesion, "COMPRA", 10)

    compra = _compra(id_compra=10, id_pedido=20)
    with (
        patch(f"{COMPRA}.buscar_por_id", return_value=compra),
        patch(f"{PEDIDO}.buscar_por_id", return_value=None),
        pytest.raises(Conflicto, match="pedido ya no existe"),
    ):
        inventario_service._marcar_recibido(sesion, "COMPRA", 10)
    assert compra.estado_recepcion == "RECIBIDA"

    with (
        patch(f"{PEDIDO}.buscar_por_id", return_value=None),
        pytest.raises(Conflicto, match="pedido ya no existe"),
    ):
        inventario_service._marcar_recibido(sesion, "PEDIDO", 20)


def test_marcar_recibido_rechaza_pedido_cancelado():
    sesion = MagicMock()
    cancelado = _pedido(id_pedido=20, estado="CANCELADO")
    with (
        patch(f"{PEDIDO}.buscar_por_id", return_value=cancelado),
        pytest.raises(Conflicto, match="cancelado o inexistente"),
    ):
        inventario_service._marcar_recibido(sesion, "PEDIDO", 20)

    compra = _compra(id_compra=10, id_pedido=20)
    with (
        patch(f"{COMPRA}.buscar_por_id", return_value=compra),
        patch(f"{PEDIDO}.buscar_por_id", return_value=cancelado),
        pytest.raises(Conflicto, match="cancelado o inexistente"),
    ):
        inventario_service._marcar_recibido(sesion, "COMPRA", 10)


def test_marcar_recibido_confirma_pedido_y_todas_sus_facturas():
    sesion = MagicMock()
    sin_pedido = _compra(id_compra=10, id_pedido=None)
    with patch(f"{COMPRA}.buscar_por_id", return_value=sin_pedido):
        inventario_service._marcar_recibido(sesion, "COMPRA", 10)
    assert sin_pedido.estado_recepcion == "RECIBIDA"

    pedido = _pedido(id_pedido=20)
    facturas = [_compra(id_compra=10, id_pedido=20), _compra(id_compra=11, id_pedido=20)]
    with (
        patch(f"{PEDIDO}.buscar_por_id", return_value=pedido),
        patch(f"{COMPRA}.listar_por_pedido", return_value=facturas) as listar_compras,
    ):
        inventario_service._marcar_recibido(sesion, "PEDIDO", 20)

    listar_compras.assert_called_once_with(sesion, 20)
    assert pedido.estado == "RECIBIDO"
    assert pedido.estado_recepcion == "RECIBIDA"
    assert all(factura.estado_recepcion == "RECIBIDA" for factura in facturas)


# ------------------------------------------------------------- _ingresar_linea


def test_ingresar_linea_rechaza_producto_inactivo_stock_excedido_o_perecible_sin_fecha():
    sesion = MagicMock()
    with (
        patch("app.services.inventario_service._hoy_ecuador", return_value=HOY),
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=_producto(activo=False)),
        patch(f"{LOTE}.guardar") as guardar_lote,
        pytest.raises(Conflicto, match="producto está inactivo"),
    ):
        inventario_service._ingresar_linea(
            sesion, ACTOR, "COMPRA", 10, 1, Decimal(1), Decimal(1), None
        )
    guardar_lote.assert_not_called()

    with (
        patch("app.services.inventario_service._hoy_ecuador", return_value=HOY),
        patch(
            f"{PROD}.buscar_por_id_bloqueado",
            return_value=_producto(stock_actual=LIMITE),
        ),
        pytest.raises(ErrorNegocio, match="stock supera el máximo permitido"),
    ):
        inventario_service._ingresar_linea(
            sesion, ACTOR, "COMPRA", 10, 1, Decimal(1), Decimal(1), None
        )

    with (
        patch("app.services.inventario_service._hoy_ecuador", return_value=HOY),
        patch(
            f"{PROD}.buscar_por_id_bloqueado",
            return_value=_producto(es_perecible=True),
        ),
        patch(f"{LOTE}.buscar_por_codigo") as buscar_codigo,
        pytest.raises(ErrorNegocio, match="fecha de caducidad es obligatoria"),
    ):
        inventario_service._ingresar_linea(
            sesion, ACTOR, "COMPRA", 10, 1, Decimal(1), Decimal(1), None
        )
    buscar_codigo.assert_not_called()


def test_ingresar_linea_rechaza_codigo_de_lote_repetido():
    sesion = MagicMock()
    producto = _producto(stock_actual=Decimal(1), costo_unitario=Decimal("0.80"))
    with (
        patch("app.services.inventario_service._hoy_ecuador", return_value=HOY),
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto),
        patch(f"{LOTE}.buscar_por_codigo", return_value=_lote()) as buscar_codigo,
        patch(f"{LOTE}.guardar") as guardar_lote,
        patch(f"{MOV}.guardar") as guardar_movimiento,
        pytest.raises(Conflicto, match="código de lote ya existe"),
    ):
        inventario_service._ingresar_linea(
            sesion, ACTOR, "COMPRA", 10, 1, Decimal(2), Decimal(1), None
        )

    buscar_codigo.assert_called_once_with(sesion, 1, "C-10-1")
    guardar_lote.assert_not_called()
    guardar_movimiento.assert_not_called()
    assert producto.stock_actual == Decimal(1)


def test_ingresar_linea_con_costo_cero_conserva_costo_y_genera_codigo():
    sesion = MagicMock()
    producto = _producto(stock_actual=Decimal(2), costo_unitario=Decimal("0.80"))
    caducidad = CaducidadEntrada(
        id_producto=1, fecha_caducidad=HOY + timedelta(days=5)
    )
    with (
        patch("app.services.inventario_service._hoy_ecuador", return_value=HOY),
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto),
        patch(f"{LOTE}.buscar_por_codigo", return_value=None) as buscar_codigo,
        patch(f"{LOTE}.guardar", side_effect=_asignar_id_lote(55)) as guardar_lote,
        patch(f"{MOV}.guardar") as guardar_movimiento,
    ):
        movimiento = inventario_service._ingresar_linea(
            sesion,
            ACTOR,
            "COMPRA",
            10,
            1,
            Decimal(2),
            Decimal(0),
            caducidad,
        )

    assert producto.stock_actual == Decimal(4)
    assert producto.costo_unitario == Decimal("0.80")
    buscar_codigo.assert_called_once_with(sesion, 1, "C-10-1")
    lote = guardar_lote.call_args.args[1]
    assert lote.codigo_lote == "C-10-1"
    assert lote.fecha_caducidad == caducidad.fecha_caducidad
    assert lote.fecha_ingreso == HOY
    assert lote.cantidad_inicial == Decimal(2)
    assert lote.cantidad_disponible == Decimal(2)
    assert lote.costo_unitario == Decimal(0)
    assert lote.id_compra == 10
    assert lote.id_pedido is None
    assert movimiento.tipo == "ENTRADA"
    assert movimiento.cantidad == Decimal(2)
    assert movimiento.saldo == Decimal(4)
    assert movimiento.id_lote == 55
    assert movimiento.referencia == "Recepción COMPRA 10"
    assert movimiento.detalle_lotes is None
    guardar_movimiento.assert_called_once_with(sesion, movimiento)


# -------------------------------------------------------------------- consumir


def test_consumir_rechaza_cantidad_no_positiva():
    sesion = MagicMock()
    with pytest.raises(ErrorNegocio, match="mayor que cero"):
        inventario_service.consumir(sesion, 1, Decimal(0), ACTOR)
    with pytest.raises(ErrorNegocio, match="mayor que cero"):
        inventario_service.consumir(sesion, 1, Decimal(-1), ACTOR)
    sesion.commit.assert_not_called()


def test_consumir_valida_producto_inexistente_y_stock_insuficiente():
    sesion = MagicMock()
    with (
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=None),
        pytest.raises(NoEncontrado, match="producto no existe"),
    ):
        inventario_service.consumir(sesion, 99, Decimal(1), ACTOR)

    with (
        patch(
            f"{PROD}.buscar_por_id_bloqueado",
            return_value=_producto(stock_actual=Decimal(3)),
        ),
        patch(f"{LOTE}.disponibles_fefo") as disponibles,
        pytest.raises(Conflicto, match="stock insuficiente"),
    ):
        inventario_service.consumir(sesion, 1, Decimal(5), ACTOR)
    disponibles.assert_not_called()


def test_consumir_un_solo_lote_registra_salida_y_conserva_referencia():
    sesion = MagicMock()
    producto = _producto(stock_actual=Decimal(10))
    lote = _lote(1, disponible="10", inicial="10")
    with (
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto),
        patch(f"{LOTE}.disponibles_fefo", return_value=[lote]),
        patch(f"{MOV}.guardar") as guardar_movimiento,
    ):
        movimiento = inventario_service.consumir(
            sesion, 1, Decimal(4), ACTOR, referencia="VENTA-9"
        )

    assert producto.stock_actual == Decimal(6)
    assert lote.cantidad_disponible == Decimal(6)
    assert movimiento.tipo == "SALIDA"
    assert movimiento.cantidad == Decimal(-4)
    assert movimiento.saldo == Decimal(6)
    assert movimiento.id_lote == 1
    assert movimiento.referencia == "VENTA-9"
    assert movimiento.detalle_lotes == [{"id_lote": 1, "cantidad": "4"}]
    guardar_movimiento.assert_called_once_with(sesion, movimiento)
    sesion.commit.assert_not_called()


def test_consumir_varios_lotes_deja_id_lote_nulo_y_detalle_por_lote():
    sesion = MagicMock()
    producto = _producto(stock_actual=Decimal(12))
    lote1 = _lote(1, disponible="3", inicial="10")
    lote2 = _lote(2, disponible="9", inicial="10")
    with (
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto),
        patch(f"{LOTE}.disponibles_fefo", return_value=[lote1, lote2]),
        patch(f"{MOV}.guardar") as guardar_movimiento,
    ):
        movimiento = inventario_service.consumir(
            sesion, 1, Decimal(5), ACTOR, referencia="VENTA-10"
        )

    assert producto.stock_actual == Decimal(7)
    assert lote1.cantidad_disponible == Decimal(0)
    assert lote2.cantidad_disponible == Decimal(7)
    assert movimiento.id_lote is None
    assert movimiento.cantidad == Decimal(-5)
    assert movimiento.saldo == Decimal(7)
    assert movimiento.detalle_lotes == [
        {"id_lote": 1, "cantidad": "3"},
        {"id_lote": 2, "cantidad": "2"},
    ]
    guardar_movimiento.assert_called_once_with(sesion, movimiento)


def test_consumir_sin_lotes_registra_salida_sin_detalle():
    sesion = MagicMock()
    producto = _producto(stock_actual=Decimal(4))
    with (
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto),
        patch(f"{LOTE}.disponibles_fefo", return_value=[]),
        patch(f"{MOV}.guardar"),
    ):
        movimiento = inventario_service.consumir(sesion, 1, Decimal(2), ACTOR)

    assert producto.stock_actual == Decimal(2)
    assert movimiento.id_lote is None
    assert movimiento.detalle_lotes is None
    assert movimiento.referencia is None


# ------------------------------------------------------------------ reintegrar


def test_reintegrar_rechaza_cantidad_invalida_producto_inexistente_y_stock_excedido():
    sesion = MagicMock()
    with pytest.raises(ErrorNegocio, match="mayor que cero"):
        inventario_service.reintegrar(sesion, 1, Decimal(0), ACTOR)
    with pytest.raises(ErrorNegocio, match="mayor que cero"):
        inventario_service.reintegrar(sesion, 1, Decimal(-1), ACTOR)

    with (
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=None),
        pytest.raises(NoEncontrado, match="producto no existe"),
    ):
        inventario_service.reintegrar(sesion, 99, Decimal(1), ACTOR)

    producto = _producto(stock_actual=LIMITE)
    with (
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto),
        pytest.raises(ErrorNegocio, match="stock supera el máximo permitido"),
    ):
        inventario_service.reintegrar(sesion, 1, Decimal(1), ACTOR)
    sesion.commit.assert_not_called()


def test_reintegrar_a_lote_especifico_devuelve_cantidad_y_registra_movimiento():
    sesion = MagicMock()
    producto = _producto(stock_actual=Decimal(2))
    lote = _lote(7, 1, disponible="3", inicial="10")
    with (
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto),
        patch(f"{LOTE}.buscar_por_id", return_value=lote) as buscar_lote,
        patch(f"{MOV}.guardar") as guardar_movimiento,
    ):
        movimiento = inventario_service.reintegrar(
            sesion, 1, Decimal(2), ACTOR, id_lote=7
        )

    buscar_lote.assert_called_once_with(sesion, 7, bloquear=True)
    assert lote.cantidad_disponible == Decimal(5)
    assert producto.stock_actual == Decimal(4)
    assert movimiento.tipo == "REINTEGRO"
    assert movimiento.cantidad == Decimal(2)
    assert movimiento.saldo == Decimal(4)
    assert movimiento.id_lote == 7
    assert movimiento.referencia is None
    assert movimiento.detalle_lotes == [{"id_lote": 7, "cantidad": "2"}]
    guardar_movimiento.assert_called_once_with(sesion, movimiento)
    sesion.commit.assert_not_called()


def test_reintegrar_a_lote_especifico_valida_existencia_producto_y_cupo():
    sesion = MagicMock()
    producto = _producto(stock_actual=Decimal(2))
    lote_ajeno = _lote(2, 2, disponible="8", inicial="10")
    lote_lleno = _lote(3, 1, disponible="9", inicial="10")
    with (
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto),
        patch(f"{LOTE}.buscar_por_id", side_effect=[None, lote_ajeno, lote_lleno]) as buscar,
        patch(f"{MOV}.guardar") as guardar_movimiento,
    ):
        with pytest.raises(NoEncontrado, match="lote no existe para ese producto"):
            inventario_service.reintegrar(sesion, 1, Decimal(2), ACTOR, id_lote=1)
        with pytest.raises(NoEncontrado, match="lote no existe para ese producto"):
            inventario_service.reintegrar(sesion, 1, Decimal(2), ACTOR, id_lote=2)
        with pytest.raises(ErrorNegocio, match="supera la cantidad consumida del lote"):
            inventario_service.reintegrar(sesion, 1, Decimal(2), ACTOR, id_lote=3)

    assert buscar.call_args_list == [
        call(sesion, 1, bloquear=True),
        call(sesion, 2, bloquear=True),
        call(sesion, 3, bloquear=True),
    ]
    guardar_movimiento.assert_not_called()
    assert producto.stock_actual == Decimal(2)
    assert lote_lleno.cantidad_disponible == Decimal(9)


def test_reintegrar_por_movimiento_devuelve_a_los_lotes_originales():
    sesion = MagicMock()
    producto = _producto(stock_actual=Decimal(10))
    salida = SimpleNamespace(
        id=50,
        id_producto=1,
        tipo="SALIDA",
        cantidad=Decimal(-5),
        referencia="VENTA-50",
        detalle_lotes=[
            {"id_lote": 1, "cantidad": "3"},
            {"id_lote": 2, "cantidad": "2"},
            {"id_lote": 3, "cantidad": "1"},
        ],
    )
    lote1 = _lote(1, 1, disponible="7", inicial="10")
    lote2 = _lote(2, 1, disponible="8", inicial="10")
    lotes = {1: lote1, 2: lote2}
    with (
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto),
        patch(f"{MOV}.buscar_por_id", return_value=salida) as buscar_movimiento,
        patch(f"{MOV}.total_reintegrado", return_value=Decimal(0)) as total,
        patch(
            f"{LOTE}.buscar_por_id",
            side_effect=lambda _sesion, id_lote, bloquear=False: lotes[id_lote],
        ) as buscar_lote,
        patch(f"{MOV}.guardar") as guardar_movimiento,
    ):
        movimiento = inventario_service.reintegrar(
            sesion, 1, Decimal(4), ACTOR, id_movimiento=50
        )

    buscar_movimiento.assert_called_once_with(sesion, 50)
    total.assert_called_once_with(sesion, 1, "VENTA-50")
    assert buscar_lote.call_args_list == [
        call(sesion, 1, bloquear=True),
        call(sesion, 2, bloquear=True),
    ]
    assert lote1.cantidad_disponible == Decimal(10)
    assert lote2.cantidad_disponible == Decimal(9)
    assert producto.stock_actual == Decimal(14)
    assert movimiento.tipo == "REINTEGRO"
    assert movimiento.cantidad == Decimal(4)
    assert movimiento.saldo == Decimal(14)
    assert movimiento.id_lote is None
    assert movimiento.referencia == "VENTA-50"
    assert movimiento.detalle_lotes == [
        {"id_lote": 1, "cantidad": "3"},
        {"id_lote": 2, "cantidad": "1"},
    ]
    guardar_movimiento.assert_called_once_with(sesion, movimiento)
    sesion.commit.assert_not_called()


def test_reintegrar_por_referencia_controla_cantidad_ya_devuelta():
    sesion = MagicMock()
    producto = _producto(stock_actual=Decimal(5))
    salida = SimpleNamespace(
        id=60,
        id_producto=1,
        tipo="SALIDA",
        cantidad=Decimal(-3),
        referencia="VENTA-60",
        detalle_lotes=[{"id_lote": 1, "cantidad": "3"}],
    )
    lote = _lote(1, 1, disponible="8", inicial="10")
    with (
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto),
        patch(f"{MOV}.salida_por_referencia", return_value=salida) as buscar_salida,
        patch(
            f"{MOV}.total_reintegrado", side_effect=[Decimal(2), Decimal(1)]
        ) as total,
        patch(f"{LOTE}.buscar_por_id", return_value=lote) as buscar_lote,
        patch(f"{MOV}.guardar") as guardar_movimiento,
    ):
        with pytest.raises(ErrorNegocio, match="supera lo que queda de la salida original"):
            inventario_service.reintegrar(
                sesion, 1, Decimal(2), ACTOR, referencia="VENTA-60"
            )
        assert producto.stock_actual == Decimal(5)
        buscar_lote.assert_not_called()
        movimiento = inventario_service.reintegrar(
            sesion, 1, Decimal(1), ACTOR, referencia="VENTA-60"
        )

    assert buscar_salida.call_count == 2
    buscar_salida.assert_called_with(sesion, 1, "VENTA-60")
    assert total.call_count == 2
    total.assert_any_call(sesion, 1, "VENTA-60")
    buscar_lote.assert_called_once_with(sesion, 1, bloquear=True)
    assert lote.cantidad_disponible == Decimal(9)
    assert producto.stock_actual == Decimal(6)
    assert movimiento.tipo == "REINTEGRO"
    assert movimiento.cantidad == Decimal(1)
    assert movimiento.saldo == Decimal(6)
    assert movimiento.id_lote == 1
    assert movimiento.referencia == "VENTA-60"
    assert movimiento.detalle_lotes == [{"id_lote": 1, "cantidad": "1"}]
    guardar_movimiento.assert_called_once_with(sesion, movimiento)


def test_reintegrar_por_movimiento_sin_referencia_no_consulta_reintegros():
    sesion = MagicMock()
    producto = _producto(stock_actual=Decimal(2))
    salida = SimpleNamespace(
        id=70,
        id_producto=1,
        tipo="SALIDA",
        cantidad=Decimal(-2),
        referencia=None,
        detalle_lotes=[{"id_lote": 1, "cantidad": "2"}],
    )
    lote = _lote(1, 1, disponible="8", inicial="10")
    with (
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto),
        patch(f"{MOV}.buscar_por_id", return_value=salida),
        patch(f"{MOV}.total_reintegrado") as total,
        patch(f"{LOTE}.buscar_por_id", return_value=lote),
        patch(f"{MOV}.guardar"),
    ):
        movimiento = inventario_service.reintegrar(
            sesion, 1, Decimal(2), ACTOR, id_movimiento=70
        )

    total.assert_not_called()
    assert lote.cantidad_disponible == Decimal(10)
    assert producto.stock_actual == Decimal(4)
    assert movimiento.referencia is None
    assert movimiento.id_lote == 1
    assert movimiento.detalle_lotes == [{"id_lote": 1, "cantidad": "2"}]


def test_reintegrar_rechaza_movimiento_inexistente_o_de_otro_producto_o_tipo():
    sesion = MagicMock()
    producto = _producto(stock_actual=Decimal(5))
    salida_otro = SimpleNamespace(
        id=51,
        id_producto=2,
        tipo="SALIDA",
        cantidad=Decimal(-2),
        referencia="X",
        detalle_lotes=None,
    )
    entrada = SimpleNamespace(
        id=52,
        id_producto=1,
        tipo="ENTRADA",
        cantidad=Decimal(2),
        referencia="Y",
        detalle_lotes=None,
    )
    with (
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto),
        patch(f"{MOV}.buscar_por_id", side_effect=[None, salida_otro, entrada]) as buscar,
        patch(f"{MOV}.total_reintegrado") as total,
        patch(f"{MOV}.guardar") as guardar_movimiento,
        patch(f"{LOTE}.buscar_por_id") as buscar_lote,
    ):
        with pytest.raises(NoEncontrado, match="movimiento de salida no existe"):
            inventario_service.reintegrar(
                sesion, 1, Decimal(1), ACTOR, id_movimiento=50
            )
        with pytest.raises(NoEncontrado, match="no corresponde al producto"):
            inventario_service.reintegrar(
                sesion, 1, Decimal(1), ACTOR, id_movimiento=51
            )
        with pytest.raises(NoEncontrado, match="no corresponde al producto"):
            inventario_service.reintegrar(
                sesion, 1, Decimal(1), ACTOR, id_movimiento=52
            )

    assert buscar.call_args_list == [
        call(sesion, 50),
        call(sesion, 51),
        call(sesion, 52),
    ]
    total.assert_not_called()
    guardar_movimiento.assert_not_called()
    buscar_lote.assert_not_called()
    assert producto.stock_actual == Decimal(5)


def test_reintegrar_sin_movimiento_crea_lote_generico_nuevo():
    sesion = MagicMock()
    producto = _producto(stock_actual=Decimal(2))
    with (
        patch("app.services.inventario_service._hoy_ecuador", return_value=HOY),
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto),
        patch(f"{MOV}.salida_por_referencia") as buscar_salida,
        patch(f"{LOTE}.buscar_por_codigo", return_value=None) as buscar_lote,
        patch(f"{LOTE}.guardar", side_effect=_asignar_id_lote(99)) as guardar_lote,
        patch(f"{MOV}.guardar") as guardar_movimiento,
    ):
        movimiento = inventario_service.reintegrar(sesion, 1, Decimal(2), ACTOR)

    buscar_salida.assert_not_called()
    buscar_lote.assert_called_once_with(sesion, 1, "REINTEGRO-1")
    lote = guardar_lote.call_args.args[1]
    assert lote.codigo_lote == "REINTEGRO-1"
    assert lote.cantidad_inicial == Decimal(2)
    assert lote.cantidad_disponible == Decimal(2)
    assert lote.costo_unitario == Decimal("0.80")
    assert lote.fecha_ingreso == HOY
    assert lote.fecha_caducidad is None
    assert lote.id == 99
    assert producto.stock_actual == Decimal(4)
    assert movimiento.tipo == "REINTEGRO"
    assert movimiento.id_lote == 99
    assert movimiento.detalle_lotes == [{"id_lote": 99, "cantidad": "2"}]
    guardar_movimiento.assert_called_once_with(sesion, movimiento)


def test_reintegrar_por_referencia_sin_salida_acumula_en_lote_generico():
    sesion = MagicMock()
    producto = _producto(stock_actual=Decimal(2))
    generico = _lote(
        5, 1, disponible="1", inicial="1", codigo="REINTEGRO-1", producto=producto
    )
    with (
        patch("app.services.inventario_service._hoy_ecuador", return_value=HOY),
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto),
        patch(f"{MOV}.salida_por_referencia", return_value=None) as buscar_salida,
        patch(f"{MOV}.total_reintegrado") as total,
        patch(f"{LOTE}.buscar_por_codigo", return_value=generico) as buscar_lote,
        patch(f"{LOTE}.guardar") as guardar_lote,
        patch(f"{MOV}.guardar") as guardar_movimiento,
    ):
        movimiento = inventario_service.reintegrar(
            sesion, 1, Decimal(2), ACTOR, referencia="REF-GEN"
        )

    buscar_salida.assert_called_once_with(sesion, 1, "REF-GEN")
    total.assert_not_called()
    buscar_lote.assert_called_once_with(sesion, 1, "REINTEGRO-1")
    guardar_lote.assert_not_called()
    assert generico.cantidad_inicial == Decimal(3)
    assert generico.cantidad_disponible == Decimal(3)
    assert producto.stock_actual == Decimal(4)
    assert movimiento.tipo == "REINTEGRO"
    assert movimiento.cantidad == Decimal(2)
    assert movimiento.saldo == Decimal(4)
    assert movimiento.id_lote == 5
    assert movimiento.referencia == "REF-GEN"
    assert movimiento.detalle_lotes == [{"id_lote": 5, "cantidad": "2"}]
    guardar_movimiento.assert_called_once_with(sesion, movimiento)


# ------------------------------------------------------------ _devolver_a_lotes


def test_devolver_a_lotes_ignora_detalle_invalido_y_usa_lote_generico_para_el_resto():
    sesion = MagicMock()
    producto = _producto()
    lote_ok = _lote(5, 1, disponible="5", inicial="10")
    lote_ajeno = _lote(6, 2, disponible="5", inicial="10")
    lote_lleno = _lote(7, 1, disponible="10", inicial="10")
    lotes = {5: lote_ok, 6: lote_ajeno, 7: lote_lleno}
    salida = SimpleNamespace(
        detalle_lotes=[
            "no-es-dict",
            {"id_lote": 1},
            {"id_lote": 2, "cantidad": "abc"},
            {"id_lote": True, "cantidad": "1"},
            {"id_lote": "abc", "cantidad": "1"},
            {"id_lote": None, "cantidad": "1"},
            {"id_lote": "01", "cantidad": "1"},
            {"id_lote": 0, "cantidad": "1"},
            {"id_lote": 3, "cantidad": "NaN"},
            {"id_lote": 3, "cantidad": "0"},
            {"id_lote": 4, "cantidad": "1"},
            {"id_lote": 6, "cantidad": "1"},
            {"id_lote": 7, "cantidad": "1"},
            {"id_lote": 5, "cantidad": "2"},
        ]
    )
    with (
        patch("app.services.inventario_service._hoy_ecuador", return_value=HOY),
        patch(
            f"{LOTE}.buscar_por_id",
            side_effect=lambda _sesion, id_lote, bloquear=False: lotes.get(id_lote),
        ) as buscar_lote,
        patch(f"{LOTE}.buscar_por_codigo", return_value=None),
        patch(f"{LOTE}.guardar", side_effect=_asignar_id_lote(99)) as guardar_lote,
    ):
        devueltos = inventario_service._devolver_a_lotes(
            sesion, producto, Decimal(5), salida
        )

    assert [llamada.args[1] for llamada in buscar_lote.call_args_list] == [4, 6, 7, 5]
    assert all(llamada.kwargs["bloquear"] is True for llamada in buscar_lote.call_args_list)
    assert lote_ok.cantidad_disponible == Decimal(7)
    assert len(devueltos) == 2
    assert devueltos[0] == (lote_ok, Decimal(2))
    generico, cantidad_generica = devueltos[1]
    assert cantidad_generica == Decimal(3)
    assert generico.id == 99
    assert generico.codigo_lote == "REINTEGRO-1"
    assert generico.cantidad_disponible == Decimal(3)
    guardar_lote.assert_called_once()


def test_devolver_a_lotes_ignora_detalle_que_no_es_lista():
    sesion = MagicMock()
    producto = _producto()
    salida = SimpleNamespace(detalle_lotes=None)
    with (
        patch("app.services.inventario_service._hoy_ecuador", return_value=HOY),
        patch(f"{LOTE}.buscar_por_codigo", return_value=None),
        patch(f"{LOTE}.guardar", side_effect=_asignar_id_lote(99)),
    ):
        devueltos = inventario_service._devolver_a_lotes(
            sesion, producto, Decimal(1), salida
        )

    assert len(devueltos) == 1
    lote, cantidad = devueltos[0]
    assert lote.id == 99
    assert lote.codigo_lote == "REINTEGRO-1"
    assert cantidad == Decimal(1)


def test_lote_generico_valida_maximo_acumulacion_y_colision():
    sesion = MagicMock()
    producto = _producto(costo_unitario=Decimal("0.80"))
    with pytest.raises(ErrorNegocio, match="cantidad supera el máximo permitido"):
        inventario_service._lote_generico(sesion, producto, LIMITE + Decimal("0.001"))

    lleno = _lote(
        5, 1, disponible=LIMITE, inicial=LIMITE, producto=producto
    )
    with (
        patch(f"{LOTE}.buscar_por_codigo", return_value=lleno) as buscar_codigo,
        pytest.raises(ErrorNegocio, match="lote genérico supera el máximo permitido"),
    ):
        inventario_service._lote_generico(sesion, producto, Decimal(1))
    buscar_codigo.assert_called_once_with(sesion, 1, "REINTEGRO-1")

    with (
        patch("app.services.inventario_service._hoy_ecuador", return_value=HOY),
        patch(f"{LOTE}.buscar_por_codigo", return_value=None),
        patch(f"{LOTE}.guardar", side_effect=_integrity("uq_lote_codigo")),
        pytest.raises(Conflicto, match="colisión"),
    ):
        inventario_service._lote_generico(sesion, producto, Decimal(2))


# --------------------------------------------------------------------- ajustar


def test_ajustar_rechaza_cantidad_no_positiva_antes_de_leer_el_producto():
    sesion = MagicMock()
    datos = AjusteEntrada.model_construct(
        id_producto=1,
        tipo="ENTRADA",
        cantidad=Decimal(0),
        motivo="Conteo físico",
        fecha_caducidad=None,
        codigo_lote=None,
    )
    with (
        patch(f"{PROD}.buscar_por_id_bloqueado") as buscar_producto,
        pytest.raises(ErrorNegocio, match="mayor que cero"),
    ):
        inventario_service.ajustar(sesion, datos, ACTOR)
    buscar_producto.assert_not_called()
    sesion.commit.assert_not_called()


def test_ajustar_rechaza_producto_inexistente_o_inactivo():
    datos = AjusteEntrada(
        id_producto=1, tipo="ENTRADA", cantidad=Decimal(2), motivo="Conteo físico"
    )
    sesion = MagicMock()
    with (
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=None),
        pytest.raises(NoEncontrado, match="producto no existe"),
    ):
        inventario_service.ajustar(sesion, datos, ACTOR)
    sesion.rollback.assert_called_once_with()
    sesion.commit.assert_not_called()
    sesion.refresh.assert_not_called()

    sesion_inactivo = MagicMock()
    with (
        patch(
            f"{PROD}.buscar_por_id_bloqueado",
            return_value=_producto(activo=False),
        ),
        pytest.raises(Conflicto, match="producto inactivo"),
    ):
        inventario_service.ajustar(sesion_inactivo, datos, ACTOR)
    sesion_inactivo.rollback.assert_called_once_with()
    sesion_inactivo.commit.assert_not_called()


def test_ajustar_entrada_crea_lote_movimiento_y_auditoria():
    sesion = MagicMock()
    producto = _producto(
        es_perecible=True, stock_actual=Decimal(5), costo_unitario=Decimal("0.80")
    )
    vencimiento = HOY + timedelta(days=10)
    datos = AjusteEntrada(
        id_producto=1,
        tipo="ENTRADA",
        cantidad=Decimal(2),
        motivo="Conteo físico",
        fecha_caducidad=vencimiento,
        codigo_lote="AJ-1",
    )
    with (
        patch("app.services.inventario_service._hoy_ecuador", return_value=HOY),
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto),
        patch(f"{LOTE}.buscar_por_codigo", return_value=None) as buscar_codigo,
        patch(f"{LOTE}.guardar", side_effect=_asignar_id_lote(33)) as guardar_lote,
        patch(f"{MOV}.guardar") as guardar_movimiento,
        patch(f"{BITACORA}.registrar") as registrar,
    ):
        movimiento, stock = inventario_service.ajustar(sesion, datos, ACTOR)

    buscar_codigo.assert_called_once_with(sesion, 1, "AJ-1")
    lote = guardar_lote.call_args.args[1]
    assert lote.id_producto == 1
    assert lote.codigo_lote == "AJ-1"
    assert lote.cantidad_inicial == Decimal(2)
    assert lote.cantidad_disponible == Decimal(2)
    assert lote.costo_unitario == Decimal("0.80")
    assert lote.fecha_ingreso == HOY
    assert lote.fecha_caducidad == vencimiento
    assert lote.id == 33
    assert producto.stock_actual == Decimal(7)
    assert stock == Decimal(7)
    assert movimiento.tipo == "AJUSTE"
    assert movimiento.cantidad == Decimal(2)
    assert movimiento.saldo == Decimal(7)
    assert movimiento.motivo == "Conteo físico"
    assert movimiento.referencia == "AJUSTE"
    assert movimiento.id_lote == 33
    assert movimiento.detalle_lotes is None
    guardar_movimiento.assert_called_once_with(sesion, movimiento)
    registrar.assert_called_once_with(
        sesion,
        5,
        "inventario",
        "AJUSTE",
        None,
        {
            "id_producto": 1,
            "tipo": "ENTRADA",
            "cantidad": "2",
            "motivo": "Conteo físico",
        },
    )
    sesion.commit.assert_called_once_with()
    sesion.rollback.assert_not_called()
    sesion.refresh.assert_called_once_with(movimiento)


def test_ajustar_entrada_valida_caducidad_y_stock_maximo():
    datos_sin_fecha = AjusteEntrada(
        id_producto=1, tipo="ENTRADA", cantidad=Decimal(2), motivo="Conteo físico"
    )
    sesion = MagicMock()
    with (
        patch("app.services.inventario_service._hoy_ecuador", return_value=HOY),
        patch(
            f"{PROD}.buscar_por_id_bloqueado",
            return_value=_producto(es_perecible=True),
        ),
        patch(f"{LOTE}.guardar") as guardar_lote,
        pytest.raises(ErrorNegocio, match="fecha de caducidad es obligatoria"),
    ):
        inventario_service.ajustar(sesion, datos_sin_fecha, ACTOR)
    guardar_lote.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.commit.assert_not_called()

    datos_uno = AjusteEntrada(
        id_producto=1, tipo="ENTRADA", cantidad=Decimal(1), motivo="Conteo físico"
    )
    sesion_max = MagicMock()
    with (
        patch("app.services.inventario_service._hoy_ecuador", return_value=HOY),
        patch(
            f"{PROD}.buscar_por_id_bloqueado",
            return_value=_producto(stock_actual=LIMITE),
        ),
        patch(f"{LOTE}.guardar") as guardar_lote,
        pytest.raises(ErrorNegocio, match="stock supera el máximo permitido"),
    ):
        inventario_service.ajustar(sesion_max, datos_uno, ACTOR)
    guardar_lote.assert_not_called()
    sesion_max.rollback.assert_called_once_with()
    sesion_max.commit.assert_not_called()


def test_ajustar_entrada_rechaza_codigo_repetido_e_integridad():
    datos = AjusteEntrada(
        id_producto=1,
        tipo="ENTRADA",
        cantidad=Decimal(2),
        motivo="Conteo físico",
        codigo_lote="DUP",
    )
    sesion = MagicMock()
    producto = _producto(stock_actual=Decimal(1))
    with (
        patch("app.services.inventario_service._hoy_ecuador", return_value=HOY),
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto),
        patch(f"{LOTE}.buscar_por_codigo", return_value=_lote(codigo="DUP")),
        patch(f"{LOTE}.guardar") as guardar_lote,
        pytest.raises(Conflicto, match="Ya existe un lote con ese código"),
    ):
        inventario_service.ajustar(sesion, datos, ACTOR)
    guardar_lote.assert_not_called()
    assert producto.stock_actual == Decimal(1)
    sesion.rollback.assert_called_once_with()
    sesion.commit.assert_not_called()

    datos_sin_codigo = AjusteEntrada(
        id_producto=1, tipo="ENTRADA", cantidad=Decimal(2), motivo="Conteo físico"
    )
    sesion_error = MagicMock()
    producto_error = _producto(stock_actual=Decimal(1))
    with (
        patch("app.services.inventario_service._hoy_ecuador", return_value=HOY),
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto_error),
        patch(f"{LOTE}.buscar_por_codigo", return_value=None),
        patch(f"{LOTE}.guardar", side_effect=_integrity("uq_lote_codigo")),
        patch(f"{MOV}.guardar") as guardar_movimiento,
        patch(f"{BITACORA}.registrar") as registrar,
        pytest.raises(Conflicto, match="Ya existe un lote con ese código"),
    ):
        inventario_service.ajustar(sesion_error, datos_sin_codigo, ACTOR)
    guardar_movimiento.assert_not_called()
    registrar.assert_not_called()
    assert producto_error.stock_actual == Decimal(1)
    sesion_error.rollback.assert_called_once_with()
    sesion_error.commit.assert_not_called()
    sesion_error.refresh.assert_not_called()


def test_ajustar_salida_rechaza_stock_insuficiente_y_descuenta_lotes():
    datos_exceso = AjusteEntrada(
        id_producto=1, tipo="SALIDA", cantidad=Decimal(3), motivo="Merma por daño"
    )
    sesion = MagicMock()
    producto = _producto(stock_actual=Decimal(2))
    with (
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto),
        patch(f"{LOTE}.disponibles_fefo") as disponibles,
        pytest.raises(Conflicto, match="stock insuficiente"),
    ):
        inventario_service.ajustar(sesion, datos_exceso, ACTOR)
    disponibles.assert_not_called()
    assert producto.stock_actual == Decimal(2)
    sesion.rollback.assert_called_once_with()
    sesion.commit.assert_not_called()

    datos = AjusteEntrada(
        id_producto=1, tipo="SALIDA", cantidad=Decimal(5), motivo="Merma por daño"
    )
    sesion_ok = MagicMock()
    producto_ok = _producto(stock_actual=Decimal(10))
    lote1 = _lote(1, 1, disponible="3", inicial="10")
    lote2 = _lote(2, 1, disponible="7", inicial="10")
    with (
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto_ok),
        patch(f"{LOTE}.disponibles_fefo", return_value=[lote1, lote2]) as disponibles,
        patch(f"{MOV}.guardar") as guardar_movimiento,
        patch(f"{BITACORA}.registrar") as registrar,
    ):
        movimiento, stock = inventario_service.ajustar(sesion_ok, datos, ACTOR)

    disponibles.assert_called_once_with(sesion_ok, 1)
    assert stock == Decimal(5)
    assert producto_ok.stock_actual == Decimal(5)
    assert lote1.cantidad_disponible == Decimal(0)
    assert lote2.cantidad_disponible == Decimal(5)
    assert movimiento.tipo == "AJUSTE"
    assert movimiento.cantidad == Decimal(-5)
    assert movimiento.saldo == Decimal(5)
    assert movimiento.motivo == "Merma por daño"
    assert movimiento.referencia == "AJUSTE"
    assert movimiento.id_lote is None
    assert movimiento.detalle_lotes == [
        {"id_lote": 1, "cantidad": "3"},
        {"id_lote": 2, "cantidad": "2"},
    ]
    guardar_movimiento.assert_called_once_with(sesion_ok, movimiento)
    registrar.assert_called_once_with(
        sesion_ok,
        5,
        "inventario",
        "AJUSTE",
        None,
        {
            "id_producto": 1,
            "tipo": "SALIDA",
            "cantidad": "5",
            "motivo": "Merma por daño",
        },
    )
    sesion_ok.commit.assert_called_once_with()
    sesion_ok.rollback.assert_not_called()
    sesion_ok.refresh.assert_called_once_with(movimiento)


# ---------------------------------------------------------- alertas y consultas


def test_alertas_combina_stock_minimo_y_caducidad():
    sesion = MagicMock()
    producto_bajo = _producto(
        id_producto=1, nombre="Leche", stock_actual=Decimal(2), stock_minimo=Decimal(5)
    )
    producto_ok = _producto(
        id_producto=2, nombre="Pan", stock_actual=Decimal(7), stock_minimo=Decimal(5)
    )
    lote_hoy = _lote(
        9,
        1,
        disponible="4",
        codigo="L-9",
        fecha_caducidad=HOY + timedelta(days=3),
        producto=producto_bajo,
    )
    lote_vencido = _lote(
        10,
        1,
        disponible="1",
        codigo=None,
        fecha_caducidad=HOY - timedelta(days=2),
        producto=producto_bajo,
    )
    with (
        patch("app.services.inventario_service._hoy_ecuador", return_value=HOY),
        patch(f"{PARAM}.valor", return_value="7") as valor_parametro,
        patch(f"{PROD}.bajo_minimo", return_value=[producto_bajo, producto_ok]) as bajo_minimo,
        patch(f"{LOTE}.por_vencer", return_value=[lote_hoy, lote_vencido]) as por_vencer,
    ):
        resultado = inventario_service.alertas(sesion)

    valor_parametro.assert_called_once_with(sesion, "dias_aviso_caducidad", "7")
    bajo_minimo.assert_called_once_with(sesion)
    por_vencer.assert_called_once_with(sesion, HOY + timedelta(days=7))
    assert resultado.dias_aviso == 7
    assert len(resultado.stock_minimo) == 2
    assert resultado.stock_minimo[0].producto.id == 1
    assert resultado.stock_minimo[0].stock_actual == Decimal(2)
    assert resultado.stock_minimo[0].stock_minimo == Decimal(5)
    assert resultado.stock_minimo[0].faltante == Decimal(3)
    assert resultado.stock_minimo[1].faltante == Decimal(0)
    assert len(resultado.por_caducar) == 2
    primera = resultado.por_caducar[0]
    assert primera.id_lote == 9
    assert primera.codigo_lote == "L-9"
    assert primera.fecha_caducidad == HOY + timedelta(days=3)
    assert primera.dias_restantes == 3
    assert primera.cantidad_disponible == Decimal(4)
    segunda = resultado.por_caducar[1]
    assert segunda.id_lote == 10
    assert segunda.codigo_lote is None
    assert segunda.dias_restantes == -2


def test_listar_lotes_y_kardex_delegan_y_validan_el_rango_de_fechas():
    sesion = MagicMock()
    with patch(f"{LOTE}.listar", return_value=["lote"]) as listar:
        resultado = inventario_service.listar_lotes(sesion, 1, True, HOY)
    assert resultado == ["lote"]
    listar.assert_called_once_with(sesion, 1, True, HOY)

    with (
        patch(f"{MOV}.listar") as listar_movimientos,
        pytest.raises(ErrorNegocio, match="fecha inicial debe ser anterior o igual"),
    ):
        inventario_service.kardex(
            sesion, 1, HOY, HOY - timedelta(days=1), "ENTRADA", 50
        )
    listar_movimientos.assert_not_called()

    with patch(f"{MOV}.listar", return_value=["movimiento"]) as listar_movimientos:
        resultado = inventario_service.kardex(
            sesion, 1, HOY, HOY, "ENTRADA", 50
        )
    assert resultado == ["movimiento"]
    listar_movimientos.assert_called_once_with(sesion, 1, HOY, HOY, "ENTRADA", 50)


# ----------------------------------------------------- códigos de barras y etiquetas


def test_generar_ean13_produce_codigos_de_trece_digitos_con_verificador():
    assert inventario_service._generar_ean13(1) == "2000000000015"
    assert inventario_service._generar_ean13(7) == "2000000000077"
    codigos = [inventario_service._generar_ean13(id_producto) for id_producto in range(1, 6)]
    assert len(set(codigos)) == 5
    assert all(len(codigo) == 13 and codigo.isdigit() for codigo in codigos)


def test_asignar_codigo_barras_explicito_actualiza_audita_y_confirma():
    sesion = MagicMock()
    producto = _producto(id_producto=7, codigo_barras=None)
    datos = CodigoBarrasEntrada(codigo="7861234567890")
    with (
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto),
        patch(f"{PROD}.buscar_por_codigo_barras", return_value=None) as buscar_codigo,
        patch(f"{BITACORA}.registrar") as registrar,
    ):
        resultado = inventario_service.asignar_codigo_barras(sesion, 7, datos, ACTOR)

    assert resultado is producto
    assert producto.codigo_barras == "7861234567890"
    buscar_codigo.assert_called_once_with(sesion, "7861234567890")
    sesion.flush.assert_called_once_with()
    sesion.commit.assert_called_once_with()
    sesion.rollback.assert_not_called()
    sesion.refresh.assert_called_once_with(producto)
    registrar.assert_called_once_with(
        sesion,
        5,
        "producto",
        "ASIGNAR_CODIGO_BARRAS",
        {"id": 7, "codigo_barras": None},
        {"id": 7, "codigo_barras": "7861234567890"},
    )


def test_asignar_codigo_barras_genera_omite_o_regenera_segun_corresponda():
    sesion = MagicMock()
    producto = _producto(id_producto=7, codigo_barras=None)
    with (
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto),
        patch(f"{PROD}.buscar_por_codigo_barras", return_value=None) as buscar_codigo,
        patch(f"{BITACORA}.registrar") as registrar,
    ):
        inventario_service.asignar_codigo_barras(
            sesion, 7, CodigoBarrasEntrada(), ACTOR
        )
    generado = inventario_service._generar_ean13(7)
    assert producto.codigo_barras == generado
    buscar_codigo.assert_called_once_with(sesion, generado)
    registrar.assert_called_once_with(
        sesion,
        5,
        "producto",
        "ASIGNAR_CODIGO_BARRAS",
        {"id": 7, "codigo_barras": None},
        {"id": 7, "codigo_barras": generado},
    )
    sesion.commit.assert_called_once_with()

    sesion_rechazo = MagicMock()
    producto_actual = _producto(id_producto=7, codigo_barras="1111111111111")
    with (
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto_actual),
        patch(f"{PROD}.buscar_por_codigo_barras") as buscar_codigo,
        patch(f"{BITACORA}.registrar") as registrar,
        pytest.raises(Conflicto, match="ya tiene un código de barras"),
    ):
        inventario_service.asignar_codigo_barras(
            sesion_rechazo, 7, CodigoBarrasEntrada(), ACTOR
        )
    buscar_codigo.assert_not_called()
    registrar.assert_not_called()
    sesion_rechazo.flush.assert_not_called()
    sesion_rechazo.commit.assert_not_called()
    sesion_rechazo.rollback.assert_called_once_with()
    assert producto_actual.codigo_barras == "1111111111111"

    sesion_regenera = MagicMock()
    producto_regenerado = _producto(id_producto=7, codigo_barras="1111111111111")
    with (
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto_regenerado),
        patch(f"{PROD}.buscar_por_codigo_barras", return_value=producto_regenerado) as buscar_codigo,
        patch(f"{BITACORA}.registrar") as registrar,
    ):
        inventario_service.asignar_codigo_barras(
            sesion_regenera, 7, CodigoBarrasEntrada(regenerar=True), ACTOR
        )
    assert producto_regenerado.codigo_barras == generado
    buscar_codigo.assert_called_once_with(sesion_regenera, generado)
    registrar.assert_called_once_with(
        sesion_regenera,
        5,
        "producto",
        "ASIGNAR_CODIGO_BARRAS",
        {"id": 7, "codigo_barras": "1111111111111"},
        {"id": 7, "codigo_barras": generado},
    )
    sesion_regenera.commit.assert_called_once_with()
    sesion_regenera.refresh.assert_called_once_with(producto_regenerado)


def test_asignar_codigo_barras_rechaza_inexistente_inactivo_duplicado_o_integridad():
    datos = CodigoBarrasEntrada(codigo="7861234567890")
    sesion = MagicMock()
    with (
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=None),
        pytest.raises(NoEncontrado, match="producto no existe"),
    ):
        inventario_service.asignar_codigo_barras(sesion, 99, datos, ACTOR)
    sesion.rollback.assert_called_once_with()
    sesion.commit.assert_not_called()

    sesion_inactivo = MagicMock()
    with (
        patch(
            f"{PROD}.buscar_por_id_bloqueado",
            return_value=_producto(id_producto=7, activo=False),
        ),
        pytest.raises(Conflicto, match="producto inactivo"),
    ):
        inventario_service.asignar_codigo_barras(sesion_inactivo, 7, datos, ACTOR)
    sesion_inactivo.rollback.assert_called_once_with()
    sesion_inactivo.commit.assert_not_called()

    sesion_duplicado = MagicMock()
    producto = _producto(id_producto=7, codigo_barras=None)
    with (
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto),
        patch(
            f"{PROD}.buscar_por_codigo_barras",
            return_value=_producto(id_producto=8, codigo_barras="7861234567890"),
        ),
        pytest.raises(Conflicto, match="Ya existe un producto con ese código de barras"),
    ):
        inventario_service.asignar_codigo_barras(sesion_duplicado, 7, datos, ACTOR)
    assert producto.codigo_barras is None
    sesion_duplicado.flush.assert_not_called()
    sesion_duplicado.commit.assert_not_called()
    sesion_duplicado.rollback.assert_called_once_with()

    sesion_error = MagicMock()
    producto_error = _producto(id_producto=7, codigo_barras=None)
    sesion_error.flush.side_effect = _integrity("producto.codigo_barras")
    with (
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto_error),
        patch(f"{PROD}.buscar_por_codigo_barras", return_value=None),
        patch(f"{BITACORA}.registrar") as registrar,
        pytest.raises(Conflicto, match="Ya existe un producto con ese código de barras"),
    ):
        inventario_service.asignar_codigo_barras(sesion_error, 7, datos, ACTOR)
    registrar.assert_not_called()
    sesion_error.commit.assert_not_called()
    sesion_error.refresh.assert_not_called()
    sesion_error.rollback.assert_called_once_with()


def test_asignar_codigo_interno_reutiliza_existente_sin_consultar_ni_auditar():
    sesion = MagicMock()
    producto = _producto(id_producto=7, codigo_barras="2000000000077")
    with (
        patch(f"{PROD}.buscar_por_codigo_barras") as buscar_codigo,
        patch(f"{BITACORA}.registrar") as registrar,
    ):
        codigo = inventario_service._asignar_codigo_interno(sesion, producto, ACTOR)

    assert codigo == "2000000000077"
    buscar_codigo.assert_not_called()
    registrar.assert_not_called()
    sesion.flush.assert_not_called()


def test_asignar_codigo_interno_genera_audita_y_detecta_duplicado():
    sesion = MagicMock()
    producto = _producto(id_producto=7, codigo_barras=None)
    generado = inventario_service._generar_ean13(7)
    with (
        patch(f"{PROD}.buscar_por_codigo_barras", return_value=None) as buscar_codigo,
        patch(f"{BITACORA}.registrar") as registrar,
    ):
        codigo = inventario_service._asignar_codigo_interno(sesion, producto, ACTOR)

    assert codigo == generado
    assert producto.codigo_barras == generado
    buscar_codigo.assert_called_once_with(sesion, generado)
    sesion.flush.assert_called_once_with()
    registrar.assert_called_once_with(
        sesion,
        5,
        "producto",
        "ASIGNAR_CODIGO_BARRAS",
        {"id": 7, "codigo_barras": None},
        {"id": 7, "codigo_barras": generado},
    )

    sesion_duplicado = MagicMock()
    producto_duplicado = _producto(id_producto=7, codigo_barras=None)
    with (
        patch(
            f"{PROD}.buscar_por_codigo_barras",
            return_value=_producto(id_producto=8, codigo_barras=generado),
        ),
        patch(f"{BITACORA}.registrar") as registrar,
        pytest.raises(Conflicto, match="Ya existe un producto con ese código de barras"),
    ):
        inventario_service._asignar_codigo_interno(
            sesion_duplicado, producto_duplicado, ACTOR
        )
    assert producto_duplicado.codigo_barras is None
    sesion_duplicado.flush.assert_not_called()
    registrar.assert_not_called()


def test_etiquetas_devuelve_datos_y_asigna_codigos_faltantes():
    sesion = MagicMock()
    leche = _producto(
        id_producto=1,
        nombre="Leche",
        codigo_barras="2000000000015",
        precio_venta=Decimal("1.10"),
    )
    pan = _producto(
        id_producto=2,
        nombre="Pan",
        codigo_barras=None,
        precio_venta=Decimal("0.50"),
        codigo_interno="P02",
    )
    productos = {1: leche, 2: pan}
    datos = EtiquetaEntrada(id_productos=[1, 2], copias=3)
    with (
        patch(
            f"{PROD}.buscar_por_id_bloqueado",
            side_effect=lambda _sesion, id_producto: productos[id_producto],
        ),
        patch(f"{PROD}.buscar_por_codigo_barras", return_value=None) as buscar_codigo,
        patch(f"{BITACORA}.registrar") as registrar,
    ):
        etiquetas = inventario_service.etiquetas(sesion, datos, ACTOR)

    assert len(etiquetas) == 2
    assert etiquetas[0].id_producto == 1
    assert etiquetas[0].nombre == "Leche"
    assert etiquetas[0].codigo_barras == "2000000000015"
    assert etiquetas[0].precio == Decimal("1.10")
    assert etiquetas[0].copias == 3
    generado = inventario_service._generar_ean13(2)
    assert etiquetas[1].id_producto == 2
    assert etiquetas[1].nombre == "Pan"
    assert etiquetas[1].codigo_barras == generado
    assert etiquetas[1].precio == Decimal("0.50")
    assert etiquetas[1].copias == 3
    assert pan.codigo_barras == generado
    assert leche.codigo_barras == "2000000000015"
    buscar_codigo.assert_called_once_with(sesion, generado)
    sesion.flush.assert_called_once_with()
    registrar.assert_called_once_with(
        sesion,
        5,
        "producto",
        "ASIGNAR_CODIGO_BARRAS",
        {"id": 2, "codigo_barras": None},
        {"id": 2, "codigo_barras": generado},
    )
    sesion.commit.assert_called_once_with()
    sesion.rollback.assert_not_called()


def test_etiquetas_rechaza_producto_inexistente_o_inactivo():
    datos = EtiquetaEntrada(id_productos=[1], copias=1)
    sesion = MagicMock()
    with (
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=None),
        pytest.raises(NoEncontrado, match="producto no existe"),
    ):
        inventario_service.etiquetas(sesion, datos, ACTOR)
    sesion.rollback.assert_called_once_with()
    sesion.commit.assert_not_called()

    sesion_inactivo = MagicMock()
    with (
        patch(
            f"{PROD}.buscar_por_id_bloqueado",
            return_value=_producto(activo=False),
        ),
        pytest.raises(Conflicto, match="producto está inactivo"),
    ):
        inventario_service.etiquetas(sesion_inactivo, datos, ACTOR)
    sesion_inactivo.rollback.assert_called_once_with()
    sesion_inactivo.commit.assert_not_called()


def test_etiquetas_convierte_codigo_duplicado_e_integridad_en_conflicto():
    datos = EtiquetaEntrada(id_productos=[7], copias=2)
    sesion = MagicMock()
    producto = _producto(id_producto=7, codigo_barras=None)
    with (
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto),
        patch(
            f"{PROD}.buscar_por_codigo_barras",
            return_value=_producto(id_producto=8),
        ),
        patch(f"{BITACORA}.registrar") as registrar,
        pytest.raises(Conflicto, match="Ya existe un producto con ese código de barras"),
    ):
        inventario_service.etiquetas(sesion, datos, ACTOR)
    assert producto.codigo_barras is None
    registrar.assert_not_called()
    sesion.flush.assert_not_called()
    sesion.commit.assert_not_called()
    sesion.rollback.assert_called_once_with()
    sesion.refresh.assert_not_called()

    sesion_error = MagicMock()
    producto_error = _producto(id_producto=7, codigo_barras=None)
    sesion_error.flush.side_effect = _integrity("producto.codigo_barras")
    with (
        patch(f"{PROD}.buscar_por_id_bloqueado", return_value=producto_error),
        patch(f"{PROD}.buscar_por_codigo_barras", return_value=None),
        patch(f"{BITACORA}.registrar") as registrar,
        pytest.raises(Conflicto, match="Ya existe un producto con ese código de barras"),
    ):
        inventario_service.etiquetas(sesion_error, datos, ACTOR)
    # _asignar_codigo_interno audita antes del flush; la reversión deshace ambos.
    registrar.assert_called_once()
    sesion_error.commit.assert_not_called()
    sesion_error.rollback.assert_called_once_with()
    sesion_error.refresh.assert_not_called()
