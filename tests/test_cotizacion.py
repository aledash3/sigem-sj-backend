from sqlalchemy import event
from sqlalchemy.orm import Session

from app.models.categoria import Categoria
from app.models.producto import Producto
from app.schemas.venta_schema import CarritoEntrada
from app.services import venta_service


def test_cotizar_carrito_completo_carga_productos_en_bloque(motor):
    with Session(motor) as db:
        categoria = Categoria(nombre="General")
        db.add_all(
            Producto(id=i, nombre=f"P{i}", codigo_interno=str(i), categoria=categoria,
                     unidad_medida="unidad", precio_venta=1)
            for i in range(1, 201)
        )
        db.commit()

    consultas = []

    @event.listens_for(motor, "before_cursor_execute")
    def contar(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            consultas.append(statement)

    carrito = CarritoEntrada(detalles=[{"id_producto": i, "cantidad": 1} for i in range(200, 0, -1)])
    with Session(motor) as db:
        resultado = venta_service.cotizar(db, carrito)
    assert resultado.total == 200
    assert [l.id_producto for l in resultado.detalles] == list(range(200, 0, -1))
    assert len(consultas) == 2  # Productos con categoría y promociones vigentes.
