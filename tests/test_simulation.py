import csv
import json
import os
import subprocess

import pytest
import win32con
import win32file
from openpyxl import load_workbook
from test_classification import _command, _register, _scan

from reorganizator import __main__ as cli
from reorganizator.catalog import open_catalog
from reorganizator.exports import COLUMNS, _redact, neutralize
from reorganizator.planning import simulation
from reorganizator.windows import create_private_directory, current_user_sid

_FILES = {
    "00041 - ALFA/FISCAL/01-2026 - DAS - PAGO.PDF": b"aaaa",
    "00041 - ALFA/FISCAL/02-2026 - DAS.pdf": b"bb",
    "00041 - ALFA/FISCAL/03-2026 - DAS.pdf": b"c",
}


def _snapshot(root):
    state = {}
    for folder, directories, names in os.walk(root):
        for name in directories + names:
            path = os.path.join(folder, name)
            info = os.lstat(path)
            state[os.path.relpath(path, root)] = (
                info.st_size if name in names else None,
                info.st_mtime_ns,
                info.st_file_attributes,
            )
    return state


def _plan(tmp_path):
    source, run_id = _scan(tmp_path, _FILES)
    register = _register(tmp_path, run_id)
    classification = _command(tmp_path, "classificar", run_id, "--cadastro", register)
    return source, classification["classificacao_id"]


def _simulate(tmp_path, classification_id, *args):
    return _command(tmp_path, "simular", classification_id, *args)


def _operations(tmp_path, plan_id, *args):
    page = _command(tmp_path, "plano", plan_id, "--limite", 500, *args)
    return {item["origem"]: item for item in page["itens"]}


def _reasons(item, severity="bloqueios"):
    return {entry["motivo"] for entry in item[severity]}


def test_plan_lists_operations_without_touching_source_or_destination(tmp_path):
    source, classification_id = _plan(tmp_path)
    before = _snapshot(source)
    plan = _simulate(tmp_path, classification_id)
    assert plan["verificacao"] == "disco"
    assert plan["operacoes"] == {"total": 3, "liberadas": 3, "bloqueadas": 0}
    assert plan["bytes_conhecidos"] == 7
    assert plan["arquivos_sem_tamanho"] == 0
    assert plan["decisoes"]["pendente"] == 3
    # Oito pastas compartilhadas e três competências são dependências virtuais.
    assert plan["diretorios_virtuais"] == 11

    first_page = _command(tmp_path, "plano", plan["plano_id"], "--limite", 2)
    assert len(first_page["itens"]) == 2 and first_page["proximo_cursor"] == 2
    rest = _command(
        tmp_path, "plano", plan["plano_id"], "--apos", first_page["proximo_cursor"]
    )
    rows = first_page["itens"] + rest["itens"]
    assert [row["operacao"] for row in rows] == sorted(row["operacao"] for row in rows)
    item = next(row for row in rows if row["origem"].endswith("PAGO.PDF"))
    assert item["destino"].endswith("/2026/2026-01/2026-01 - DAS - PAGO.PDF")
    assert item["codigo_cliente"] == "00041"
    assert item["bytes"] == 4 and item["situacao"] == "liberada"
    assert item["dependencias"][0] == "01 - CLIENTES"
    assert item["evidencias"]

    _command(tmp_path, "revalidar", plan["plano_id"])
    _command(tmp_path, "aprovar", plan["plano_id"], "--todas")
    _command(tmp_path, "exportar", plan["plano_id"], "--tipo", "json")
    assert _snapshot(source) == before
    assert not (source / "01 - CLIENTES").exists()


def test_detects_collisions_reserved_names_and_long_paths(tmp_path):
    source, classification_id = _plan(tmp_path)
    plan = _simulate(tmp_path, classification_id)
    plan_id = plan["plano_id"]
    rows = _operations(tmp_path, plan_id)
    first = rows["00041 - ALFA/FISCAL/01-2026 - DAS - PAGO.PDF"]
    second = rows["00041 - ALFA/FISCAL/02-2026 - DAS.pdf"]
    third = rows["00041 - ALFA/FISCAL/03-2026 - DAS.pdf"]

    # Destinos que diferem apenas na caixa colidem em semântica Windows.
    _command(
        tmp_path,
        "ajustar",
        plan_id,
        second["operacao"],
        "--destino",
        first["destino"].lower(),
    )
    rows = _operations(tmp_path, plan_id)
    assert "destinos_sobrepostos" in _reasons(rows[first["origem"]])
    assert "destinos_sobrepostos" in _reasons(rows[second["origem"]])

    cases = {
        "FISCAL/CON.pdf": "nome_reservado_windows",
        "FISCAL/nul .txt": "nome_reservado_windows",
        "FISCAL/arquivo.pdf:fluxo": "fluxo_alternativo_ntfs",
        "FISCAL/pergunta?.pdf": "caractere_invalido",
        "../fora.pdf": "travessia_fora_da_raiz",
        "\\\\servidor\\pasta\\x.pdf": "caminho_absoluto_ou_dispositivo",
        "\\\\?\\C:\\x.pdf": "caminho_absoluto_ou_dispositivo",
        "C:\\x.pdf": "caminho_absoluto_ou_dispositivo",
        "FISCAL/" + "a" * 256 + ".pdf": "segmento_longo",
        "/".join(["PASTA LONGA"] * 25) + "/x.pdf": "caminho_longo",
        "00041 - alfa/fiscal/02-2026 - das.PDF": "mudanca_apenas_de_caixa",
        third["origem"]: "movimento_encadeado",
        first["destino"] + "/x.pdf": "ancestral_e_arquivo",
        "00041 - ALFA/FISCAL/01-2026 - DAS - PAGO.PDF/x.pdf": "ancestral_e_arquivo",
    }
    for target, reason in cases.items():
        result = _command(
            tmp_path, "ajustar", plan_id, second["operacao"], "--destino", target
        )
        item = result["itens"][0]
        assert item["operacao"] == second["operacao"]
        assert reason in _reasons(item), (target, item["bloqueios"])
        assert item["situacao"] == "bloqueada"
    assert not any(
        path.startswith(("01 - CLIENTES", "FISCAL", "PASTA LONGA"))
        for path in _snapshot(source)
    )

    error = _command(
        tmp_path,
        "ajustar",
        plan_id,
        second["operacao"],
        "--destino",
        "FISCAL/senhas/x.pdf",
        success=False,
    )
    assert "senhas" not in error


def test_existing_destination_and_reparse_point_block_the_operation(tmp_path):
    source, classification_id = _plan(tmp_path)
    target = _operations(tmp_path, _simulate(tmp_path, classification_id)["plano_id"])
    occupied = target["00041 - ALFA/FISCAL/02-2026 - DAS.pdf"]["destino"]
    pending = target["00041 - ALFA/FISCAL/01-2026 - DAS - PAGO.PDF"]["destino"]
    path = source.joinpath(*occupied.split("/"))
    path.parent.mkdir(parents=True)
    path.write_bytes(b"ocupado")

    rows = _operations(tmp_path, _simulate(tmp_path, classification_id)["plano_id"])
    assert _reasons(rows["00041 - ALFA/FISCAL/02-2026 - DAS.pdf"]) == {
        "destino_existente"
    }
    assert rows["00041 - ALFA/FISCAL/01-2026 - DAS - PAGO.PDF"]["dependencias"] == [
        pending.rpartition("/")[0]
    ]

    clients = source / "01 - CLIENTES"
    elsewhere = tmp_path / "outro"
    clients.rename(elsewhere)
    subprocess.run(
        ["cmd", "/d", "/c", "mklink", "/J", str(clients), str(elsewhere)],
        check=True,
        capture_output=True,
    )
    rows = _operations(tmp_path, _simulate(tmp_path, classification_id)["plano_id"])
    assert all("ponto_reanalise_no_caminho" in _reasons(item) for item in rows.values())


def test_changed_source_and_adjustment_invalidate_previous_approval(tmp_path):
    source, classification_id = _plan(tmp_path)
    plan_id = _simulate(tmp_path, classification_id)["plano_id"]
    preview = _command(tmp_path, "aprovar", plan_id, "--todas")
    assert preview["confirmacao_necessaria"] is True
    assert preview["elegiveis"] == 3 and preview["bytes_elegiveis"] == 7
    assert "aprovadas_agora" not in preview
    assert _command(tmp_path, "plano", plan_id)["decisoes"]["pendente"] == 3

    error = _command(
        tmp_path,
        "aprovar",
        plan_id,
        "--todas",
        "--confirmar",
        "0" * 16,
        success=False,
    )
    assert "revisão do plano mudou" in error
    approved = _command(
        tmp_path, "aprovar", plan_id, "--todas", "--confirmar", preview["revisao_plano"]
    )
    assert approved["aprovadas_agora"] == 3

    (source / "00041 - ALFA/FISCAL/02-2026 - DAS.pdf").write_bytes(b"alterado")
    (source / "00041 - ALFA/FISCAL/03-2026 - DAS.pdf").unlink()
    summary = _command(tmp_path, "revalidar", plan_id)
    assert summary["revisao_plano"] != preview["revisao_plano"]
    assert summary["decisoes"] == {
        "pendente": 0,
        "aprovada": 1,
        "rejeitada": 0,
        "revalidacao_pendente": 2,
    }
    rows = _operations(tmp_path, plan_id)
    changed = rows["00041 - ALFA/FISCAL/02-2026 - DAS.pdf"]
    assert _reasons(changed) == {"origem_alterada"}
    assert _reasons(rows["00041 - ALFA/FISCAL/03-2026 - DAS.pdf"]) == {"origem_ausente"}

    # Um lote não aprova operações bloqueadas, nem com o código atual.
    current = _command(tmp_path, "aprovar", plan_id, "--operacoes", changed["operacao"])
    assert current["impedidas"] == 1 and current["elegiveis"] == 0
    error = _command(
        tmp_path,
        "aprovar",
        plan_id,
        "--operacoes",
        changed["operacao"],
        "--confirmar",
        current["revisao_plano"],
        success=False,
    )
    assert "bloqueadas" in error

    kept = rows["00041 - ALFA/FISCAL/01-2026 - DAS - PAGO.PDF"]
    assert kept["decisao"] == "aprovada"
    _command(
        tmp_path,
        "ajustar",
        plan_id,
        kept["operacao"],
        "--destino",
        "REVISAO/2026-01 - DAS - PAGO.PDF",
    )
    rows = _operations(tmp_path, plan_id, "--situacao", "revalidacao_pendente")
    assert kept["origem"] in rows and rows[kept["origem"]]["ajustado"] is True

    rejected = _command(tmp_path, "rejeitar", plan_id, "--operacoes", kept["operacao"])
    assert rejected["rejeitadas_agora"] == 1
    with open_catalog(tmp_path / "catalogo") as db:
        actions = [
            row[0]
            for row in db.execute(
                "SELECT action FROM reviews WHERE plan_id = ? ORDER BY id", (plan_id,)
            )
        ]
    assert actions == ["aprovar"] * 3 + ["ajustar", "rejeitar"]


def test_directory_operations_with_planned_children_are_chained(tmp_path):
    _, classification_id = _plan(tmp_path)
    with open_catalog(tmp_path / "catalogo") as db:
        db.execute(
            "UPDATE suggestions SET target = 'NOVA/FISCAL', state = 'alta' "
            "WHERE classification_id = ? AND path = '00041 - ALFA/FISCAL'",
            (classification_id,),
        )
        plan = simulation.create_plan(
            db, classification_id, kinds=("arquivo", "diretorio")
        )
        rows = {
            row["origem"]: row
            for row in simulation.plan_page(db, plan["plano_id"], limit=50)["itens"]
        }
    folder = rows["00041 - ALFA/FISCAL"]
    assert folder["tipo"] == "diretorio" and folder["bytes"] is None
    assert "movimento_encadeado" in _reasons(folder)
    assert all(
        "movimento_encadeado" in _reasons(item)
        for path, item in rows.items()
        if path != folder["origem"]
    )


def test_map_plan_is_catalog_only_and_never_releasable(tmp_path):
    mapa = tmp_path / "mapa.txt"
    mapa.write_text(
        "Folder PATH listing\nVolume serial number is 0000-0000\nX:.\n"
        "+---00041 - ALFA\n|   \\---FISCAL\n\\---01 - CLIENTES\n",
        encoding="utf-8",
    )
    run_id = _command(tmp_path, "importar", mapa)["inventario_id"]
    register = _register(tmp_path, run_id)
    classification = _command(tmp_path, "classificar", run_id, "--cadastro", register)
    with open_catalog(tmp_path / "catalogo") as db:
        db.execute(
            "UPDATE suggestions SET target = '01 - CLIENTES', state = 'alta' "
            "WHERE classification_id = ? AND path = '00041 - ALFA/FISCAL'",
            (classification["classificacao_id"],),
        )
    plan = _simulate(
        tmp_path, classification["classificacao_id"], "--tipos", "diretorio"
    )
    assert plan["verificacao"] == "somente_catalogo"
    assert plan["raiz_destino"] == "X:\\"
    assert plan["operacoes"]["liberadas"] == 0
    (item,) = _operations(tmp_path, plan["plano_id"]).values()
    assert _reasons(item) == {"origem_nao_verificavel", "destino_existente"}


def test_exports_neutralize_formulas_and_never_overwrite(tmp_path):
    entries = {
        "+00041 - ALFA/FISCAL/01-2026 - DAS.pdf": b"aaaa",
        "+00041 - ALFA/FISCAL/02-2026 - DAS.pdf": b"bb",
    }
    source, run_id = _scan(tmp_path, entries)
    register = tmp_path / "cadastro.yaml"
    register.write_text(
        f"""
clientes:
  - {{id: alfa, codigo: '00041', tipo: PJ, nome: '-EMPRESA ALFA', status: ativo}}
vinculos:
  - {{inventario: {run_id}, prefixo: '+00041 - ALFA', cliente: alfa, evidencia: conferido}}
""",
        encoding="utf-8",
    )
    classification = _command(tmp_path, "classificar", run_id, "--cadastro", register)
    plan_id = _simulate(tmp_path, classification["classificacao_id"])["plano_id"]
    rows = _operations(tmp_path, plan_id)
    first = rows["+00041 - ALFA/FISCAL/01-2026 - DAS.pdf"]
    second = rows["+00041 - ALFA/FISCAL/02-2026 - DAS.pdf"]
    _command(tmp_path, "ajustar", plan_id, first["operacao"], "--destino", "=1+1/x.pdf")
    _command(
        tmp_path, "ajustar", plan_id, second["operacao"], "--destino", "@SOMA(A1)/y.pdf"
    )

    output = tmp_path / "exportacoes"
    create_private_directory(output, current_user_sid())
    results = {
        kind: _command(
            tmp_path,
            "exportar",
            plan_id,
            "--tipo",
            kind,
            "--saida",
            output / f"plano.{kind}",
        )
        for kind in ("csv", "json", "xlsx")
    }
    assert {result["operacoes"] for result in results.values()} == {2}
    default = _command(tmp_path, "exportar", plan_id, "--tipo", "csv")
    assert default["arquivo"].startswith(str(tmp_path / "catalogo" / "exportacoes"))

    with open(output / "plano.csv", encoding="utf-8-sig", newline="") as stream:
        table = list(csv.DictReader(stream))
    assert {row["origem"][:2] for row in table} == {"'+"}
    assert {row["destino"][:2] for row in table} == {"'=", "'@"}
    assert {row["codigo_cliente"] for row in table} == {"00041"}
    assert {row["bytes"] for row in table} == {"4", "2"}

    document = json.loads((output / "plano.json").read_text(encoding="utf-8"))
    assert document["plano"]["plano_id"] == plan_id
    assert {item["destino"] for item in document["operacoes"]} == {
        "=1+1/x.pdf",
        "@SOMA(A1)/y.pdf",
    }
    assert {item["codigo_cliente"] for item in document["operacoes"]} == {"00041"}

    workbook = load_workbook(output / "plano.xlsx")
    sheet = workbook["Operacoes"]
    header = [cell.value for cell in sheet[1]]
    cells = [cell for row in sheet.iter_rows(min_row=2) for cell in row]
    assert header == list(COLUMNS)
    assert not any(cell.data_type == "f" for cell in cells)
    destinations = {
        row[header.index("destino")].value for row in sheet.iter_rows(min_row=2)
    }
    assert destinations == {"'=1+1/x.pdf", "'@SOMA(A1)/y.pdf"}
    workbook.close()

    snapshot = (output / "plano.csv").read_bytes()
    error = _command(
        tmp_path,
        "exportar",
        plan_id,
        "--tipo",
        "csv",
        "--saida",
        output / "plano.csv",
        success=False,
    )
    assert "não foi substituído" in error
    assert (output / "plano.csv").read_bytes() == snapshot
    assert not list(output.glob(".*.parcial"))

    for target, message in (
        (source / "plano.csv", "fora das raízes"),
        (output / "plano.txt", "extensão"),
    ):
        error = _command(
            tmp_path,
            "exportar",
            plan_id,
            "--tipo",
            "csv",
            "--saida",
            target,
            success=False,
        )
        assert message in error
    assert not (source / "plano.csv").exists()


def test_export_helpers_redact_protected_names_and_neutralize_prefixes():
    assert _redact("CLIENTES/senhas/arquivo.pdf") == "CLIENTES/[protegido]/arquivo.pdf"
    assert _redact("CLIENTES/certificado.pfx") == "CLIENTES/[protegido]"
    assert _redact("CLIENTES/arquivo.pdf") == "CLIENTES/arquivo.pdf"
    for value in ("=1", "+1", "-1", "@1", "\t1", "\r1"):
        assert neutralize(value) == "'" + value
    assert neutralize("00041") == "00041" and neutralize(7) == 7


def test_cli_constants_match_the_planning_module():
    assert cli.STATES == simulation.STATES
    assert cli.KINDS == simulation.KINDS
    assert cli.SITUATIONS == simulation.SITUATIONS


@pytest.mark.parametrize(
    ("argumentos", "mensagem"),
    [
        (("plano", 99), "ID de plano inexistente"),
        (("simular", 99), "ID de classificação inexistente"),
    ],
)
def test_cli_rejects_unknown_ids(tmp_path, argumentos, mensagem):
    assert mensagem in _command(tmp_path, *argumentos, success=False)


_WRITE_ACCESS = (
    win32con.GENERIC_WRITE
    | win32con.GENERIC_ALL
    | 0x0002  # FILE_WRITE_DATA / FILE_ADD_FILE
    | 0x0004  # FILE_APPEND_DATA / FILE_ADD_SUBDIRECTORY
    | 0x0100  # FILE_WRITE_ATTRIBUTES
    | 0x00010000  # DELETE
    | 0x00040000  # WRITE_DAC
    | 0x00080000  # WRITE_OWNER
)


def test_simulation_flow_never_requests_write_or_content_access(tmp_path, monkeypatch):
    source, classification_id = _plan(tmp_path)
    before = _snapshot(source)
    original = win32file.CreateFile
    opened = []

    def metadata_only(path, access, share, security, disposition, *rest):
        opened.append(path)
        if access & _WRITE_ACCESS or disposition != win32con.OPEN_EXISTING:
            pytest.fail("A simulação pediu acesso de escrita ao sistema de arquivos.")
        # FILE_LIST_DIRECTORY usa o mesmo bit de FILE_READ_DATA: só pastas valem.
        if access & 0x0001:
            assert os.path.isdir(path), "A simulação abriu conteúdo de arquivo."
        return original(path, access, share, security, disposition, *rest)

    def forbidden(*args, **kwargs):
        pytest.fail(
            "A simulação tentou alterar ou ler o conteúdo do sistema de arquivos."
        )

    with open_catalog(tmp_path / "catalogo") as db:
        monkeypatch.setattr(win32file, "CreateFile", metadata_only)
        for module, names in (
            (
                win32file,
                ("CreateDirectory", "MoveFile", "MoveFileEx", "DeleteFile", "ReadFile"),
            ),
            (
                os,
                ("mkdir", "makedirs", "rename", "replace", "remove", "unlink", "rmdir"),
            ),
        ):
            for name in names:
                monkeypatch.setattr(module, name, forbidden)

        plan_id = simulation.create_plan(db, classification_id)["plano_id"]
        simulation.revalidate(db, plan_id)
        first = simulation.plan_page(db, plan_id, limit=1)["itens"][0]
        simulation.adjust(
            db, plan_id, first["operacao"], "REVISAO/x.pdf", operator="teste"
        )
        preview = simulation.approve(db, plan_id, operator="teste")
        result = simulation.approve(
            db, plan_id, confirm=preview["revisao_plano"], operator="teste"
        )
        assert result["aprovadas_agora"] == 3
        simulation.reject(db, plan_id, [first["operacao"]], operator="teste")
        monkeypatch.undo()
    # Origens, pastas da raiz e ancestrais do destino foram conferidos no disco.
    assert len(opened) > 20
    assert _snapshot(source) == before
