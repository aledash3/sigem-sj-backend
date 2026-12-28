"""Verifica las expresiones SQL antes de enviarlas al motor."""

from datetime import UTC, date, datetime, time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.bitacora_auditoria import BitacoraAuditoria
from app.models.cliente import Fiado
from app.models.producto import Producto
from app.models.proveedor import Proveedor
from app.models.venta import CONFIRMADA, ZONA_ECUADOR, Venta
from app.repositories import bitacora_repository as bitacora
from app.repositories import cliente_repository as clientes
from app.repositories import producto_repository as productos
from app.repositories import proveedor_repository as proveedores
from app.repositories import reporte_repository as reportes
from app.services import producto_service


@pytest.fixture
def db():
    return MagicMock(spec=Session)


def test_periodo_incluye_el_inicio_y_excluye_el_dia_siguiente(db):
    db.get_bind.return_value.dialect.name = "postgresql"
    filtro = reportes._periodo(db, Venta.fecha_hora, date(2026, 1, 31), date(2026, 1, 31))
    inicio = datetime(2026, 1, 31, 5, tzinfo=UTC)
    fin = datetime(2026, 2, 1, 5, tzinfo=UTC)
    assert filtro.compare((Venta.fecha_hora >= inicio) & (Venta.fecha_hora < fin))


def test_sqlite_convierte_el_cambio_de_dia_a_utc_sin_fraccion(db):
    db.get_bind.return_value.dialect.name = "sqlite"
    assert reportes._medianoche(db, date(2026, 1, 1)) == "2026-01-01 05:00:00"


@pytest.mark.parametrize("zona", [UTC, None])
def test_instante_anterior_a_medianoche_en_ecuador(zona):
    local = reportes.local(datetime(2026, 1, 1, 4, 59, tzinfo=zona))
    assert local.date() == date(2025, 12, 31)
    assert local.time() == time(23, 59)


def test_buscar_productos_pasa_filtros_sin_forzar_activos(db):
    with patch.object(productos, "buscar", autospec=True) as buscar:
        salida = producto_service.buscar(db, "pan", 3, False)
    buscar.assert_called_once_with(db, "pan", 3, False)
    assert salida is buscar.return_value


def test_busqueda_combina_codigos_nombre_categoria_y_estado(db):
    productos.buscar(db, "A7", 3, True)
    consulta = (
        select(Producto)
        .order_by(Producto.nombre)
        .where(
            or_(
                Producto.nombre.ilike("%A7%"),
                Producto.codigo_interno == "A7",
                Producto.codigo_barras == "A7",
            ),
            Producto.id_categoria == 3,
            Producto.activo.is_(True),
        )
    )
    assert db.scalars.call_args.args[0].compare(consulta)


def test_bajo_minimo_incluye_igualdad_y_excluye_inactivos(db):
    productos.bajo_minimo(db)
    esperado = (
        select(Producto)
        .where(
            Producto.activo.is_(True),
            Producto.stock_actual <= Producto.stock_minimo,
        )
        .order_by(Producto.nombre)
    )
    assert db.scalars.call_args.args[0].compare(esperado)


def test_carga_en_bloque_asocia_por_id_aunque_cambie_el_orden(db):
    a, b = SimpleNamespace(id=2), SimpleNamespace(id=7)
    db.scalars.return_value = iter([b, a])
    assert productos.buscar_por_ids(db, [2, 7]) == {2: a, 7: b}
    db.scalars.assert_called_once()
    assert db.scalars.call_args.args[0].compare(select(Producto).where(Producto.id.in_([2, 7])))


def test_buscar_por_codigo_no_confunde_codigo_interno(db):
    resultado = productos.buscar_por_codigo_barras(db, "001")
    assert resultado is db.scalar.return_value
    assert db.scalar.call_args.args[0].compare(
        select(Producto).where(Producto.codigo_barras == "001")
    )


def test_proveedor_por_ruc_conserva_ceros_iniciales(db):
    resultado = proveedores.buscar_por_ruc(db, "0100000000001")
    assert resultado is db.scalar.return_value
    esperado = select(Proveedor).where(Proveedor.ruc == "0100000000001")
    assert db.scalar.call_args.args[0].compare(esperado)


def test_filtro_de_proveedor_inactivo_se_aplica_expresamente(db):
    proveedores.buscar(db, None, False)
    consulta = select(Proveedor).order_by(Proveedor.razon_social).where(Proveedor.activo.is_(False))
    assert db.scalars.call_args.args[0].compare(consulta)


def test_fiados_pendientes_se_ordenan_por_antiguedad_y_desempate(db):
    clientes.pendientes(db, 5)
    esperado = (
        select(Fiado)
        .where(Fiado.id_cliente == 5, Fiado.pendiente > 0)
        .order_by(Fiado.fecha, Fiado.id_venta)
    )
    assert db.scalars.call_args.args[0].compare(esperado)


def test_historial_excluye_anulaciones_y_cubre_el_ultimo_instante():
    dia = date(2026, 2, 1)
    esperado = select(Venta).where(
        Venta.id_cliente == 8,
        Venta.estado == CONFIRMADA,
        Venta.fecha_hora >= datetime.combine(dia, time.min, ZONA_ECUADOR),
        Venta.fecha_hora <= datetime.combine(dia, time.max, ZONA_ECUADOR),
    )
    assert clientes.confirmadas(8, dia, dia).compare(esperado)


def test_bitacora_limita_los_ultimos_eventos_de_la_entidad(db):
    bitacora.listar(db, "cliente", 2)
    consulta = (
        select(BitacoraAuditoria)
        .where(BitacoraAuditoria.entidad == "cliente")
        .order_by(BitacoraAuditoria.id.desc())
        .limit(2)
    )
    assert db.scalars.call_args.args[0].compare(consulta)
