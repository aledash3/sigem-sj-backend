"""Pruebas unitarias aisladas para el servicio de reportes (sin base de datos)."""

from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.services import reporte_service
from app.services.errores import ErrorNegocio


def _prod(
    id_prod: int,
    nombre: str,
    stock: Decimal,
    stock_minimo: Decimal = Decimal(5),
    costo: Decimal = Decimal("1.00"),
    categoria: str = "Lácteos",
    codigo: str = "P01",
) -> SimpleNamespace:
    return SimpleNamespace(
        id=id_prod,
        codigo_interno=codigo,
        nombre=nombre,
        stock_actual=stock,
        stock_minimo=stock_minimo,
        costo_unitario=costo,
        unidad_medida="unidad",
        categoria=SimpleNamespace(nombre=categoria),
    )


def test_dinero_e_informe():
    assert reporte_service.dinero(Decimal("1.235")) == Decimal("1.24")
    assert reporte_service.dinero(Decimal("1.234")) == Decimal("1.23")

    mismo_dia = reporte_service.informe("Diario", date(2026, 12, 1), date(2026, 12, 1))
    assert mismo_dia.periodo == "2026-12-01"

    rango = reporte_service.informe("Rango", date(2026, 12, 1), date(2026, 12, 10))
    assert rango.periodo == "2026-12-01 a 2026-12-10"

    with pytest.raises(ErrorNegocio, match="fecha inicial"):
        reporte_service.informe("Invalido", date(2026, 12, 10), date(2026, 12, 1))


def test_diario_completo_y_parcial():
    sesion = MagicMock()
    dia = date(2026, 12, 5)
    productos = [
        _prod(1, "Leche", Decimal(2), Decimal(5)),
        _prod(2, "Pan", Decimal(10), Decimal(5)),
    ]
    ventas = [
        (datetime(2026, 12, 5, 9, 0, tzinfo=UTC), "EFECTIVO", Decimal("10.00")),
        (datetime(2026, 12, 5, 10, 0, tzinfo=UTC), "QR", Decimal("5.00")),
        (datetime(2026, 12, 5, 11, 0, tzinfo=UTC), "TRANSFERENCIA", Decimal("7.50")),
    ]
    lotes = [("Yogur", date(2026, 12, 8), Decimal(3))]

    with (
        patch("app.services.reporte_service.repo.tabla", side_effect=["venta_tbl", "lote_tbl"]),
        patch("app.services.reporte_service.repo.ventas", return_value=ventas),
        patch("app.services.reporte_service.repo.productos", return_value=productos),
        patch("app.services.reporte_service.parametro_service.valor", return_value="7"),
        patch("app.services.reporte_service.repo.lotes", return_value=lotes),
    ):
        r = reporte_service.diario(sesion, dia)

    assert r.avisos == []
    assert r.totales == {"ventas": 3, "total": Decimal("22.50"), "stock_bajo": 1, "lotes_por_vencer": 1}
    assert r.secciones["Medios de pago"] == [
        {"medio": "EFECTIVO", "ventas": 1, "total": Decimal("10.00")},
        {"medio": "TRANSFERENCIA", "ventas": 2, "total": Decimal("12.50")},
    ]

    with (
        patch("app.services.reporte_service.repo.tabla", return_value=None),
        patch("app.services.reporte_service.repo.ventas", return_value=[]),
        patch("app.services.reporte_service.repo.productos", return_value=[]),
    ):
        parcial = reporte_service.diario(sesion, dia)

    assert len(parcial.avisos) == 3
    assert "Próximos a caducar" not in parcial.secciones


def test_inventario_valorizado():
    sesion = MagicMock()
    productos = [
        _prod(1, "Leche", Decimal(4), costo=Decimal("0.80"), categoria="Lácteos", codigo="L1"),
        _prod(2, "Arroz", Decimal(10), costo=Decimal("1.15"), categoria="Granos", codigo="G1"),
    ]
    with patch("app.services.reporte_service.repo.productos", return_value=productos):
        r = reporte_service.inventario(sesion, None)

    assert r.totales == {"productos": 2, "valor": Decimal("14.70")}
    assert r.secciones["Categorías"] == [
        {"categoría": "Granos", "valor": Decimal("11.50")},
        {"categoría": "Lácteos", "valor": Decimal("3.20")},
    ]


def test_sin_movimiento_parcial_y_con_datos():
    sesion = MagicMock()
    with patch("app.services.reporte_service.repo.tabla", return_value=None):
        parcial = reporte_service.sin_movimiento(sesion, 30, date(2026, 12, 10))
    assert len(parcial.avisos) == 2
    assert parcial.secciones == {}

    productos = [
        _prod(1, "Reciente", Decimal(5), costo=Decimal("2.00")),
        _prod(2, "Antiguo", Decimal(3), costo=Decimal("4.00")),
        _prod(3, "Nunca", Decimal(2), costo=Decimal("5.00")),
    ]
    ultimas = {
        1: datetime(2026, 12, 5, 10, 0, tzinfo=UTC),
        2: datetime(2026, 10, 1, 10, 0, tzinfo=UTC),
    }
    with (
        patch("app.services.reporte_service.repo.tabla", side_effect=["v", "d"]),
        patch("app.services.reporte_service.repo.ultimas_ventas", return_value=ultimas),
        patch("app.services.reporte_service.repo.productos", return_value=productos),
        patch("app.services.reporte_service.repo.local", side_effect=lambda dt: dt),
    ):
        r = reporte_service.sin_movimiento(sesion, 30, date(2026, 12, 10))

    assert r.totales == {"productos": 2, "valor_inmovilizado": Decimal("22.00")}
    assert [f["producto"] for f in r.secciones["Productos"]] == ["Antiguo", "Nunca"]
    assert r.secciones["Productos"][1]["última_venta"] == "Sin ventas"


def test_ventas_producto():
    sesion = MagicMock()
    desde, hasta = date(2026, 12, 1), date(2026, 12, 10)
    with patch("app.services.reporte_service.repo.tabla", return_value=None):
        parcial = reporte_service.ventas_producto(sesion, desde, hasta)
    assert len(parcial.avisos) == 2

    productos = [_prod(1, "Queso", Decimal(10), categoria="Lácteos", codigo="Q1")]
    lineas = [
        SimpleNamespace(
            id_producto=1,
            cantidad=Decimal(2),
            costo_unitario=Decimal("1.50"),
            subtotal_linea=Decimal("5.00"),
            total=Decimal("5.75"),
        )
    ]
    with (
        patch("app.services.reporte_service.repo.tabla", side_effect=["v", "d"]),
        patch("app.services.reporte_service.repo.productos", return_value=productos),
        patch("app.services.reporte_service.repo.lineas", return_value=lineas),
    ):
        r = reporte_service.ventas_producto(sesion, desde, hasta)

    assert r.totales["costo"] == Decimal("3.00")
    assert r.totales["utilidad"] == Decimal("2.00")
    assert r.secciones["Productos"][0]["código"] == "Q1"


def test_horarios_agrupa_por_dia_y_hora():
    sesion = MagicMock()
    ventas = [
        (datetime(2026, 12, 7, 9, 15, tzinfo=UTC), "EFECTIVO", Decimal("10.00")),  # Lunes
        (datetime(2026, 12, 7, 9, 45, tzinfo=UTC), "EFECTIVO", Decimal("5.00")),
    ]
    with (
        patch("app.services.reporte_service.repo.tabla", return_value="v"),
        patch("app.services.reporte_service.repo.ventas", return_value=ventas),
        patch("app.services.reporte_service.repo.local", side_effect=lambda dt: dt),
    ):
        r = reporte_service.horarios(sesion, date(2026, 12, 7), date(2026, 12, 7))

    assert r.secciones["Franjas horarias"] == [
        {"día": "Lunes", "franja": "09:00 - 09:59", "ventas": 2, "total": Decimal("15.00")}
    ]
    assert r.totales == {"ventas": 2, "total": Decimal("15.00")}


def test_cierres_y_anulaciones():
    sesion = MagicMock()
    turno = SimpleNamespace(
        id=1,
        fecha_cierre=datetime(2026, 12, 7, 18, 0, tzinfo=UTC),
        monto_inicial=Decimal("50.00"),
        diferencia=Decimal("-1.00"),
    )
    totales = [
        (1, "VENTA", "EFECTIVO", Decimal("30.00")),
        (1, "VENTA", "QR", Decimal("10.00")),
        (1, "INGRESO", "EFECTIVO", Decimal("5.00")),
        (1, "EGRESO", "EFECTIVO", Decimal("2.00")),
    ]
    with (
        patch("app.services.reporte_service.repo.cierres", return_value=[(turno, "Ana")]),
        patch("app.services.reporte_service.turno_caja_repository.totales_por_turno", return_value=totales),
        patch("app.services.reporte_service.repo.local", side_effect=lambda dt: dt),
        patch("app.services.reporte_service.repo.tabla", return_value="v"),
        patch("app.services.reporte_service.repo.anulaciones", return_value=[(1, 44, Decimal("8.00"))]),
    ):
        r = reporte_service.cierres(sesion, date(2026, 12, 1), date(2026, 12, 7), None)

    assert r.totales == {"turnos": 1, "diferencia": Decimal("-1.00")}
    assert r.secciones["Turnos"][0]["transferencia"] == Decimal("10.00")
    assert r.secciones["Anulaciones"] == [
        {"turno": 1, "venta": "44", "estado": "Anulada", "monto": Decimal("8.00")}
    ]


def test_frecuentes_con_y_sin_fuentes():
    sesion = MagicMock()
    desde, hasta = date(2026, 12, 1), date(2026, 12, 31)

    with patch("app.services.reporte_service.repo.tabla", return_value=None):
        assert len(reporte_service.frecuentes(sesion, desde, hasta, None).avisos) == 2

    clientes = [(5, "Luis", 9, Decimal("120.00"), datetime(2026, 12, 20, 12, 0, tzinfo=UTC))]
    with (
        patch("app.services.reporte_service.repo.tabla", side_effect=["v", "c"]),
        patch("app.services.reporte_service.parametro_service.valor", return_value="8"),
        patch("app.services.reporte_service.repo.clientes", return_value=clientes),
        patch("app.services.reporte_service.repo.local", side_effect=lambda dt: dt),
    ):
        rf = reporte_service.frecuentes(sesion, desde, hasta, None)
    assert rf.totales == {"clientes": 1, "total": Decimal("120.00")}


def test_mensual_separa_comprobantes_y_compras():
    sesion = MagicMock()
    venta_tbl = SimpleNamespace(c={})
    comprobantes = [
        (Decimal("10.00"), Decimal("1.50"), Decimal("11.50"), "FACTURA"),
        (Decimal("5.00"), Decimal("0.00"), Decimal("5.00"), None),
    ]
    compras = [(2, "Distribuidora", 3, Decimal("80.00"))]
    with (
        patch(
            "app.services.reporte_service.repo.tabla",
            side_effect=[venta_tbl, "sri_tbl", "comp_tbl", "prov_tbl"],
        ),
        patch("app.services.reporte_service.repo.comprobantes", return_value=comprobantes),
        patch("app.services.reporte_service.repo.compras", return_value=compras),
    ):
        rm = reporte_service.mensual(sesion, 2026, 12)

    assert rm.periodo == "2026-12-01 a 2026-12-31"
    assert rm.totales == {
        "base_imponible": Decimal("15.00"),
        "iva": Decimal("1.50"),
        "total": Decimal("16.50"),
        "compras": Decimal("80.00"),
    }
    assert rm.secciones["Comprobantes"][1]["tipo"] == "Sin clasificar"
