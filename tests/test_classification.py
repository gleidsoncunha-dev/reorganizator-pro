import json
import os
import sqlite3
import subprocess
import sys
from importlib.resources import files
from pathlib import Path

import pytest
import win32file

from reorganizator.catalog import open_catalog
from reorganizator.classification.config import load_revision
from reorganizator.classification.service import classify_inventory
from reorganizator.inventory import resume_scan, start_scan
from reorganizator.planning.duplicates import duplicate_report
from reorganizator.windows import create_private_directory, current_user_sid


def _command(tmp_path, *args, success=True):
    env = {**os.environ, "PYTHONPATH": str(Path("src").resolve()), "PYTHONUTF8": "1"}
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "reorganizator",
            "--catalogo",
            str(tmp_path / "catalogo"),
            *map(str, args),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        check=False,
    )
    if success:
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)
    assert result.returncode == 1, result
    return result.stderr


def _scan(tmp_path, entries):
    source = tmp_path / "origem"
    source.mkdir()
    for path, body in entries.items():
        item = source / path
        item.parent.mkdir(parents=True, exist_ok=True)
        item.write_bytes(body)
    with open_catalog(tmp_path / "catalogo") as db:
        run_id = start_scan(db, source)
        resume_scan(db, run_id)
    return source, run_id


def _register(tmp_path, run_id):
    path = tmp_path / "cadastro.yaml"
    path.write_text(
        f"""
clientes:
  - {{id: alfa, codigo: '00041', tipo: PJ, nome: EMPRESA ALFA, status: ativo}}
  - {{id: beta, codigo: '00042', tipo: MEI, nome: EMPRESA BETA, status: ativo}}
funcionarios:
  - {{id: pessoa-alfa, cliente: alfa, matricula: '001', nome: PESSOA A}}
  - {{id: pessoa-beta, cliente: beta, matricula: '001', nome: PESSOA B}}
vinculos:
  - {{inventario: {run_id}, prefixo: '00041 - ALFA', cliente: alfa, evidencia: conferido}}
  - {{inventario: {run_id}, prefixo: '00042 - BETA', cliente: beta, evidencia: conferido}}
  - {{inventario: {run_id}, prefixo: 'Ambíguo', cliente: alfa, evidencia: legado A}}
  - {{inventario: {run_id}, prefixo: 'Ambíguo', cliente: beta, evidencia: legado B}}
  - {{inventario: {run_id}, prefixo: '00042 - BETA/PESSOAL/001 - PESSOA B', cliente: beta,
      funcionario: pessoa-beta, evidencia: conferido}}
""",
        encoding="utf-8",
    )
    return path


def test_persists_rule_revision_and_never_guesses_client(tmp_path):
    _, run_id = _scan(
        tmp_path,
        {
            "00041 - ALFA/FISCAL/01-2026 - DAS - PAGO.PDF": b"a",
            "00042 - BETA/PESSOAL/001 - PESSOA B/2026-01 - E SOCIAL.pdf": b"b",
            "00041 - PARECIDO/FISCAL/2026-01 - DAS.pdf": b"c",
            "Ambíguo/FISCAL/01-2026 - DAS.pdf": b"d",
            "00041 - ALFA/FISCAL/00042 - DAS 01-2026.pdf": b"e",
        },
    )
    register = _register(tmp_path, run_id)
    first = _command(tmp_path, "classificar", run_id, "--cadastro", register)
    assert (
        _command(tmp_path, "classificar", run_id, "--cadastro", register)[
            "classificacao_id"
        ]
        == first["classificacao_id"]
    )
    one = _command(tmp_path, "sugestoes", first["classificacao_id"], "--limite", 1)
    assert one["proximo_cursor"]
    page = _command(
        tmp_path,
        "sugestoes",
        first["classificacao_id"],
        "--apos",
        one["proximo_cursor"],
    )
    rows = {row["origem"]: row for row in one["itens"] + page["itens"]}
    confirmed = rows["00041 - ALFA/FISCAL/01-2026 - DAS - PAGO.PDF"]
    assert confirmed["codigo_cliente"] == "00041"
    assert confirmed["destino"].endswith("/2026/2026-01/2026-01 - DAS - PAGO.PDF")
    assert confirmed["confianca"] >= 95
    employee = rows["00042 - BETA/PESSOAL/001 - PESSOA B/2026-01 - E SOCIAL.pdf"]
    assert employee["funcionario"] == "pessoa-beta"
    assert employee["categoria"] == "pessoal.esocial"
    for path in (
        "Ambíguo/FISCAL/01-2026 - DAS.pdf",
        "00041 - PARECIDO/FISCAL/2026-01 - DAS.pdf",
        "00041 - ALFA/FISCAL/00042 - DAS 01-2026.pdf",
    ):
        assert rows[path]["cliente"] is None
        assert rows[path]["destino"] is None
    register.write_text(
        register.read_text(encoding="utf-8").replace(
            "EMPRESA ALFA", "EMPRESA ALFA NOVA"
        ),
        encoding="utf-8",
    )
    second = _command(tmp_path, "classificar", run_id, "--cadastro", register)
    assert second["revisao"] != first["revisao"]
    assert (
        _command(tmp_path, "sugestoes", first["classificacao_id"])["revisao"]
        == first["revisao"]
    )


def test_competencias_e_conflitos(tmp_path):
    _, run_id = _scan(
        tmp_path,
        {
            "00041 - ALFA/PESSOAL/13-2026 - E SOCIAL.pdf": b"a",
            "00041 - ALFA/PESSOAL/13-2026 - DECIMO TERCEIRO - 2A PARCELA - RETIFICADO.Pdf": b"b",
            "00041 - ALFA/FISCAL/2026-03/2026-02 - DAS.pdf": b"c",
            "00041 - ALFA/FISCAL/2025-02-29 - DAS.pdf": b"d",
            "00041 - ALFA/FISCAL/29-02-2024 - DAS - SEM MOVIMENTO.pdf": b"e",
            "00041 - ALFA/DCTF WEB 2026-01.pdf": b"f",
            "00041 - ALFA/FISCAL/2026 - DEFIS.pdf": b"g",
            "00041 - ALFA/PESSOAL/2026-01 - DCTF WEB.pdf": b"h",
        },
    )
    reg = _register(tmp_path, run_id)
    run = _command(tmp_path, "classificar", run_id, "--cadastro", reg)
    rows = {
        Path(row["origem"]).name: row
        for row in _command(tmp_path, "sugestoes", run["classificacao_id"])["itens"]
    }
    for name in (
        "13-2026 - E SOCIAL.pdf",
        "2026-02 - DAS.pdf",
        "2025-02-29 - DAS.pdf",
        "DCTF WEB 2026-01.pdf",
    ):
        assert rows[name]["destino"] is None
        assert rows[name]["estado"] != "alta"
    payroll = rows["13-2026 - DECIMO TERCEIRO - 2A PARCELA - RETIFICADO.Pdf"]
    assert (payroll["exercicio"], payroll["competencia"], payroll["parcela"]) == (
        2026,
        None,
        "segunda",
    )
    assert payroll["destino"].endswith(
        "/2026/SEGUNDA PARCELA/2026 - DECIMO TERCEIRO - 2A PARCELA - RETIFICADO.Pdf"
    )
    assert rows["29-02-2024 - DAS - SEM MOVIMENTO.pdf"]["destino"].endswith(
        "2024-02-29 - DAS - SEM MOVIMENTO.pdf"
    )
    assert rows["2026 - DEFIS.pdf"]["exercicio"] == 2026
    assert rows["2026-01 - DCTF WEB.pdf"]["departamento"] == "pessoal"


@pytest.mark.parametrize(
    "fragmento",
    [
        "clientes: []\nclientes: []\n",
        "clientes: [{id: a, codigo: 00041, tipo: PJ, nome: ALFA, status: ativo}]\n",
        "clientes: !!python/object:segredo {}\n",
        "clientes: &base [*base]\n",
        (
            "clientes: [{id: a, codigo: '00041', tipo: PJ, nome: ALFA, status: ativo}]\n"
            "vinculos: [{inventario: 1, prefixo: 'Credenciais/segredo', cliente: a, evidencia: teste}]\n"
        ),
    ],
)
def test_rejects_invalid_yaml_without_echoing_values(tmp_path, fragmento):
    _, run_id = _scan(tmp_path, {})
    register = tmp_path / "cadastro.yaml"
    register.write_text(fragmento, encoding="utf-8")
    error = _command(
        tmp_path, "classificar", run_id, "--cadastro", register, success=False
    )
    assert "YAML" in error
    assert "segredo" not in error


def test_duplicate_evidence_budget_and_changes(tmp_path):
    source, run_id = _scan(
        tmp_path,
        {
            "00041 - ALFA/FISCAL/A/2026-01 - DAS.pdf": b"iguais",
            "00042 - BETA/FISCAL/2026-01 - DAS.pdf": b"iguais",
            "00041 - ALFA/FISCAL/B/2026-01 - DAS.pdf": b"outros",
            "00041 - ALFA/FISCAL/A/2026-01 - DAS - RETIFICADO.pdf": b"diverge",
            "00041 - ALFA/FISCAL/A/desktop.ini": b"residuo",
            "00041 - ALFA/FISCAL/B/atalho.gdoc": b"iguais",
            "00041 - ALFA/FISCAL/A/chave.pem": b"iguais",
        },
    )
    register = _register(tmp_path, run_id)
    run = _command(tmp_path, "classificar", run_id, "--cadastro", register)
    classification_id = run["classificacao_id"]
    original = {
        str(path.relative_to(source)): (path.read_bytes(), path.stat().st_mtime_ns)
        for path in source.rglob("*")
        if path.is_file()
    }
    metadata = _command(tmp_path, "duplicidades", classification_id)
    assert metadata["leitura"]["bytes"] == 0
    assert metadata["grupos"]["exata"] == []
    assert metadata["grupos"]["versoes"]
    assert metadata["grupos"]["residuos"]
    small = _command(
        tmp_path,
        "duplicidades",
        classification_id,
        "--calcular-hash",
        "--limite-bytes",
        5,
    )
    assert small["leitura"]["bytes"] == 0
    assert small["grupos"]["exata"] == []
    duplicates = _command(
        tmp_path,
        "duplicidades",
        classification_id,
        "--calcular-hash",
        "--limite-bytes",
        100,
    )
    assert duplicates["leitura"]["bytes"] == 32
    assert duplicates["grupos"]["exata"][0]["entre_clientes"] is True
    assert len(duplicates["grupos"]["exata"][0]["itens"]) == 2
    assert duplicates["grupos"]["homonimos_divergentes"]
    current = {
        str(path.relative_to(source)): (path.read_bytes(), path.stat().st_mtime_ns)
        for path in source.rglob("*")
        if path.is_file()
    }
    assert current == original
    replaced = source / "00042 - BETA/FISCAL/2026-01 - DAS.pdf"
    replaced.write_bytes(b"mudado")
    assert not _command(tmp_path, "duplicidades", classification_id)["grupos"]["exata"]


def test_rejects_conflicting_identity_but_keeps_bound_labels_out_of_document_rules(
    tmp_path,
):
    _, run_id = _scan(
        tmp_path,
        {
            "Inativos/2026 - Alvorada/FISCAL/2024-01 - DAS.pdf": b"a",
            "2026 - Folha/FISCAL/2024-02 - DAS.pdf": b"b",
            "2026 - Folha/EMPRESA BETA/FISCAL/2024-02 - DAS.pdf": b"c",
            "2026 - Folha/FUNCIONÁRIOS/001 - Pessoa A/2024-02 - E SOCIAL.pdf": b"d",
        },
    )
    register = tmp_path / "cadastro.yaml"
    register.write_text(
        f"""
clientes:
  - {{id: alfa, codigo: '2026', tipo: PJ, nome: EMPRESA ALFA, status: ativo}}
  - {{id: beta, codigo: '003', tipo: PJ, nome: EMPRESA BETA, status: ativo}}
vinculos:
  - {{inventario: {run_id}, prefixo: 'Inativos/2026 - Alvorada', cliente: alfa, evidencia: conferido}}
  - {{inventario: {run_id}, prefixo: '2026 - Folha', cliente: alfa, evidencia: legado}}
""",
        encoding="utf-8",
    )
    run = _command(tmp_path, "classificar", run_id, "--cadastro", register)
    rows = {
        row["origem"]: row
        for row in _command(tmp_path, "sugestoes", run["classificacao_id"])["itens"]
    }
    assert rows["2026 - Folha/FISCAL/2024-02 - DAS.pdf"]["destino"].endswith(
        "2024-02 - DAS.pdf"
    )
    assert rows["2026 - Folha/EMPRESA BETA/FISCAL/2024-02 - DAS.pdf"]["cliente"] is None
    assert rows["Inativos/2026 - Alvorada/FISCAL/2024-01 - DAS.pdf"]["destino"] is None
    assert (
        rows["2026 - Folha/FUNCIONÁRIOS/001 - Pessoa A/2024-02 - E SOCIAL.pdf"][
            "destino"
        ]
        is None
    )


def test_hash_with_small_file_budget_can_continue_after_an_unavailable_candidate(
    tmp_path,
):
    source, run_id = _scan(
        tmp_path, {"a.txt": b"iguais", "b.txt": b"iguais", "c.txt": b"iguais"}
    )
    (source / "a.txt").unlink()
    run = _command(tmp_path, "classificar", run_id)
    run_id = run["classificacao_id"]
    first = _command(
        tmp_path, "duplicidades", run_id, "--calcular-hash", "--limite-arquivos", 1
    )
    assert first["leitura"]["calculados"] == 1
    assert first["grupos"]["exata"] == []
    second = _command(
        tmp_path, "duplicidades", run_id, "--calcular-hash", "--limite-arquivos", 1
    )
    assert second["leitura"]["calculados"] == 1
    assert len(second["grupos"]["exata"]) == 1


def test_profiles_and_numbered_departments(tmp_path):
    _, inventory = _scan(
        tmp_path,
        {
            "ALFA/04 - DPTO PESSOAL/Março-2025 - DCTF WEB.pdf": b"x",
            "DOMESTICO/2025-04 - DAE.pdf": b"x",
            "MEI/2025-04 - DAS MEI.pdf": b"x",
            "PF/2025 - RECIBO DE IRPF.pdf": b"x",
            "RURAL/2025 - ITR.pdf": b"x",
            "AVULSO/PARECER.pdf": b"x",
            "Modelos e Formulários/Checklist.docx": b"x",
        },
    )
    register_path = tmp_path / "cadastro.yaml"
    profiles = ["PJ", "DOMESTICO", "MEI", "PF", "RURAL", "AVULSO"]
    clients = [
        {
            "id": profile.lower(),
            "codigo": f"{i:05}",
            "tipo": profile,
            "nome": f"EXEMPLO {profile}",
            "status": "ativo",
        }
        for i, profile in enumerate(profiles, 4)
    ]
    bindings = [
        {
            "inventario": inventory,
            "prefixo": "ALFA" if profile == "PJ" else profile,
            "cliente": profile.lower(),
            "evidencia": "registro",
        }
        for profile in profiles
    ]
    register_path.write_text(
        json.dumps({"clientes": clients, "vinculos": bindings}), encoding="utf-8"
    )
    run = _command(tmp_path, "classificar", inventory, "--cadastro", register_path)
    rows = {
        Path(row["origem"]).name: row
        for row in _command(tmp_path, "sugestoes", run["classificacao_id"])["itens"]
    }
    assert rows["Março-2025 - DCTF WEB.pdf"]["departamento"] == "pessoal"
    assert rows["Março-2025 - DCTF WEB.pdf"]["competencia"] == "2025-03"
    for name, category in {
        "2025-04 - DAE.pdf": "pessoal.dae",
        "2025-04 - DAS MEI.pdf": "fiscal.das-mei",
        "2025 - RECIBO DE IRPF.pdf": "fiscal.recibo-irpf",
        "2025 - ITR.pdf": "fiscal.itr",
        "PARECER.pdf": "consultoria.pareceres",
        "Checklist.docx": "modelos",
    }.items():
        assert rows[name]["categoria"] == category
        assert rows[name]["destino"]


def test_existing_catalog_migrates_without_losing_observations(tmp_path):
    directory = tmp_path / "catalogo"
    create_private_directory(directory, current_user_sid())
    sql = (
        files("reorganizator")
        .joinpath("migrations/001_inventory.sql")
        .read_text(encoding="utf-8")
    )
    database = sqlite3.connect(directory / "catalog.sqlite3")
    try:
        database.executescript(sql)
        database.executescript("""
            PRAGMA application_id = 1380995663;
            PRAGMA user_version = 1;
            INSERT INTO scan_runs (id, source, kind, status, policy_version)
                VALUES (20, 'X:', 'mapa_txt', 'completo', 1);
            INSERT INTO items (run_id, path, parent, name, depth, kind, availability)
                VALUES (20, 'Modelos e Formulários', '', 'Modelos e Formulários', 1, 'diretorio', 'somente_mapa');
        """)
    finally:
        database.close()
    result = _command(tmp_path, "classificar", 20)
    rows = _command(tmp_path, "sugestoes", result["classificacao_id"])["itens"]
    assert [(item["origem"], item["disponibilidade"]) for item in rows] == [
        ("Modelos e Formulários", "somente_mapa"),
    ]
    with open_catalog(directory) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 12
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert (
            db.execute("SELECT fingerprint FROM items WHERE run_id = 20").fetchone()[0]
            is None
        )


def test_no_content_reads_without_authorization_and_hard_links_are_ineligible(
    tmp_path, monkeypatch
):
    root = tmp_path / "origem"
    root.mkdir()
    original = root / "original.txt"
    original.write_bytes(b"igual")
    (root / "outra.txt").write_bytes(b"igual")
    (root / "vinculo.txt").hardlink_to(original)
    (root / "nativo.gdoc").write_bytes(b"igual")
    (root / "atual.pem").write_bytes(b"igual")

    def unexpected_read(*args):
        pytest.fail("A varredura ou triagem abriu conteúdo sem autorização.")

    monkeypatch.setattr(win32file, "ReadFile", unexpected_read)
    with open_catalog(tmp_path / "catalogo") as db:
        run_id = start_scan(db, root)
        resume_scan(db, run_id)
        result = classify_inventory(db, run_id, load_revision())
        report = duplicate_report(db, result["classificacao_id"])
        assert report["leitura"]["bytes"] == 0
        assert report["grupos"]["exata"] == []
        explicit = duplicate_report(db, result["classificacao_id"], calculate=True)
        assert explicit["leitura"]["arquivos_tentados"] == 0
        assert explicit["grupos"]["exata"] == []


@pytest.mark.parametrize("parent", ["DAS 2025-11", "2026/02", "2026/Fevereiro"])
def test_path_with_obligation_or_nested_month_can_contradict_file_period(
    tmp_path, parent
):
    path = f"00041 - ALFA/FISCAL/{parent}/2026-01 - DAS.pdf"
    _, inventory = _scan(tmp_path, {path: b"x"})
    register = _register(tmp_path, inventory)
    run = _command(tmp_path, "classificar", inventory, "--cadastro", register)
    row = next(
        row
        for row in _command(tmp_path, "sugestoes", run["classificacao_id"])["itens"]
        if row["origem"] == path
    )
    assert row["destino"] is None
    assert "periodos_divergentes" in row["evidencias"]


@pytest.mark.parametrize(
    "employee_root,subfolder",
    [
        ("01 - PESSOA B", ""),
        ("01 - PESSOA A", "02 - PESSOA B/"),
    ],
)
def test_conflicting_employee_label_never_inherits_employee(
    tmp_path, employee_root, subfolder
):
    prefix = f"Alfa/PESSOAL/{employee_root}"
    path = f"{prefix}/{subfolder}2026-01 - FOLHA.pdf"
    _, inventory = _scan(tmp_path, {path: b"x"})
    register = tmp_path / "cadastro.yaml"
    register.write_text(
        f"""
clientes:
  - {{id: alfa, codigo: '00041', tipo: PJ, nome: ALFA, status: ativo}}
funcionarios:
  - {{id: a, cliente: alfa, matricula: '01', nome: PESSOA A}}
  - {{id: b, cliente: alfa, matricula: '02', nome: PESSOA B}}
vinculos:
  - {{inventario: {inventory}, prefixo: 'Alfa', cliente: alfa, evidencia: teste}}
  - {{inventario: {inventory}, prefixo: '{prefix}', cliente: alfa, funcionario: a, evidencia: teste}}
""",
        encoding="utf-8",
    )
    run = _command(tmp_path, "classificar", inventory, "--cadastro", register)
    row = next(
        row
        for row in _command(tmp_path, "sugestoes", run["classificacao_id"])["itens"]
        if row["origem"] == path
    )
    assert row["cliente"] == "alfa"
    assert row["funcionario"] is None
    assert row["destino"] is None


def test_unconfirmed_document_name_and_inherited_markers_require_review(tmp_path):
    denied = (
        "00041 - ALFA/FISCAL/2026-01 - DAS - EMPRESA BETA.pdf",
        "00041 - ALFA/FISCAL/2026-01 - RELACAO DAS VENDAS.pdf",
        "00041 - ALFA/FISCAL/RECALCULADO/2026-01 - DAS.pdf",
    )
    _, inventory = _scan(tmp_path, {path: b"x" for path in denied})
    register = _register(tmp_path, inventory)
    run = _command(tmp_path, "classificar", inventory, "--cadastro", register)
    rows = {
        row["origem"]: row
        for row in _command(tmp_path, "sugestoes", run["classificacao_id"])["itens"]
    }
    for path in denied:
        assert rows[path]["destino"] is None
    assert rows[denied[0]]["cliente"] is None
    assert rows[denied[1]]["categoria"] is None
    assert rows[denied[2]]["marcadores"] == ["RECALCULADO"]


def test_document_families_never_join_different_employees(tmp_path):
    _, inventory = _scan(
        tmp_path,
        {
            "Alfa/PESSOAL/01 - PESSOA A/2026-01 - HOLERITE.pdf": b"iguais",
            "Alfa/PESSOAL/02 - PESSOA B/2026-01 - HOLERITE - RETIFICADO.pdf": b"iguais",
        },
    )
    register = tmp_path / "cadastro.yaml"
    register.write_text(
        f"""
clientes:
  - {{id: alfa, codigo: '00041', tipo: PJ, nome: ALFA, status: ativo}}
funcionarios:
  - {{id: a, cliente: alfa, matricula: '01', nome: PESSOA A}}
  - {{id: b, cliente: alfa, matricula: '02', nome: PESSOA B}}
vinculos:
  - {{inventario: {inventory}, prefixo: 'Alfa', cliente: alfa, evidencia: teste}}
  - {{inventario: {inventory}, prefixo: 'Alfa/PESSOAL/01 - PESSOA A', cliente: alfa, funcionario: a, evidencia: teste}}
  - {{inventario: {inventory}, prefixo: 'Alfa/PESSOAL/02 - PESSOA B', cliente: alfa, funcionario: b, evidencia: teste}}
""",
        encoding="utf-8",
    )
    run = _command(tmp_path, "classificar", inventory, "--cadastro", register)
    report = _command(
        tmp_path, "duplicidades", run["classificacao_id"], "--calcular-hash"
    )
    assert report["grupos"]["versoes"] == []
    assert len(report["grupos"]["exata"]) == 1


def test_custom_yaml_alias_changes_revision_without_changing_older_suggestions(
    tmp_path,
):
    path = "00041 - ALFA/FISCAL/01-2026 - MENSALIDADE TRIBUTARIA.pdf"
    _, inventory = _scan(tmp_path, {path: b"x"})
    register = _register(tmp_path, inventory)
    baseline = _command(tmp_path, "classificar", inventory, "--cadastro", register)
    directory = tmp_path / "regras"
    directory.mkdir()
    for config in files("reorganizator").joinpath("config").iterdir():
        text = config.read_text(encoding="utf-8")
        if config.name == "aliases.yaml":
            text += "  MENSALIDADE TRIBUTARIA: DAS\n"
        (directory / config.name).write_text(text, encoding="utf-8")
    changed = _command(
        tmp_path,
        "classificar",
        inventory,
        "--cadastro",
        register,
        "--regras",
        directory,
    )
    assert changed["revisao"] != baseline["revisao"]
    old = _command(tmp_path, "sugestoes", baseline["classificacao_id"])
    new = _command(tmp_path, "sugestoes", changed["classificacao_id"])
    assert next(row for row in old["itens"] if row["origem"] == path)["destino"] is None
    row = next(row for row in new["itens"] if row["origem"] == path)
    assert row["categoria"] == "fiscal.das"
    assert row["destino"].endswith("2026-01 - MENSALIDADE TRIBUTARIA.pdf")
