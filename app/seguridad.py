from datetime import UTC, datetime, timedelta

import bcrypt
import jwt

from app.config import obtener_configuracion

# RNF-10: bcrypt con costo mínimo 10
COSTO_BCRYPT = 12
ALGORITMO_JWT = "HS256"


def cifrar_contrasena(contrasena: str) -> str:
    return bcrypt.hashpw(contrasena.encode(), bcrypt.gensalt(rounds=COSTO_BCRYPT)).decode()


def verificar_contrasena(contrasena: str, hash_guardado: str) -> bool:
    return bcrypt.checkpw(contrasena.encode(), hash_guardado.encode())


def crear_token(id_usuario: int, rol: str) -> str:
    config = obtener_configuracion()
    expira = datetime.now(UTC) + timedelta(minutes=config.jwt_minutos)
    datos = {"sub": str(id_usuario), "rol": rol, "exp": expira}
    return jwt.encode(datos, config.jwt_secreto.get_secret_value(), algorithm=ALGORITMO_JWT)


def leer_token(token: str) -> int:
    """Devuelve el ID del usuario o lanza jwt.PyJWTError si el token no es válido."""
    config = obtener_configuracion()
    datos = jwt.decode(token, config.jwt_secreto.get_secret_value(), algorithms=[ALGORITMO_JWT])
    return int(datos["sub"])
