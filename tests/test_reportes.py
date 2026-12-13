from datetime import UTC, datetime
from decimal import Decimal
from io import BytesIO
from time import perf_counter

import pytest
from openpyxl import load_workbook
from pypdf import PdfReader
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models.caja import MovimientoCaja, TurnoCaja
from app.models.categoria import Categoria
from app.models.producto import Producto
from app.models.usuario import Usuario
from app.models.venta import ahora_ecuador
from tests.apoyo_ventas import abrir_turno, crear_producto, poner_stock, venta
from tests.conftest import crear_usuario

pytestmark = pytest.mark.anyio
RUTA = "/api/reportes/"
FECHAS = {"desde": "2026-12-12", "hasta": "2026-12-12"}
FILTROS = {
    "diario": {"dia": "2026-12-12"},
    "inventario": {},
    "sin-movimiento": {"dias": 15, "dia": "2026-12-12"},
    "ventas": FECHAS,
    "horarios": FECHAS,
    "cierres": FECHAS,
    "clientes-frecuentes": {**FECHAS, "minimo_visitas": 1},
    "mensual": {"anio": 2026, "mes": 12},
}


@pytest.fixture
def fuentes(motor, admin):
    """Contrato de la SDD. Las tablas auxiliares existen solo en la base aislada de la prueba."""
    with Session(motor) as s, s.begin():
        s.add_all([Categoria(id=1, nombre="Lácteos"), Categoria(id=2, nombre="Panadería")])
        s.flush()
        for i, nombre, stock, costo in [
            (1, "Leche", 2, 3),
            (2, "Pan", 10, 1),
            (3, "=1+1", 4, 2),
            (4, "Retirado", 40, 1),
        ]:
            s.add(
                Producto(
                    id=i,
                    nombre=nombre,
                    codigo_interno=f"P{i}",
                    id_categoria=1 if i == 1 else 2,
                    stock_actual=stock,
                    costo_unitario=costo,
                    precio_venta=10,
                    stock_minimo=2,
                    unidad_medida="unidad",
                    activo=i != 4,
                )
            )
        usuario = s.query(Usuario).filter_by(correo="admin@example.org").one()
        s.add(TurnoCaja(id=1, id_usuario=usuario.id, monto_inicial=50))
        s.flush()
        for tipo, medio, monto in [
            ("VENTA", "EFECTIVO", 16.50),
            ("VENTA", "QR", 4),
            ("ABONO", "EFECTIVO", 10),
            ("EGRESO", "EFECTIVO", 15),
        ]:
            s.add(
                MovimientoCaja(
                    id_turno=1,
                    id_usuario=usuario.id,
                    monto=monto,
                    tipo=tipo,
                    medio_pago=medio,
                    concepto="Prueba",
                )
            )
        s.flush()
        turno = s.get(TurnoCaja, 1)
        turno.estado = "CERRADO"
        turno.fecha_cierre = datetime(2026, 12, 13, 4, 58, tzinfo=UTC)
        turno.efectivo_contado = Decimal("59.50")
        turno.transferencias_verificadas = 4
        turno.diferencia = -2
        turno.observacion = "Faltante"

    with motor.begin() as c:
        for sentencia in [
            # Ventas (#4) ya crea sus tablas reales. En esta base aislada se retiran para que el
            # contrato mínimo de la SDD de abajo sea la única versión (SQLite no las reemplaza solas).
            "DROP TABLE IF EXISTS comprobante_sri",
            "DROP TABLE IF EXISTS detalle_venta",
            "DROP TABLE IF EXISTS venta",
            """CREATE TEMPORARY TABLE venta (id INTEGER PRIMARY KEY, id_turno INTEGER, id_cliente INTEGER,
               fecha_hora TIMESTAMP, estado TEXT, medio_pago TEXT, subtotal NUMERIC(12,2),
               valor_iva NUMERIC(12,2), total NUMERIC(12,2), fecha_anulacion TIMESTAMP)""",
            """CREATE TEMPORARY TABLE detalle_venta (id_venta INTEGER, id_producto INTEGER, cantidad NUMERIC(12,3),
               costo_unitario NUMERIC(12,2), subtotal_linea NUMERIC(12,2), total NUMERIC(12,2))""",
            "CREATE TEMPORARY TABLE cliente (id_cliente INTEGER PRIMARY KEY, nombre_completo TEXT)",
            "CREATE TEMPORARY TABLE comprobante_sri (id_venta INTEGER PRIMARY KEY)",
            "CREATE TEMPORARY TABLE proveedor (id INTEGER PRIMARY KEY, razon_social TEXT)",
            "CREATE TEMPORARY TABLE compra_proveedor (id_proveedor INTEGER, fecha_compra DATE, monto_total NUMERIC(12,2))",
            "CREATE TEMPORARY TABLE lote_caducidad (id_producto INTEGER, fecha_caducidad DATE, cantidad_disponible NUMERIC(12,3))",
            """INSERT INTO venta VALUES
               (1,1,1,'2026-12-12 12:15:00','CONFIRMADA','EFECTIVO',10,1.50,11.50,NULL),
               (2,1,2,'2026-12-12 23:40:00','CONFIRMADA','QR',4,0,4,NULL),
               (3,1,1,'2026-12-13 04:30:00','CONFIRMADA','EFECTIVO',5,0,5,NULL),
               (4,1,2,'2026-12-12 12:30:00','ANULADA','EFECTIVO',100,0,100,'2026-12-12 12:40:00'),
               (5,2,2,'2026-11-22 12:30:00','CONFIRMADA','EFECTIVO',2,0,2,NULL),
               (6,2,2,'2026-12-13 05:00:00','CONFIRMADA','EFECTIVO',1,0,1,NULL)""",
            """INSERT INTO detalle_venta VALUES
               (1,1,2,2,8,9.20),(1,2,1,1,2,2.30),(2,2,2,1,4,4),(3,2,1,1,5,5),
               (4,3,1,2,100,100),(5,3,1,2,2,2),(6,3,1,1,1,1)""",
            "INSERT INTO cliente VALUES (1,'Ana'),(2,'José')",
            "INSERT INTO comprobante_sri VALUES (1)",
            "INSERT INTO proveedor VALUES (1,'Proveedor A'),(2,'Proveedor B')",
            "INSERT INTO compra_proveedor VALUES (1,'2026-12-12',6.05),(1,'2026-12-15',2),(2,'2026-11-30',20)",
            "INSERT INTO lote_caducidad VALUES (1,'2026-12-17',2),(2,'2027-01-01',1),(3,'2026-12-13',0)",
        ]:
            c.execute(text(sentencia))


async def informe(cliente, admin, nombre, **opciones):
    respuesta = await cliente.get(RUTA + nombre, headers=admin, params=FILTROS[nombre] | opciones)
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()


async def test_ventas_con_iva_mixto_conservan_importes_por_linea(
    cliente, admin, cajero, motor, monkeypatch
):
    instante = datetime(2026, 12, 12, 15, tzinfo=UTC)
    monkeypatch.setattr("app.services.venta_service.ahora_ecuador", lambda: instante)
    turno = await abrir_turno(cliente, cajero)
    exento = await crear_producto(cliente, admin, "EX", "5.00")
    gravado = await crear_producto(cliente, admin, "GR", "5.75", "15")
    for producto in (exento, gravado):
        poner_stock(motor, producto["id"], 2)
    datos = venta("iva-mixto", [(exento["id"], 1), (gravado["id"], 1)], id_turno=turno["id"])
    cobro = await cliente.post("/api/ventas", headers=cajero, json=datos)
    assert cobro.status_code == 201, cobro.text

    reporte = await informe(cliente, admin, "ventas")
    filas = {p["código"]: p for p in reporte["secciones"]["Productos"]}
    assert {k: p["venta"] for k, p in filas.items()} == {"EX": "5.00", "GR": "5.75"}
    for fila in filas.values():
        assert fila["base"] == "5.00"
        assert fila["utilidad"] == "4.00"
    assert reporte["secciones"]["Categorías"][0]["venta"] == "10.75"
    assert reporte["totales"]["venta"] == "10.75"


@pytest.mark.parametrize("cerrar_antes", [False, True])
async def test_cierre_con_fiado_anulado(cliente, admin, cajero, comprador, motor, cerrar_antes):
    hoy = ahora_ecuador().date()
    turno = await abrir_turno(cliente, cajero)
    producto = await crear_producto(cliente, admin, "FI", "35.00")
    poner_stock(motor, producto["id"], 1)
    limite = await cliente.put(
        f"/api/clientes/{comprador['id']}/limite", headers=admin, json={"limite": 50}
    )
    assert limite.status_code == 200
    datos = venta(
        "fiado-cierre",
        [(producto["id"], 1)],
        medio="FIADO",
        recibido=None,
        id_cliente=comprador["id"],
        id_turno=turno["id"],
    )
    cobro = await cliente.post("/api/ventas", headers=cajero, json=datos)
    assert cobro.status_code == 201, cobro.text
    id_venta = cobro.json()["id"]

    async def cerrar():
        respuesta = await cliente.post(
            f"/api/caja/turnos/{turno['id']}/cierre",
            headers=cajero,
            json={"efectivo_contado": "50.00", "transferencias_verificadas": "0.00"},
        )
        assert respuesta.is_success, respuesta.text
        return respuesta.json()

    if cerrar_antes:
        cierre = await cerrar()
    anulacion = await cliente.post(
        f"/api/ventas/{id_venta}/anulacion", headers=admin, json={"motivo": "Cobro duplicado"}
    )
    assert anulacion.status_code == 200, anulacion.text
    if not cerrar_antes:
        cierre = await cerrar()

    reporte = await informe(cliente, admin, "cierres", desde=hoy, hasta=ahora_ecuador().date())
    fila = reporte["secciones"]["Turnos"][0]
    assert Decimal(fila["fiado"]) == Decimal(cierre["ventas_fiado"]) == (35 if cerrar_antes else 0)
    assert Decimal(fila["egresos"]) == 0
    assert reporte["secciones"]["Anulaciones"] == [
        {"turno": turno["id"], "venta": str(id_venta), "estado": "Anulada", "monto": "35.00"}
    ]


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


async def test_roles_y_fechas(cliente, admin, cajero, fuentes):
    bodega = await crear_usuario(cliente, admin, "BODEGUERO", "1700000003")
    for nombre in ("inventario", "ventas", "sin-movimiento", "mensual"):
        r = await cliente.get(
            RUTA + nombre, headers=cajero, params=FILTROS[nombre] | {"formato": "xlsx"}
        )
        assert r.status_code == 403
    assert (await informe(cliente, cajero, "cierres"))["totales"]["turnos"] == 0
    assert (
        await cliente.get(RUTA + "cierres", headers=cajero, params=FECHAS | {"id_cajero": 1})
    ).status_code == 403
    assert (await cliente.get(RUTA + "cierres", headers=bodega, params=FECHAS)).status_code == 403
    assert (await cliente.get(RUTA + "diario")).status_code == 401
    for nombre, params in [
        ("ventas", FECHAS | {"desde": "2026-12-15"}),
        ("mensual", {"anio": 2026, "mes": 13}),
        ("diario", {"formato": "csv"}),
        ("sin-movimiento", {"dias": 0}),
    ]:
        assert (await cliente.get(RUTA + nombre, headers=admin, params=params)).status_code == 422


async def test_fuentes_pendientes_sin_inventar_totales(cliente, admin, monkeypatch):
    monkeypatch.setattr("app.repositories.reporte_repository.tabla", lambda sesion, nombre: None)
    for nombre in ("ventas", "sin-movimiento", "clientes-frecuentes", "mensual"):
        r = await informe(cliente, admin, nombre)
        assert r["avisos"] and not r["totales"]
    assert (await informe(cliente, admin, "diario"))["avisos"]
    for formato in ("pdf", "xlsx"):
        respuesta = await cliente.get(
            RUTA + "mensual", headers=admin, params=FILTROS["mensual"] | {"formato": formato}
        )
        assert respuesta.status_code == 200
        if formato == "pdf":
            assert (
                "Fuente pendiente" in PdfReader(BytesIO(respuesta.content)).pages[0].extract_text()
            )
        else:
            assert (
                "Fuente pendiente"
                in load_workbook(BytesIO(respuesta.content))["Resumen"]["A3"].value
            )


async def test_rendimiento_mensual(cliente, admin, fuentes, motor):
    """RNF-02. Medir la consulta HTTP, sin incluir la preparación de datos."""
    with motor.begin() as c:
        registros = [{"i": i} for i in range(10, 10010)]
        c.execute(
            text("""INSERT INTO turno_caja (id, id_usuario, estado, monto_inicial)
            SELECT 3, id_usuario, 'ABIERTO', 0 FROM turno_caja WHERE id = 1""")
        )
        c.execute(
            text("""INSERT INTO venta VALUES
            (:i, 3, 1, '2026-10-10 12:00:00', 'CONFIRMADA', 'EFECTIVO', 5, 0, 5, NULL)"""),
            registros,
        )
        c.execute(text("INSERT INTO detalle_venta VALUES (:i, 1, 1, 3, 5, 5)"), registros)
        c.execute(
            text("""INSERT INTO movimiento_caja
            (id_turno, id_usuario, tipo, monto, concepto, medio_pago, id_origen, fecha)
            SELECT t.id, t.id_usuario, 'VENTA', v.total, 'Prueba', v.medio_pago,
                   CAST(v.id AS VARCHAR), v.fecha_hora
            FROM venta v JOIN turno_caja t ON t.id = v.id_turno WHERE t.id = 3""")
        )
        c.execute(
            text("""UPDATE turno_caja SET estado = 'CERRADO', fecha_cierre = '2026-10-11 01:00:00',
            efectivo_contado = 50000, diferencia = 0, transferencias_verificadas = 0 WHERE id = 3""")
        )
    periodo = {"desde": "2026-10-01", "hasta": "2026-10-31"}
    for nombre in ("ventas", "inventario", "cierres"):
        inicio = perf_counter()
        resultado = await informe(
            cliente, admin, nombre, **(periodo if nombre != "inventario" else {})
        )
        segundos = perf_counter() - inicio
        print(f"{nombre}: {segundos:.3f} s")
        assert segundos < 15
        if nombre == "ventas":
            assert Decimal(resultado["totales"]["venta"]) == 50000
        elif nombre == "cierres":
            assert Decimal(resultado["secciones"]["Turnos"][0]["efectivo"]) == 50000
