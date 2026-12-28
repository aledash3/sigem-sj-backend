"""Controles locales y de GitHub Actions para el código Python y coverage.py."""

import argparse
import ast
import json
import os
import subprocess
from pathlib import Path

AVISO = 300
MAXIMO = 500
MINIMO = 60


def revisar_archivos(archivos):
    """El tamaño bloquea la integración. Los cuerpos iguales requieren revisión humana."""
    valido = True
    cuerpos = {}
    for archivo in archivos:
        fuente = archivo.read_text(encoding="utf-8-sig")
        lineas = len(fuente.splitlines())
        if lineas > AVISO:
            nivel = "error" if lineas > MAXIMO else "warning"
            print(f"::{nivel} file={archivo}::{lineas} líneas. Separar por responsabilidad.")
            if lineas > MAXIMO:
                valido = False
        for nodo in ast.walk(ast.parse(fuente, filename=str(archivo))):
            if not isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if nodo.end_lineno - nodo.lineno + 1 > 40:
                print(f"::notice file={archivo},line={nodo.lineno}::{nodo.name} supera 40 líneas.")
            if nodo.end_lineno - nodo.lineno < 10:
                continue
            clave = tuple(ast.dump(sentencia) for sentencia in nodo.body)
            lugar = f"{archivo}:{nodo.lineno}"
            original = cuerpos.setdefault(clave, lugar)
            if original != lugar:
                print(
                    f"::warning file={archivo},line={nodo.lineno}::Cuerpo duplicado de {original}."
                )
    return valido


def evaluar_cobertura(reporte):
    cubiertas = lineas = ejecutadas = funciones = 0
    filas = [
        "## Cobertura unitaria de servicios",
        "",
        "| Archivo | Líneas cubiertas | Funciones ejecutadas |",
        "|---|---:|---:|",
    ]
    for ruta, datos in sorted(reporte["files"].items()):
        if not ruta.replace("\\", "/").startswith("app/services/"):
            continue
        resumen = datos["summary"]
        activas = [
            valor["summary"]["covered_lines"] > 0
            for nombre, valor in datos["functions"].items()
            if nombre and valor["summary"]["num_statements"]
        ]
        funciones += len(activas)
        ejecutadas += sum(activas)
        lineas += resumen["num_statements"]
        cubiertas += resumen["covered_lines"]
        filas.append(
            f"| {Path(ruta).name} | {resumen['covered_lines']}/{resumen['num_statements']} "
            f"| {sum(activas)}/{len(activas)} |"
        )

    if not lineas or not funciones:
        print("::error::Falta la medición de líneas o funciones de app.services.")
        return False
    filas.append(
        f"| **Total** | {cubiertas}/{lineas} ({cubiertas / lineas:.2%}) "
        f"| {ejecutadas}/{funciones} ({ejecutadas / funciones:.2%}) |"
    )
    texto = "\n".join(filas)
    print(texto)
    if destino := os.getenv("GITHUB_STEP_SUMMARY"):
        with Path(destino).open("a", encoding="utf-8") as salida:
            print(texto, file=salida)
    if cubiertas * 100 < MINIMO * lineas or ejecutadas * 100 < MINIMO * funciones:
        print(
            f"::error::Las pruebas unitarias deben cubrir al menos {MINIMO}% de líneas y de funciones."
        )
        return False
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cobertura", type=Path, help="Reporte JSON de coverage.py")
    args = parser.parse_args()
    if args.cobertura:
        return evaluar_cobertura(json.loads(args.cobertura.read_text(encoding="utf-8")))
    rutas = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "*.py"]
    ).decode("utf-8")
    archivos = (Path(ruta) for ruta in rutas.split("\0") if ruta)
    return revisar_archivos(p for p in archivos if p.is_file() and not p.is_symlink())


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
