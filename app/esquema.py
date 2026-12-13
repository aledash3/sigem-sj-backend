"""Prepara la base de datos al iniciar la API.

create_all solo crea las tablas ausentes. Aquí se aplican, de forma idempotente, los ajustes que
create_all no hace: columnas nuevas en tablas existentes y reglas que deben cumplirse en la propia
base de datos aunque alguien la modifique fuera de la API.
"""

from sqlalchemy import Engine, text

from app.database import Base

MENSAJE_BITACORA = "La bitácora de auditoría no admite cambios ni borrados."
MENSAJE_CIERRE = "El turno cerrado no admite cambios."

_POSTGRESQL = [
    # RF-CAJ-10. Proteger el arqueo y los movimientos que determinan su saldo.
    f"""CREATE OR REPLACE FUNCTION proteger_cierre() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION '{MENSAJE_CIERRE}' USING ERRCODE = 'check_violation';
        END $$""",
    """CREATE OR REPLACE TRIGGER tg_cierre_inmutable BEFORE UPDATE OR DELETE ON turno_caja
       FOR EACH ROW WHEN (OLD.estado = 'CERRADO') EXECUTE FUNCTION proteger_cierre()""",
    f"""CREATE OR REPLACE FUNCTION validar_turno_movimiento() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP <> 'INSERT' THEN
                PERFORM 1 FROM turno_caja WHERE id = OLD.id_turno AND estado = 'ABIERTO' FOR UPDATE;
                IF NOT FOUND THEN
                    RAISE EXCEPTION '{MENSAJE_CIERRE}' USING ERRCODE = 'check_violation';
                END IF;
            END IF;
            IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
            PERFORM 1 FROM turno_caja WHERE id = NEW.id_turno AND estado = 'ABIERTO' FOR UPDATE;
            IF NOT FOUND THEN
                RAISE EXCEPTION '{MENSAJE_CIERRE}' USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END $$""",
    """CREATE OR REPLACE TRIGGER tg_movimiento_abierto BEFORE INSERT OR UPDATE OR DELETE
       ON movimiento_caja FOR EACH ROW EXECUTE FUNCTION validar_turno_movimiento()""",
    # RF-CF-05: columna añadida después de publicar la tabla categoria en desarrollo
    (
        "ALTER TABLE categoria ADD COLUMN IF NOT EXISTS tarifa_iva NUMERIC(5, 2) NOT NULL DEFAULT 0 "
        "CONSTRAINT ck_categoria_tarifa_iva CHECK (tarifa_iva BETWEEN 0 AND 100)"
    ),
    # RF-INV-01: Inventario distingue la recepción física del estado comercial del pedido
    (
        "ALTER TABLE pedido_proveedor ADD COLUMN IF NOT EXISTS estado_recepcion VARCHAR(10) "
        "NOT NULL DEFAULT 'PENDIENTE' "
        "CONSTRAINT ck_pedido_recepcion CHECK (estado_recepcion IN ('PENDIENTE', 'RECIBIDA'))"
    ),
    # RF-INV-05: desglose por lote de cada salida para reintegrar a su origen
    "ALTER TABLE movimiento_inventario ADD COLUMN IF NOT EXISTS detalle_lotes JSONB",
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
_SQLITE += [
    f"""CREATE TRIGGER IF NOT EXISTS tg_cierre_{operacion} BEFORE {operacion} ON turno_caja
        WHEN OLD.estado = 'CERRADO' BEGIN SELECT RAISE(ABORT, '{MENSAJE_CIERRE}'); END"""
    for operacion in ("UPDATE", "DELETE")
]
_SQLITE += [
    f"""CREATE TRIGGER IF NOT EXISTS tg_movimiento_{operacion} BEFORE {operacion} ON movimiento_caja
        WHEN EXISTS (SELECT 1 FROM turno_caja WHERE estado = 'CERRADO' AND id IN ({turnos}))
        BEGIN SELECT RAISE(ABORT, '{MENSAJE_CIERRE}'); END"""
    for operacion, turnos in (("INSERT", "NEW.id_turno"), ("UPDATE", "OLD.id_turno, NEW.id_turno"),
                               ("DELETE", "OLD.id_turno"))
]


def preparar_base_datos(motor: Engine) -> None:
    Base.metadata.create_all(motor)
    sentencias = {"postgresql": _POSTGRESQL, "sqlite": _SQLITE}.get(motor.dialect.name, [])
    with motor.begin() as conexion:
        for sentencia in sentencias:
            conexion.execute(text(sentencia))
