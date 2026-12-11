"""Conferência de transferência (SPEC §8.8, EXE-06).

Árvores fictícias em ``tmp_path``. A conferência é somente leitura: os testes
fotografam origem e destino antes e depois. A integração com
``origem_ja_transferida`` manda um arquivo fictício à Lixeira real, e o fixture
``bin_entries`` de ``test_deletions`` apaga a entrada ao final.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from test_deletions import FILES as PLAN_FILES
from test_deletions import _approve, _deletions, bin_entries  # noqa: F401
from test_deletions import _prepare as prepare_plan

from reorganizator import execution, roots, transfer
from reorganizator.catalog import open_catalog
from reorganizator.exports import export_transfer_check
from reorganizator.inventory import resume_scan, start_scan
from reorganizator.planning import deletions, simulation

SOURCE = {
    "a/igual.pdf": b"igual",
    "a/faltando.pdf": b"zzzz",
    "a/renomeado.pdf": b"conteudo renomeado",
    "a/mesmo nome.pdf": b"original",
    "a/tamanho.pdf": b"curto",
    "b/sub/fundo.txt": b"fundo",
}
DESTINATION = {
    "a/igual.pdf": b"igual",
    "outra pasta/novo nome.pdf": b"conteudo renomeado",
    # Mesmo nome e mesmo tamanho, conteúdo diferente: nunca "presente igual".
    "a/mesmo nome.pdf": b"alterado",
    "a/tamanho.pdf": b"bem mais longo",
    # Mesmo tamanho do arquivo que faltou, conteúdo diferente.
    "solto.bin": b"yyyy",
    "b/sub/fundo.txt": b"fundo",
}


@pytest.fixture(autouse=True)
def no_drive_client(monkeypatch):
    monkeypatch.setattr(roots, "drive_mirrors", lambda config_directory=None: [])


def _write(root, files):
    for path, body in files.items():
        item = root / path
        item.parent.mkdir(parents=True, exist_ok=True)
        item.write_bytes(body)


def _scan(db, root):
    run_id = start_scan(db, root)
    resume_scan(db, run_id)
    return run_id


# O Windows marca a pasta vazia ainda não listada com 0x10000000 e limpa a
# marca na primeira enumeração, inclusive a do os.walk desta fotografia. Não é
# um atributo gravável nem efeito de escrita.
_UNLISTED = 0x10000000


def _snapshot(root):
    """Nomes, conteúdo, tamanho, data de modificação e atributos (INV-02)."""
    found = {}
    for folder, directories, names in os.walk(root):
        for name in directories + names:
            path = Path(folder) / name
            info = path.stat()
            found[str(path.relative_to(root))] = (
                path.read_bytes() if path.is_file() else None,
                info.st_size if path.is_file() else None,
                info.st_mtime_ns,
                info.st_file_attributes & ~_UNLISTED,
            )
    return found


def _items(db, check_id, result=None):
    return {
        (row["origem"], row["destino"]): row
        for row in transfer.item_rows(db, check_id, limit=500, result=result)
    }


def _by_source(db, check_id):
    return {
        row["origem"]: row
        for row in transfer.item_rows(db, check_id, limit=500)
        if row["origem"] is not None
    }


def _folders(tmp_path):
    source, destination = tmp_path / "origem", tmp_path / "copia"
    _write(source, SOURCE)
    (source / "vazia").mkdir()
    _write(destination, DESTINATION)
    return source, destination


def test_folders_report_missing_renamed_different_and_extra_items(tmp_path):
    source, destination = _folders(tmp_path)
    before = (_snapshot(source), _snapshot(destination))
    with open_catalog(tmp_path / "catalogo") as db:
        summary = transfer.check_folders(db, source, destination)
        check_id = summary["conferencia_id"]
        found = _by_source(db, check_id)

        assert (found["a/igual.pdf"]["resultado"], found["a/igual.pdf"]["motivo"]) == (
            "presente_igual",
            "sha256",
        )
        renamed = found["a/renomeado.pdf"]
        assert (renamed["resultado"], renamed["motivo"]) == (
            "presente_igual",
            "sha256_em_outro_caminho",
        )
        assert renamed["destino"] == "outra pasta/novo nome.pdf"
        assert renamed["sha256"] is not None
        assert (
            found["a/mesmo nome.pdf"]["resultado"],
            found["a/mesmo nome.pdf"]["motivo"],
        ) == (
            "presente_diferente",
            "sha256_diferente",
        )
        assert found["a/tamanho.pdf"]["motivo"] == "tamanho_diferente"
        missing = found["a/faltando.pdf"]
        assert (missing["resultado"], missing["motivo"]) == (
            "ausente_no_destino",
            "sem_copia_com_o_mesmo_conteudo",
        )
        assert found["vazia"]["resultado"] == "ausente_no_destino"
        assert found["vazia"]["tipo"] == "diretorio"
        # Pastas com conteúdo são conferidas pelos arquivos.
        assert "a" not in found and "b/sub" not in found
        extra = _items(db, check_id, "so_no_destino")
        assert {destination for _, destination in extra} == {"solto.bin"}

        assert summary["conclusao"] == "completa"
        assert summary["pendencias"] == []
        assert summary["problemas"] == 4
        results = summary["resultados"]
        assert results["presente_igual"]["itens"] == 3
        assert results["presente_diferente"]["itens"] == 2
        assert results["ausente_no_destino"]["itens"] == 2
        assert results["ausente_no_destino"]["bytes"] == 4
        assert results["nao_conferido"]["itens"] == 0
        assert summary["leitura"]["arquivos_lidos"] > 0
    assert (_snapshot(source), _snapshot(destination)) == before


def test_without_reading_budget_nothing_is_reported_equal(tmp_path):
    source, destination = _folders(tmp_path)
    with open_catalog(tmp_path / "catalogo") as db:
        summary = transfer.check_folders(db, source, destination, file_limit=0)
        found = _by_source(db, summary["conferencia_id"])
        assert summary["resultados"]["presente_igual"]["itens"] == 0
        assert found["a/igual.pdf"]["resultado"] == "nao_conferido"
        assert found["a/igual.pdf"]["motivo"] == "fora_do_limite"
        # Tamanho diferente não precisa de hash. Ausência sem candidato também não.
        assert found["a/tamanho.pdf"]["resultado"] == "presente_diferente"
        assert summary["conclusao"] == "incompleta"
        assert summary["pendencias"] == ["itens_nao_conferidos"]

        # Uma conferência completa guarda o hash. Outra varredura dos mesmos
        # arquivos, sem alteração, reaproveita o hash pela impressão digital.
        transfer.check_folders(db, source, destination)
        again = transfer.check_folders(db, source, destination, file_limit=0)
        assert again["resultados"]["presente_igual"]["itens"] == 3
        assert again["leitura"]["arquivos_lidos"] == 0
        assert again["leitura"]["reaproveitados"] > 0


def test_destination_changed_after_the_scan_is_not_reported_equal(tmp_path):
    source, destination = _folders(tmp_path)
    with open_catalog(tmp_path / "catalogo") as db:
        source_run = _scan(db, source)
        destination_run = _scan(db, destination)
        # Mesmo tamanho, conteúdo diferente, depois da varredura do destino.
        (destination / "a" / "igual.pdf").write_bytes(b"IGUAL")
        summary = transfer.compare_folders(db, source_run, destination_run)
        item = _by_source(db, summary["conferencia_id"])["a/igual.pdf"]
        assert (item["resultado"], item["motivo"]) == (
            "nao_conferido",
            "alterado_ou_inacessivel",
        )
        assert summary["conclusao"] == "incompleta"


def test_folders_cannot_overlap(tmp_path):
    source, _ = _folders(tmp_path)
    with open_catalog(tmp_path / "catalogo") as db:
        with pytest.raises(ValueError, match="uma dentro da outra"):
            transfer.check_folders(db, source, source / "a")
        run_id = _scan(db, source)
        with pytest.raises(ValueError, match="diferentes"):
            transfer.compare_folders(db, run_id, run_id)


def test_batch_check_confirms_moves_and_reports_what_stayed(tmp_path):
    with open_catalog(tmp_path / "catalogo") as db:
        source, plan_id = prepare_plan(db, tmp_path)
        shown = execution.preview(db, plan_id)
        result = execution.execute(
            db, plan_id, confirm=shown["confirmacao"], operator="ana"
        )
        assert result["estado"] == "concluida"
        execution_id = result["execucao"]
        moves = {
            row["source"]: row["target"]
            for row in db.execute(
                "SELECT source, target FROM operations WHERE plan_id = ?", (plan_id,)
            )
        }
        created = db.execute(
            """
            SELECT count(*) FROM journal
            WHERE execution_id = ? AND kind = 'criar_pasta' AND action = 'executar'
            """,
            (execution_id,),
        ).fetchone()[0]

        # Uma varredura anterior à última escrita não serve.
        stale = db.execute(
            "SELECT inventory_id FROM plans WHERE id = ?", (plan_id,)
        ).fetchone()[0]
        with pytest.raises(ValueError, match="antes da última escrita"):
            transfer.compare_execution(db, execution_id, stale)

        before = _snapshot(source)
        summary = transfer.check_execution(db, execution_id)
        assert _snapshot(source) == before
        check_id = summary["conferencia_id"]
        found = _by_source(db, check_id)
        for origin, target in moves.items():
            row = found[origin]
            assert (row["resultado"], row["motivo"]) == ("presente_igual", "identidade")
            assert row["destino"] == target
        folders = _items(db, check_id)
        assert (
            sum(
                1
                for (origin, _), row in folders.items()
                if origin is None and row["motivo"] == "pasta_criada"
            )
            == created
        )
        # O que não tinha operação e ficou nas pastas de onde o lote tirou itens.
        stayed = {
            path: row["motivo"]
            for path, row in found.items()
            if row["resultado"] == "ficou_para_tras"
        }
        assert stayed
        assert set(stayed) <= set(PLAN_FILES) - set(moves)
        assert set(stayed.values()) == {"sem_operacao_no_plano"}
        assert summary["problemas"] == len(stayed)
        assert summary["conclusao"] == "completa"


def test_batch_check_reports_missing_and_changed_destinations(tmp_path):
    with open_catalog(tmp_path / "catalogo") as db:
        source, plan_id = prepare_plan(db, tmp_path)
        shown = execution.preview(db, plan_id)
        result = execution.execute(
            db, plan_id, confirm=shown["confirmacao"], operator="ana"
        )
        execution_id = result["execucao"]
        moves = dict(
            db.execute(
                "SELECT source, target FROM operations WHERE plan_id = ? ORDER BY id",
                (plan_id,),
            ).fetchall()
        )
        hashed = {
            row[0]
            for row in db.execute(
                "SELECT path FROM file_hashes WHERE inventory_id = ("
                "SELECT inventory_id FROM plans WHERE id = ?)",
                (plan_id,),
            )
        }
        changed = next(origin for origin in moves if origin in hashed)
        removed = next(origin for origin in moves if origin != changed)
        # O destino perde um arquivo e outro muda de conteúdo, mesmo tamanho.
        target = source / moves[changed]
        target.write_bytes(b"x" * len(PLAN_FILES[changed]))
        (source / moves[removed]).unlink()
        # Arquivo novo numa pasta de onde o lote tirou itens.
        extra = Path(changed).parent / "chegou depois.txt"
        (source / extra).write_bytes(b"novo")

        summary = transfer.check_execution(db, execution_id)
        found = _by_source(db, summary["conferencia_id"])
        assert (found[changed]["resultado"], found[changed]["motivo"]) == (
            "presente_diferente",
            "sha256_diferente",
        )
        assert found[removed]["resultado"] == "ausente_no_destino"
        assert found[extra.as_posix()]["resultado"] == "ficou_para_tras"
        assert found[extra.as_posix()]["motivo"] == "sem_operacao_no_plano"
        assert not any(
            row["resultado"] == "presente_igual"
            for path, row in found.items()
            if path in (changed, removed)
        )


# Pasta só com arquivos fora do plano, para a cópia manual.
OLD = "00041 - ALFA/ANTIGOS"
WITH_OLD = {**PLAN_FILES, f"{OLD}/velho.txt": b"velho"}
OLD_FILES = sorted(path for path in WITH_OLD if path.startswith(OLD + "/"))


def _manual_copy(db, tmp_path):
    source, plan_id = prepare_plan(db, tmp_path, WITH_OLD)
    planned = {
        row[0]
        for row in db.execute(
            "SELECT source FROM operations WHERE plan_id = ?", (plan_id,)
        )
    }
    assert not planned & set(OLD_FILES)
    copy = tmp_path / "copia manual"
    shutil.copytree(source / OLD, copy)
    summary = transfer.check_folders(db, source / OLD, copy)
    assert summary["problemas"] == 0 and summary["conclusao"] == "completa"
    return source, plan_id, copy, summary["conferencia_id"]


def test_transferred_source_goes_to_the_recycle_bin_after_approval(tmp_path):
    with open_catalog(tmp_path / "catalogo") as db:
        source, plan_id, copy, check_id = _manual_copy(db, tmp_path)
        with pytest.raises(ValueError, match="não está como presente igual"):
            deletions.from_transfer_check(
                db, plan_id, check_id, ["nada.txt"], operator="ana"
            )
        marked = deletions.from_transfer_check(db, plan_id, check_id, operator="ana")
        assert marked["sugeridas_agora"] == {"origem_ja_transferida": len(OLD_FILES)}
        found = _deletions(db, plan_id)
        for path in OLD_FILES:
            item = found[path]
            assert item["motivo"] == "origem_ja_transferida"
            assert item["origem_da_marcacao"] == "sugestao"
            assert item["situacao"] == "liberada", item["bloqueios"]
            assert item["decisao"] == "pendente"
            assert item["evidencias"]["conferencia"] == check_id
            assert item["evidencias"]["destino"] == str(copy / Path(path).name)
        # Repetir não duplica.
        again = deletions.from_transfer_check(db, plan_id, check_id, operator="ana")
        assert again["sugeridas_agora"] == {}
        assert again["ignoradas"] == {"ja_marcado": len(OLD_FILES)}

        # A cópia muda no destino: a exclusão fica bloqueada na revalidação.
        changed, kept = OLD_FILES
        target = copy / Path(changed).name
        body = target.read_bytes()
        target.write_bytes(b"!" * len(body))
        simulation.revalidate(db, plan_id)
        blocked = _deletions(db, plan_id)[changed]
        assert blocked["situacao"] == "bloqueada"
        assert {"motivo": "destino_alterado", "relacionado": str(target)} in blocked[
            "bloqueios"
        ]
        # Voltar o conteúdo não basta: a impressão digital é outra e só uma nova
        # conferência comprova o SHA-256.
        target.write_bytes(body)
        simulation.revalidate(db, plan_id)
        assert _deletions(db, plan_id)[changed]["situacao"] == "bloqueada"

        # A outra segue: aprovada à parte e enviada à Lixeira no lote.
        deletion_id = found[kept]["exclusao"]
        _approve(db, plan_id, [deletion_id])
        shown = execution.preview(db, plan_id, [], deletion_ids=[deletion_id])
        [item] = shown["lixeira"]["itens"]
        assert item["destino_conferido"] == str(copy / Path(kept).name)
        assert item["motivo"] == "origem_ja_transferida"
        result = execution.execute(
            db,
            plan_id,
            [],
            confirm=shown["confirmacao"],
            operator="ana",
            deletion_ids=[deletion_id],
        )
        assert result["problemas"] == []
        assert not (source / kept).exists()
        assert (copy / Path(kept).name).read_bytes() == WITH_OLD[kept]
        assert (source / changed).exists()


def test_executor_rechecks_the_transferred_copy_before_recycling(tmp_path):
    with open_catalog(tmp_path / "catalogo") as db:
        source, plan_id, copy, check_id = _manual_copy(db, tmp_path)
        path = OLD_FILES[0]
        deletions.from_transfer_check(db, plan_id, check_id, [path], operator="ana")
        deletion_id = _deletions(db, plan_id)[path]["exclusao"]
        _approve(db, plan_id, [deletion_id])
        shown = execution.preview(db, plan_id, [], deletion_ids=[deletion_id])
        target = copy / Path(path).name

        def change():
            # A cópia muda depois da prévia, antes do envio à Lixeira.
            target.write_bytes(b"#" * len(WITH_OLD[path]))

        result = execution.execute(
            db,
            plan_id,
            [],
            confirm=shown["confirmacao"],
            operator="ana",
            deletion_ids=[deletion_id],
            control=change,
        )
        assert (source / path).read_bytes() == WITH_OLD[path]
        assert [problem["motivo"] for problem in result["problemas"]] == [
            "destino_alterado"
        ]


def test_batch_check_does_not_back_a_deletion(tmp_path):
    with open_catalog(tmp_path / "catalogo") as db:
        _, plan_id = prepare_plan(db, tmp_path)
        shown = execution.preview(db, plan_id)
        result = execution.execute(
            db, plan_id, confirm=shown["confirmacao"], operator="ana"
        )
        check_id = transfer.check_execution(db, result["execucao"])["conferencia_id"]
        with pytest.raises(ValueError, match="entre duas pastas"):
            deletions.from_transfer_check(db, plan_id, check_id, operator="ana")


def test_cli_checks_folders_and_exports(tmp_path):
    source, destination = _folders(tmp_path)
    catalog = tmp_path / "catalogo"
    command = [sys.executable, "-m", "reorganizator", "--catalogo", str(catalog)]
    cwd = Path(__file__).resolve().parents[1] / "src"
    result = subprocess.run(
        [*command, "conferencia", "pastas", str(source), str(destination)],
        capture_output=True,
        cwd=cwd,
        check=False,
    )
    # Código 1: a conferência acusou itens ausentes e diferentes.
    assert result.returncode == 1, result.stderr.decode("utf-8", "replace")
    report = json.loads(result.stdout)
    assert report["problemas"] == 4 and report["conclusao"] == "completa"
    check_id = str(report["conferencia_id"])

    listing = subprocess.run(
        [
            *command,
            "conferencia",
            "itens",
            check_id,
            "--resultado",
            "ausente_no_destino",
        ],
        capture_output=True,
        cwd=cwd,
        check=True,
    )
    assert {item["origem"] for item in json.loads(listing.stdout)["itens"]} == {
        "a/faltando.pdf",
        "vazia",
    }
    for kind in ("csv", "json", "xlsx"):
        exported = subprocess.run(
            [*command, "conferencia", "exportar", check_id, "--tipo", kind],
            capture_output=True,
            cwd=cwd,
            check=True,
        )
        output = Path(json.loads(exported.stdout)["arquivo"])
        assert output.is_relative_to(catalog)
        assert output.suffix == f".{kind}"
    content = json.loads(output.with_suffix(".json").read_text(encoding="utf-8"))
    assert content["conferencia"]["conferencia_id"] == int(check_id)
    assert len(content["itens"]) == 8
    with (
        open_catalog(catalog) as db,
        pytest.raises(ValueError, match="fora das raízes"),
    ):
        export_transfer_check(db, int(check_id), "csv", source / "saida.csv")
