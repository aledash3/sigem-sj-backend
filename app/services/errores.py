"""Errores de negocio compartidos. main.py los convierte en {"detail": mensaje} con su código HTTP."""


class ErrorNegocio(Exception):
    codigo_http = 422


class NoAutenticado(ErrorNegocio):
    codigo_http = 401


class SinPermiso(ErrorNegocio):
    codigo_http = 403


class NoEncontrado(ErrorNegocio):
    codigo_http = 404


class Conflicto(ErrorNegocio):
    codigo_http = 409


class CuentaBloqueada(ErrorNegocio):
    codigo_http = 423
