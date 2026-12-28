from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models.caja import MovimientoCaja, TurnoCaja
from app.models.categoria import Categoria
from app.models.producto import Producto
from app.models.usuario import Usuario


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
