"""Prepara la base de datos al iniciar la API.

create_all solo crea las tablas ausentes. Aquí se aplican, de forma idempotente, los ajustes que
create_all no hace: columnas nuevas en tablas existentes y reglas que deben cumplirse en la propia
base de datos aunque alguien la modifique fuera de la API.
"""

from sqlalchemy import Engine, text

from app.database import Base

MENSAJE_BITACORA = "La bitácora de auditoría no admite cambios ni borrados."

_POSTGRESQL = [
    # RF-CF-05: columna añadida después de publicar la tabla categoria en desarrollo
    (
        "ALTER TABLE categoria ADD COLUMN IF NOT EXISTS tarifa_iva NUMERIC(5, 2) NOT NULL DEFAULT 0 "
        "CONSTRAINT ck_categoria_tarifa_iva CHECK (tarifa_iva BETWEEN 0 AND 100)"
    ),
    # RNF-11: la bitácora es inmutable también para quien se conecte directamente a PostgreSQL
    f"""CREATE OR REPLACE FUNCTION bitacora_inmutable() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION '{MENSAJE_BITACORA}' USING ERRCODE = 'insufficient_privilege';
        END $$""",
    (
        "CREATE OR REPLACE TRIGGER tg_bitacora_inmutable BEFORE UPDATE OR DELETE ON bitacora_auditoria "
        "FOR EACH ROW EXECUTE FUNCTION bitacora_inmutable()"
    ),
    (
        "CREATE OR REPLACE TRIGGER tg_bitacora_sin_truncate BEFORE TRUNCATE ON bitacora_auditoria "
        "FOR EACH STATEMENT EXECUTE FUNCTION bitacora_inmutable()"
    ),
]

# Equivalente para la base SQLite en memoria de las pruebas
_SQLITE = [
    f"CREATE TRIGGER IF NOT EXISTS tg_bitacora_sin_{operacion.lower()} BEFORE {operacion} "
    f"ON bitacora_auditoria BEGIN SELECT RAISE(ABORT, '{MENSAJE_BITACORA}'); END"
    for operacion in ("UPDATE", "DELETE")
]


def preparar_base_datos(motor: Engine) -> None:
    Base.metadata.create_all(motor)
    sentencias = {"postgresql": _POSTGRESQL, "sqlite": _SQLITE}.get(motor.dialect.name, [])
    with motor.begin() as conexion:
        for sentencia in sentencias:
            conexion.execute(text(sentencia))
