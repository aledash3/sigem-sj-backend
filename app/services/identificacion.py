"""Validación de identificaciones ecuatorianas (RN-VEN-03; reutilizable por Clientes #6).

La SRS admite cédula de 10 dígitos o RUC de 13. Se guardan como texto para conservar los ceros
iniciales.

- Cédula: provincia 01 a 24 (o 30, ecuatorianos en el exterior), tercer dígito menor que 6 y
  dígito verificador por módulo 10.
- RUC de persona natural: una cédula válida seguida de un establecimiento distinto de 000.
- RUC de sociedad privada (tercer dígito 9) o pública (6): se valida la estructura (provincia,
  tipo y establecimiento). No se exige el módulo 11 porque el SRI emite RUC de sociedades que ya
  no lo cumplen.
"""


def _provincia_valida(numero: str) -> bool:
    provincia = int(numero[:2])
    return 1 <= provincia <= 24 or provincia == 30


def cedula_valida(cedula: str) -> bool:
    if len(cedula) != 10 or not cedula.isdigit() or not _provincia_valida(cedula) or int(cedula[2]) >= 6:
        return False
    suma = 0
    for posicion, cifra in enumerate(cedula[:9]):
        producto = int(cifra) * (2 if posicion % 2 == 0 else 1)
        suma += producto - 9 if producto > 9 else producto
    return (10 - suma % 10) % 10 == int(cedula[9])


def ruc_valido(ruc: str) -> bool:
    if len(ruc) != 13 or not ruc.isdigit() or not _provincia_valida(ruc):
        return False
    tipo = int(ruc[2])
    if tipo < 6:
        return cedula_valida(ruc[:10]) and ruc[10:] != "000"
    if tipo == 9:
        return ruc[10:] != "000"
    if tipo == 6:
        return ruc[9:] != "0000"
    return False


def validar_identificacion(identificacion: str) -> str:
    """Devuelve la identificación limpia o lanza ValueError con un mensaje para el usuario.

    >>> validar_identificacion(" 1710034065 ")
    '1710034065'
    >>> validar_identificacion("1710034065001")
    '1710034065001'
    >>> validar_identificacion("1710034065000")
    Traceback (most recent call last):
        ...
    ValueError: identificacion: debe ser una cédula de 10 dígitos o un RUC de 13 válidos
    """
    identificacion = identificacion.strip()
    if len(identificacion) == 10 and cedula_valida(identificacion):
        return identificacion
    if len(identificacion) == 13 and ruc_valido(identificacion):
        return identificacion
    raise ValueError("identificacion: debe ser una cédula de 10 dígitos o un RUC de 13 válidos")
