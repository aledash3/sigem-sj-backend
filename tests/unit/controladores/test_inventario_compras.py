from datetime import UTC, date, datetime
from decimal import Decimal
from unittest.mock import patch, sentinel

import pytest

from app.controllers import compra_controller as compras
from app.controllers import inventario_controller as inventario
from app.controllers import pedido_controller as pedidos
from app.controllers import proveedor_controller as proveedores
from app.schemas.inventario_schema import MovimientoRespuesta

DB, ACTOR, DATOS = sentinel.db, sentinel.actor, sentinel.datos
DIA = date(2026, 10, 2)


@pytest.fixture
def movimiento():
    return MovimientoRespuesta(
        id=14,
        id_producto=9,
        id_usuario=3,
        id_lote=1,
        tipo="ENTRADA",
        producto={"id": 9, "nombre": "Leche", "codigo_interno": "L", "codigo_barras": None},
        usuario={"id": 3, "nombre_completo": "Operador"},
        cantidad=Decimal("2.5"),
        saldo=Decimal("8.5"),
        motivo=None,
        referencia="COMPRA 32",
        fecha_hora=datetime(2026, 10, 2, 19, tzinfo=UTC),
    )


def test_recepcion_conserva_documento_y_movimientos(movimiento):
    with patch.object(inventario.inventario_service, "recibir", autospec=True) as recibir:
        recibir.return_value = ("COMPRA", 32, [movimiento])
        respuesta = inventario.recibir(DATOS, DB, ACTOR)
    recibir.assert_called_once_with(DB, DATOS, ACTOR)
    assert (respuesta.origen, respuesta.id_documento) == ("COMPRA", 32)
    assert respuesta.movimientos == [movimiento]


def test_ajuste_devuelve_stock_resultante_y_no_cantidad_movida(movimiento):
    with patch.object(inventario.inventario_service, "ajustar", autospec=True) as ajustar:
        ajustar.return_value = (movimiento, Decimal("8.5"))
        respuesta = inventario.ajustar(DATOS, DB, ACTOR)
    ajustar.assert_called_once_with(DB, DATOS, ACTOR)
    assert respuesta.stock_actual == Decimal("8.5")
    assert respuesta.movimiento.cantidad == Decimal("2.5")


def test_pdf_se_genera_con_las_etiquetas_del_operador():
    with (
        patch.object(inventario.inventario_service, "etiquetas", autospec=True) as generar,
        patch.object(inventario.etiqueta_service, "pdf", return_value=b"%PDF-1.4") as pdf,
    ):
        respuesta = inventario.etiquetas_pdf(DATOS, DB, ACTOR)
    generar.assert_called_once_with(DB, DATOS, ACTOR)
    pdf.assert_called_once_with(generar.return_value)
    assert respuesta.status_code == 201
    assert respuesta.media_type == "application/pdf"
    assert respuesta.body == b"%PDF-1.4"
    assert respuesta.headers["content-disposition"] == 'inline; filename="etiquetas.pdf"'


@pytest.mark.parametrize(
    "accion,entrada,metodo,argumentos",
    [
        (inventario.lotes, (DB, ACTOR, 8, False, DIA), "listar_lotes", (DB, 8, False, DIA)),
        (
            inventario.kardex,
            (DB, ACTOR, 8, DIA, DIA, "SALIDA", 5),
            "kardex",
            (DB, 8, DIA, DIA, "SALIDA", 5),
        ),
        (
            inventario.asignar_codigo_barras,
            (8, DATOS, DB, ACTOR),
            "asignar_codigo_barras",
            (DB, 8, DATOS, ACTOR),
        ),
        (inventario.etiquetas, (DATOS, DB, ACTOR), "etiquetas", (DB, DATOS, ACTOR)),
    ],
)
def test_inventario_respeta_producto_filtros_y_actor(accion, entrada, metodo, argumentos):
    with patch.object(inventario.inventario_service, metodo, autospec=True) as servicio:
        salida = accion(*entrada)
    servicio.assert_called_once_with(*argumentos)
    assert salida is servicio.return_value


@pytest.mark.parametrize(
    "modulo,servicio,estado",
    [
        (compras, compras.compra_service, "PAGADA"),
        (pedidos, pedidos.pedido_service, "CANCELADO"),
    ],
)
def test_filtro_por_proveedor_y_un_solo_dia(modulo, servicio, estado):
    with patch.object(servicio, "buscar", autospec=True) as buscar:
        salida = modulo.buscar(DB, ACTOR, 12, DIA, DIA, estado)
    buscar.assert_called_once_with(DB, 12, DIA, DIA, estado)
    assert salida is buscar.return_value


def test_buscar_inactivos_no_equivale_a_omitir_el_filtro():
    with patch.object(proveedores.proveedor_service, "buscar", autospec=True) as buscar:
        salida = proveedores.buscar(DB, ACTOR, "Andina", False)
    buscar.assert_called_once_with(DB, "Andina", False)
    assert salida is buscar.return_value


def test_pago_conserva_el_autor_y_la_factura():
    with patch.object(compras.compra_service, "pagar", autospec=True) as pagar:
        factura = compras.pagar(44, DB, ACTOR)
    pagar.assert_called_once_with(DB, 44, ACTOR)
    assert factura is pagar.return_value


def test_cambio_de_estado_conserva_el_pedido_y_el_actor():
    with patch.object(pedidos.pedido_service, "cambiar_estado", autospec=True) as cambiar:
        pedido = pedidos.cambiar_estado(29, DATOS, DB, ACTOR)
    cambiar.assert_called_once_with(DB, 29, DATOS, ACTOR)
    assert pedido is cambiar.return_value
