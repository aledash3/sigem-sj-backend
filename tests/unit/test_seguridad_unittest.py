"""Pruebas unitarias de app/seguridad.py escritas con unittest.TestCase (RNF-10).

Se ejecutan con pytest o con: python -m unittest tests.unit.test_seguridad_unittest
"""

import unittest
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

import jwt
from pydantic import SecretStr

from app import seguridad

SECRETO = "secreto-unitario-de-al-menos-32-caracteres"


def _configuracion(minutos: int = 480, secreto: str = SECRETO) -> SimpleNamespace:
    return SimpleNamespace(jwt_minutos=minutos, jwt_secreto=SecretStr(secreto))


class TestContrasenas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # bcrypt es lento a propósito: se calcula un solo hash para toda la clase
        cls.hash = seguridad.cifrar_contrasena("Clave.Segura1")

    def test_no_guarda_la_contrasena_en_texto_plano(self):
        self.assertNotIn("Clave.Segura1", self.hash)

    def test_usa_bcrypt_con_costo_minimo_10(self):
        self.assertTrue(self.hash.startswith("$2b$"))
        costo = int(self.hash.split("$")[2])
        self.assertGreaterEqual(costo, 10)
        self.assertEqual(costo, seguridad.COSTO_BCRYPT)

    def test_verifica_la_contrasena_correcta(self):
        self.assertTrue(seguridad.verificar_contrasena("Clave.Segura1", self.hash))

    def test_rechaza_una_contrasena_incorrecta(self):
        self.assertFalse(seguridad.verificar_contrasena("clave.segura1", self.hash))

    @patch.object(seguridad, "COSTO_BCRYPT", 4)
    def test_la_misma_contrasena_genera_hashes_distintos(self):
        # La sal aleatoria impide comparar hashes entre usuarios
        self.assertNotEqual(seguridad.cifrar_contrasena("igual"), seguridad.cifrar_contrasena("igual"))


@patch("app.seguridad.obtener_configuracion", return_value=_configuracion())
class TestTokens(unittest.TestCase):
    def test_crear_y_leer_token_devuelve_el_id(self, _config):
        token = seguridad.crear_token(7, "CAJERO")
        self.assertEqual(seguridad.leer_token(token), 7)

    def test_token_incluye_rol_y_expiracion(self, _config):
        antes = datetime.now(UTC)
        datos = jwt.decode(seguridad.crear_token(7, "CAJERO"), SECRETO, algorithms=["HS256"])
        self.assertEqual(datos["sub"], "7")
        self.assertEqual(datos["rol"], "CAJERO")
        expira = datetime.fromtimestamp(datos["exp"], UTC)
        self.assertAlmostEqual((expira - antes).total_seconds(), timedelta(minutes=480).total_seconds(), delta=5)

    def test_rechaza_un_token_firmado_con_otro_secreto(self, _config):
        falso = jwt.encode({"sub": "1", "exp": datetime.now(UTC) + timedelta(minutes=5)},
                           "otro-secreto-de-al-menos-32-caracteres", algorithm="HS256")
        with self.assertRaises(jwt.InvalidSignatureError):
            seguridad.leer_token(falso)

    def test_rechaza_un_token_alterado(self, _config):
        token = seguridad.crear_token(7, "CAJERO")
        cabecera, _datos, firma = token.split(".")
        otros = jwt.encode({"sub": "1", "rol": "ADMINISTRADOR"}, "x" * 32).split(".")[1]
        with self.assertRaises(jwt.PyJWTError):
            seguridad.leer_token(f"{cabecera}.{otros}.{firma}")

    def test_rechaza_un_token_vencido(self, config):
        config.return_value = _configuracion(minutos=-1)
        token = seguridad.crear_token(7, "CAJERO")
        with self.assertRaises(jwt.ExpiredSignatureError):
            seguridad.leer_token(token)

    def test_rechaza_texto_que_no_es_token(self, _config):
        with self.assertRaises(jwt.DecodeError):
            seguridad.leer_token("no-es-un-token")


if __name__ == "__main__":
    unittest.main()
