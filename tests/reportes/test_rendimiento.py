from decimal import Decimal
from time import perf_counter

import pytest
from sqlalchemy import text

from .apoyo import informe

pytestmark = pytest.mark.anyio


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
