import importlib.util
import runpy
from pathlib import Path

import pytest

from reorganizator import __main__ as cli

RAIZ = Path(__file__).resolve().parents[1]


def _commands(parser):
    action = next(a for a in parser._actions if a.dest == "comando")
    return set(action.choices)


def test_cli_offers_migration_lab_when_modules_are_present():
    assert cli.lab_available()
    assert "laboratorio-migracao" in _commands(cli._parser())


def test_distributed_cli_hides_migration_lab(monkeypatch, capsys):
    real = importlib.util.find_spec

    def without_migration(name, *args):
        if name == "reorganizator.planning.migration":
            return None
        return real(name, *args)

    monkeypatch.setattr(importlib.util, "find_spec", without_migration)
    assert not cli.lab_available()
    parser = cli._parser()
    assert "laboratorio-migracao" not in _commands(parser)
    assert {"varrer", "classificar", "simular", "aprovar", "exportar"} <= _commands(
        parser
    )
    with pytest.raises(SystemExit) as error:
        parser.parse_args(["laboratorio-migracao", "preparar"])
    assert error.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


def test_manual_html_keeps_text_and_drops_block_margins(tmp_path, qapp):
    # qapp garante o QApplication dos demais testes antes do QGuiApplication do script.
    manual = runpy.run_path(str(RAIZ / "scripts" / "manual.py"))
    output = tmp_path / "Manual.html"
    manual["converter"](RAIZ / "MANUAL.md", output)
    html = output.read_text(encoding="utf-8")
    assert html.startswith("<!DOCTYPE html>")
    assert "<title>Manual do Reorganizator Pro 0.1.0</title>" in html
    assert "<h2>" in html and "margin-top" not in html
    assert "não move, não renomeia e não apaga" in html
    assert "<table" in html


def test_package_requirements_pin_every_runtime_dependency():
    text = (RAIZ / "pyproject.toml").read_text(encoding="utf-8")
    pins = {
        line.split("==")[0].strip().lower().replace("_", "-")
        for line in (RAIZ / "packaging" / "requisitos-empacotamento.txt")
        .read_text(encoding="utf-8")
        .splitlines()
        if "==" in line and not line.startswith("#")
    }
    start = text.index("dependencies = [")
    runtime = text[start : text.index("]", start)]
    for line in runtime.splitlines()[1:]:
        name = line.strip().strip('",').split("==")[0].strip().lower()
        if name:
            assert name.replace("_", "-") in pins, name
