from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import load_workbook
from pypdf import PdfReader

from .apoyo import FILTROS, RUTA, informe

pytestmark = pytest.mark.anyio


async def test_inventario_alertas_y_umbral(cliente, admin, fuentes):
    panel = await informe(cliente, admin, "diario")
    assert panel["totales"] == {
        "ventas": 3,
        "total": "20.50",
        "stock_bajo": 1,
        "lotes_por_vencer": 1,
    }
    assert panel["secciones"]["Medios de pago"][0]["total"] == "16.50"
    assert panel["secciones"]["Próximos a caducar"][0]["producto"] == "Leche"
    inventario = await informe(cliente, admin, "inventario")
    assert inventario["totales"] == {"productos": 3, "valor": "24.00"}
    assert (await informe(cliente, admin, "inventario", id_categoria=2))["totales"][
        "valor"
    ] == "18.00"
    inactivos = await informe(cliente, admin, "sin-movimiento", dias=20)
    assert inactivos["totales"] == {"productos": 1, "valor_inmovilizado": "8.00"}
    assert (await informe(cliente, admin, "sin-movimiento", dias=21))["totales"]["productos"] == 0


async def test_ventas_clientes_y_cierre_sin_duplicar_anuladas(cliente, admin, fuentes):
    ventas = await informe(cliente, admin, "ventas")
    assert ventas["totales"] == {
        "cantidad": "6.000",
        "venta": "20.50",
        "base": "19.00",
        "costo": "8.00",
        "utilidad": "11.00",
    }
    for filas in ventas["secciones"].values():
        for campo, valor in ventas["totales"].items():
            assert sum(Decimal(f[campo]) for f in filas) == Decimal(valor)
    horas = (await informe(cliente, admin, "horarios"))["secciones"]["Franjas horarias"]
    assert [f["franja"][:2] for f in horas] == ["07", "18", "23"]
    assert all(f["día"] == "Sábado" for f in horas)
    cierre = (await informe(cliente, admin, "cierres"))["secciones"]
    assert cierre["Anulaciones"] == [
        {"turno": 1, "venta": "4", "estado": "Anulada", "monto": "100.00"}
    ]
    turno = cierre["Turnos"][0]
    assert turno["diferencia"] == "-2.00" and turno["efectivo"] == "16.50"
    assert turno["ingresos"] == "10.00" and turno["egresos"] == "15.00"
    clientes = (await informe(cliente, admin, "clientes-frecuentes"))["secciones"]["Clientes"]
    assert [f["cliente"] for f in clientes] == ["Ana", "José"]
    assert clientes[0]["visitas"] == 2 and clientes[0]["última_compra"] == "2026-12-12"
    mensual = await informe(cliente, admin, "mensual")
    assert mensual["totales"] == {
        "base_imponible": "20.00",
        "iva": "1.50",
        "total": "21.50",
        "compras": "8.05",
    }
    assert [f["tipo"] for f in mensual["secciones"]["Comprobantes"]] == ["Factura", "Ticket"]


async def test_exportaciones_conservan_totales(cliente, admin, fuentes):
    for nombre, parametros in FILTROS.items():
        reporte = await informe(cliente, admin, nombre)
        pdf = await cliente.get(
            RUTA + nombre, headers=admin, params=parametros | {"formato": "pdf"}
        )
        xlsx = await cliente.get(
            RUTA + nombre, headers=admin, params=parametros | {"formato": "xlsx"}
        )
        assert pdf.headers["content-type"] == "application/pdf"
        assert "spreadsheetml.sheet" in xlsx.headers["content-type"]
        texto = "\n".join(p.extract_text() for p in PdfReader(BytesIO(pdf.content)).pages)
        libro = load_workbook(BytesIO(xlsx.content))
        assert libro.sheetnames == ["Resumen", *reporte["secciones"]]
        assert reporte["titulo"] in texto
        resumen = list(libro["Resumen"].values)[4:]
        assert len(resumen) == len(reporte["totales"])
        resumen_pdf = texto.split("Indicador Valor\n", 1)[1].splitlines()
        for (etiqueta, excel), valor in zip(resumen, reporte["totales"].values(), strict=True):
            assert Decimal(str(excel)) == Decimal(valor)
            assert f"{etiqueta} {valor}" in resumen_pdf[: len(resumen)]
        if nombre == "inventario":
            assert libro["Productos"]["B5"].data_type == "s"
        libro.close()
