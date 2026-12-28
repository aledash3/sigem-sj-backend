from pathlib import Path

import pytest

from scripts.calidad import evaluar_alcance, evaluar_cobertura, revisar_archivos


@pytest.fixture(autouse=True)
def sin_resumen_de_ejemplo(monkeypatch):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)


@pytest.mark.parametrize("lineas,valido", [(300, True), (301, True), (500, True), (501, False)])
def test_limites_incluyen_comentarios_y_lineas_vacias(tmp_path, capsys, lineas, valido):
    archivo = tmp_path / "ejemplo.py"
    archivo.write_text("# encabezado\n" + "\n" * (lineas - 1))
    assert revisar_archivos([archivo]) is valido
    salida = capsys.readouterr().out
    if lineas > 300:
        assert str(lineas) in salida and "ejemplo.py" in salida


def test_funciones_duplicadas_generan_aviso(tmp_path, capsys):
    archivo = tmp_path / "ejemplo.py"
    cuerpo = "".join(f"    calcular({i})\n" for i in range(12))
    archivo.write_text(f"def uno():\n{cuerpo}\ndef dos():\n{cuerpo}")
    assert revisar_archivos([archivo])
    assert "duplicado" in capsys.readouterr().out


@pytest.mark.parametrize("lineas,funciones,valido", [(60, 3, True), (99, 2, False), (59, 5, False)])
def test_umbrales_independientes(lineas, funciones, valido):
    resumen = {"num_statements": 100, "covered_lines": lineas}
    datos = {
        f"f{i}": {"summary": {"num_statements": 1, "covered_lines": int(i < funciones)}}
        for i in range(5)
    }
    datos[""] = {"summary": resumen}  # El código ejecutado al importar el módulo no es una función.
    reporte = {
        "files": {str(Path("app/services/demo.py")): {"functions": datos, "summary": resumen}}
    }
    assert evaluar_alcance(reporte, "app/services/", "servicios") is valido


def test_sin_datos_no_se_aprueba():
    assert not evaluar_cobertura({"files": {}})


def modulo(ejecutadas):
    return {
        "summary": {"num_statements": 10, "covered_lines": 10},
        "functions": {
            f"f{i}": {"summary": {"num_statements": 1, "covered_lines": int(i < ejecutadas)}}
            for i in range(5)
        },
    }


@pytest.mark.parametrize("servicios,otras,valido", [
    (5, 0, False), (2, 5, False), (3, 3, True), (5, 1, True),
])
def test_minimos_global_y_de_servicios_son_independientes(servicios, otras, valido):
    archivos = {"app/services/a.py": modulo(servicios), "app/controllers/b.py": modulo(otras)}
    assert evaluar_cobertura({"files": archivos}) is valido


def test_reporte_limitado_a_servicios_es_insuficiente():
    assert not evaluar_cobertura({"files": {"app/services/a.py": modulo(5)}})
