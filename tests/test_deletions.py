"""Exclusões pela Lixeira do Windows (SPEC §8.5, EXE-03).

Os testes mandam arquivos fictícios de ``tmp_path`` para a Lixeira real do
usuário. O fixture ``bin_entries`` registra cada entrada criada e apaga ao final
as que continuarem lá, conferindo antes que o índice aponta para ``tmp_path``.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from test_classification import _register
from test_execution import _counter, _tree

from reorganizator import execution, recycle, roots
from reorganizator.catalog import open_catalog
from reorganizator.classification.config import load_revision
from reorganizator.classification.service import classify_inventory
from reorganizator.inventory import resume_scan, start_scan
from reorganizator.planning import deletions, duplicates, simulation

FILES = {
    "00041 - ALFA/FISCAL/01-2026 - DAS - PAGO.PDF": b"aaaa",
    "00041 - ALFA/FISCAL/02-2026 - DAS.pdf": b"bb",
    "00041 - ALFA/FISCAL/03-2026 - DAS.pdf": b"c",
    "00041 - ALFA/FISCAL/rascunho.tmp": b"lixo",
    "00041 - ALFA/ANTIGOS/copia.bin": b"aaaa",
}
RESIDUE = "00041 - ALFA/FISCAL/rascunho.tmp"
COPY = "00041 - ALFA/ANTIGOS/copia.bin"
KEPT = "00041 - ALFA/FISCAL/01-2026 - DAS - PAGO.PDF"
EMPTIED = ["00041 - ALFA/ANTIGOS", "00041 - ALFA/FISCAL", "00041 - ALFA"]


@pytest.fixture(autouse=True)
def no_drive_client(monkeypatch):
    monkeypatch.setattr(roots, "drive_mirrors", lambda config_directory=None: [])


@pytest.fixture(autouse=True)
def bin_entries(monkeypatch, tmp_path):
    sent = []
    real = recycle.send_to_recycle_bin

    def recording(path, before_delete=None):
        entry = real(path, before_delete)
        sent.append((Path(entry), Path(path)))
        return entry

    monkeypatch.setattr(recycle, "send_to_recycle_bin", recording)
    yield sent
    for entry, original in sent:
        _purge(entry, original, tmp_path)


def _purge(entry, original, tmp_path):
    """Apaga da Lixeira uma entrada criada pelo teste, se ainda estiver lá."""
    if not os.path.lexists(entry):
        return
    index = recycle.read_index(recycle.index_path(entry))
    assert Path(index["original"]).is_relative_to(tmp_path)
    if entry.is_dir():
        shutil.rmtree(entry)
    else:
        entry.unlink()
    recycle.discard_index(entry, original)


def _prepare(db, tmp_path, files=FILES):
    source = tmp_path / "origem"
    for path, body in files.items():
        item = source / path
        item.parent.mkdir(parents=True, exist_ok=True)
        item.write_bytes(body)
    run_id = start_scan(db, source)
    resume_scan(db, run_id)
    classification = classify_inventory(
        db, run_id, load_revision(register_path=_register(tmp_path, run_id))
    )
    classification_id = classification["classificacao_id"]
    duplicates.duplicate_report(db, classification_id, calculate=True)
    plan_id = simulation.create_plan(db, classification_id)["plano_id"]
    token = simulation.approve(db, plan_id, operator="ana")["revisao_plano"]
    simulation.approve(db, plan_id, confirm=token, operator="ana")
    root_id = db.execute(
        "SELECT root_id FROM scan_runs WHERE id = ?", (run_id,)
    ).fetchone()[0]
    roots.authorize_execution(
        db, root_id, recovery="backup_independente", operator="ana"
    )
    return source, plan_id


def _deletions(db, plan_id):
    return {
        item["caminho"]: item
        for item in deletions.deletion_page(db, plan_id, limit=500)["itens"]
    }


def _approve(db, plan_id, ids=None):
    shown = deletions.approve(db, plan_id, ids, operator="ana")
    return deletions.approve(
        db, plan_id, ids, confirm=shown["revisao_exclusoes"], operator="ana"
    )


def _run(db, plan_id, **options):
    shown = execution.preview(db, plan_id)
    return execution.execute(
        db, plan_id, confirm=shown["confirmacao"], operator="ana", **options
    )


def test_suggests_residue_copy_and_emptied_folders(tmp_path):
    with open_catalog(tmp_path / "catalogo") as db:
        source, plan_id = _prepare(db, tmp_path)
        before = _tree(source)
        summary = deletions.suggest(db, plan_id, operator="ana")
        assert summary["sugeridas_agora"] == {
            "residuo": 1,
            "copia_exata": 1,
            "pasta_vazia": 3,
        }
        assert summary["decisoes"]["pendente"] == 5
        assert summary["bloqueios"] == {}
        found = _deletions(db, plan_id)
        assert found[RESIDUE]["evidencias"]["padrao"] == "*.tmp"
        assert found[COPY]["copia_mantida"] == KEPT
        assert {
            path
            for path, item in found.items()
            if item["tipo"] == "excluir_pasta_vazia"
        } == set(EMPTIED)
        # Sugerir não aprova: o lote continua só com as movimentações.
        shown = execution.preview(db, plan_id)
        assert shown["lixeira"]["arquivos"] == shown["lixeira"]["pastas"] == 0
        assert _tree(source) == before
        # Repetir não duplica.
        assert deletions.suggest(db, plan_id, operator="ana")["sugeridas_agora"] == {}


def test_deletions_need_their_own_approval(tmp_path):
    with open_catalog(tmp_path / "catalogo") as db:
        _, plan_id = _prepare(db, tmp_path)
        deletions.suggest(db, plan_id, operator="ana")
        shown = deletions.approve(db, plan_id, operator="ana")
        assert shown["confirmacao_necessaria"] and shown["elegiveis"] == 5
        assert (shown["arquivos"], shown["pastas"]) == (2, 3)
        assert shown["bytes_para_a_lixeira"] == 8
        assert shown["por_motivo"] == {"residuo": 1, "copia_exata": 1, "pasta_vazia": 3}
        with pytest.raises(ValueError, match="não confere"):
            deletions.approve(db, plan_id, confirm="0" * 16, operator="ana")
        assert deletions.deletion_summary(db, plan_id)["decisoes"]["aprovada"] == 0
        assert (
            deletions.approve(
                db, plan_id, confirm=shown["revisao_exclusoes"], operator="ana"
            )["aprovadas_agora"]
            == 5
        )

        batch = execution.preview(db, plan_id)
        assert (batch["lixeira"]["arquivos"], batch["lixeira"]["pastas"]) == (2, 3)
        assert batch["lixeira"]["bytes"] == 8
        # Uma seleção só de movimentações não leva exclusões junto.
        first = db.execute(
            "SELECT min(id) FROM operations WHERE plan_id = ?", (plan_id,)
        ).fetchone()[0]
        only_moves = execution.preview(db, plan_id, [first])
        assert only_moves["lixeira"]["arquivos"] == only_moves["lixeira"]["pastas"] == 0

        # Rejeitar a cópia mantém a pasta dela: ANTIGOS e a mãe deixam de esvaziar.
        copy_id = _deletions(db, plan_id)[COPY]["exclusao"]
        deletions.reject(db, plan_id, [copy_id], operator="ana")
        found = _deletions(db, plan_id)
        assert found[COPY]["decisao"] == "rejeitada"
        for path in ("00041 - ALFA/ANTIGOS", "00041 - ALFA"):
            assert found[path]["situacao"] == "bloqueada"
            assert {"motivo": "conteudo_permanece"} in found[path]["bloqueios"]
            assert found[path]["decisao"] == "revalidacao_pendente"
        assert found["00041 - ALFA/FISCAL"]["decisao"] == "aprovada"


def test_mark_requires_a_reason_and_a_cataloged_item(tmp_path):
    with open_catalog(tmp_path / "catalogo") as db:
        _, plan_id = _prepare(db, tmp_path)
        with pytest.raises(ValueError, match="motivo"):
            deletions.mark(db, plan_id, [COPY], note=" ", operator="ana")
        with pytest.raises(ValueError, match="não está na varredura"):
            deletions.mark(db, plan_id, ["nada.txt"], note="sobra", operator="ana")
        deletions.mark(db, plan_id, [COPY], note="cópia antiga", operator="ana")
        item = _deletions(db, plan_id)[COPY]
        assert (item["motivo"], item["nota"]) == ("decisao_operador", "cópia antiga")
        assert item["origem_da_marcacao"] == "operador"
        assert item["situacao"] == "liberada"
        with pytest.raises(ValueError, match="já está"):
            deletions.mark(db, plan_id, [COPY], note="de novo", operator="ana")
        # Uma pasta que ainda guarda arquivos que ficam não pode ir à Lixeira.
        deletions.mark(
            db, plan_id, ["00041 - ALFA/ANTIGOS"], note="velha", operator="ana"
        )
        deletions.mark(db, plan_id, ["00041 - ALFA"], note="velha", operator="ana")
        found = _deletions(db, plan_id)
        assert found["00041 - ALFA/ANTIGOS"]["situacao"] == "liberada"
        assert {"motivo": "conteudo_permanece"} in found["00041 - ALFA"]["bloqueios"]


def test_executes_deletions_after_moves_and_restores_them(tmp_path, bin_entries):
    with open_catalog(tmp_path / "catalogo") as db:
        source, plan_id = _prepare(db, tmp_path)
        before = _tree(source)
        deletions.suggest(db, plan_id, operator="ana")
        _approve(db, plan_id)
        shown = execution.preview(db, plan_id)
        kinds = [item["tipo"] for item in shown["itens"]]
        moves = kinds.count("criar_pasta") + kinds.count("mover_arquivo")
        assert kinds[moves:] == ["excluir_arquivo"] * 2 + ["excluir_pasta_vazia"] * 3
        folders = [item["origem"] for item in shown["itens"][moves + 2 :]]
        assert folders == [str(source / path) for path in EMPTIED]
        bin_folder = Path(shown["itens"][-1]["destino"])
        assert bin_folder.parent.name.casefold() == "$recycle.bin"

        result = execution.execute(
            db, plan_id, confirm=shown["confirmacao"], operator="ana"
        )
        assert result["problemas"] == [], result
        assert not (source / "00041 - ALFA").exists()
        assert len(bin_entries) == 5
        log = execution.journal(db, result["execucao"])["itens"]
        removed = [
            entry
            for entry in log
            if entry["tipo"] in ("excluir_arquivo", "excluir_pasta_vazia")
        ]
        assert [entry["estado"] for entry in removed] == ["confirmada"] * 5
        for entry, (sent, original) in zip(removed, bin_entries, strict=True):
            assert Path(entry["entrada_lixeira"]) == sent and sent.exists()
            assert entry["exclusao"] is not None and entry["aprovacao_exclusao"]
            index = recycle.read_index(recycle.index_path(sent))
            assert Path(index["original"]) == original
        # O que foi para a Lixeira não volta a entrar num lote.
        assert execution.preview(db, plan_id)["total"] == 0

        undo = execution.reverse(db, result["execucao"], operator="ana")
        assert undo["restaurar_da_lixeira"] == 5 and undo["riscos"] == {}
        assert not any(item["lixeira_esvaziada"] for item in undo["itens"][:5])
        done = execution.reverse(
            db, result["execucao"], confirm=undo["confirmacao"], operator="ana"
        )
        assert {item["estado"] for item in done["itens"]} == {"confirmada"}, done
        assert _tree(source) == before
        for sent, _ in bin_entries:
            assert not sent.exists()
            assert not recycle.index_path(sent).exists()


def test_folder_that_gets_a_child_stays(tmp_path, bin_entries):
    with open_catalog(tmp_path / "catalogo") as db:
        source, plan_id = _prepare(db, tmp_path)
        deletions.suggest(db, plan_id, operator="ana")
        _approve(db, plan_id)
        total = execution.preview(db, plan_id)["total"]

        def arrive(_):
            (source / "00041 - ALFA/FISCAL/novo.pdf").write_bytes(b"novo")

        # Antes da primeira pasta: as três pastas vêm por último.
        result = _run(db, plan_id, control=_counter(arrive, total - 2))
        reasons = {item["motivo"] for item in result["problemas"]}
        assert reasons == {"pasta_nao_vazia"}, result
        assert (source / "00041 - ALFA/FISCAL/novo.pdf").read_bytes() == b"novo"
        assert not (source / "00041 - ALFA/ANTIGOS").exists()
        assert len(bin_entries) == 3


def test_item_larger_than_the_recycle_bin_stays(tmp_path, monkeypatch, bin_entries):
    with open_catalog(tmp_path / "catalogo") as db:
        source, plan_id = _prepare(db, tmp_path)
        deletions.suggest(db, plan_id, operator="ana")
        _approve(db, plan_id)
        monkeypatch.setattr(
            recycle, "capacity", lambda path: {"ativa": True, "maximo_bytes": 3}
        )
        shown = execution.preview(db, plan_id)
        assert shown["bloqueadas"] == {"maior_que_a_lixeira": 2}
        assert shown["lixeira"]["arquivos"] == 0 and shown["lixeira"]["pastas"] == 3
        monkeypatch.setattr(
            recycle, "capacity", lambda path: {"ativa": False, "maximo_bytes": None}
        )
        assert execution.preview(db, plan_id)["bloqueadas"] == {"lixeira_desativada": 5}

        # Se o Windows recusar a reciclagem na hora, o item fica no lugar.
        monkeypatch.setattr(
            recycle, "capacity", lambda path: {"ativa": True, "maximo_bytes": None}
        )

        def refuse(path, before_delete=None):
            raise recycle.RecycleRefused("lixeira_indisponivel")

        monkeypatch.setattr(recycle, "send_to_recycle_bin", refuse)
        result = _run(db, plan_id)
        assert {item["motivo"] for item in result["problemas"]} == {
            "lixeira_indisponivel",
            "pasta_nao_vazia",
        }
        assert (source / RESIDUE).read_bytes() == b"lixo"
        assert (source / COPY).read_bytes() == b"aaaa"
        log = execution.journal(db, result["execucao"])["itens"]
        assert {
            entry["estado"] for entry in log if entry["tipo"] == "excluir_arquivo"
        } == {"nao_executada"}


def test_last_check_inside_the_shell_keeps_a_changed_item(tmp_path, monkeypatch):
    with open_catalog(tmp_path / "catalogo") as db:
        source, plan_id = _prepare(db, tmp_path)
        deletions.suggest(db, plan_id, operator="ana")
        _approve(db, plan_id, [_deletions(db, plan_id)[RESIDUE]["exclusao"]])
        real = recycle.send_to_recycle_bin

        def tamper(path, before_delete=None):
            with open(path, "ab") as output:
                output.write(b"!")
            return real(path, before_delete)

        monkeypatch.setattr(recycle, "send_to_recycle_bin", tamper)
        result = _run(db, plan_id)
        assert [item["motivo"] for item in result["problemas"]] == ["origem_alterada"]
        assert (source / RESIDUE).read_bytes() == b"lixo!"


def test_changed_kept_copy_blocks_the_exact_copy(tmp_path):
    with open_catalog(tmp_path / "catalogo") as db:
        source, plan_id = _prepare(db, tmp_path)
        deletions.suggest(db, plan_id, operator="ana")
        _approve(db, plan_id, [_deletions(db, plan_id)[COPY]["exclusao"]])
        shown = execution.preview(db, plan_id)
        moved = next(
            Path(item["destino"])
            for item in shown["itens"]
            if item["origem"] == str(source / KEPT)
        )

        def change(_):
            with moved.open("ab") as output:
                output.write(b"!")

        result = _run(db, plan_id, control=_counter(change, shown["total"]))
        assert [item["motivo"] for item in result["problemas"]] == [
            "copia_mantida_alterada"
        ]
        assert (source / COPY).read_bytes() == b"aaaa"


def test_restore_refuses_when_the_entry_left_the_recycle_bin(tmp_path, bin_entries):
    with open_catalog(tmp_path / "catalogo") as db:
        source, plan_id = _prepare(db, tmp_path)
        deletions.suggest(db, plan_id, operator="ana")
        _approve(db, plan_id, [_deletions(db, plan_id)[RESIDUE]["exclusao"]])
        result = _run(db, plan_id)
        assert result["problemas"] == []
        ((sent, original),) = bin_entries
        _purge(sent, original, tmp_path)

        undo = execution.reverse(db, result["execucao"], operator="ana")
        (restore,) = [
            item for item in undo["itens"] if item["tipo"] == "excluir_arquivo"
        ]
        assert restore["lixeira_esvaziada"]
        done = execution.reverse(
            db, result["execucao"], confirm=undo["confirmacao"], operator="ana"
        )
        (restore,) = [
            item for item in done["itens"] if item["tipo"] == "excluir_arquivo"
        ]
        assert (restore["estado"], restore["codigo"]) == (
            "bloqueada",
            "lixeira_esvaziada",
        )
        assert not (source / RESIDUE).exists()


@pytest.mark.parametrize("after", [False, True])
def test_interrupted_deletion_is_recovered(tmp_path, monkeypatch, bin_entries, after):
    recording = recycle.send_to_recycle_bin

    def crash(path, before_delete=None):
        if after:
            recording(path, before_delete)
        raise KeyboardInterrupt

    with open_catalog(tmp_path / "catalogo") as db:
        source, plan_id = _prepare(db, tmp_path)
        deletions.suggest(db, plan_id, operator="ana")
        _approve(db, plan_id, [_deletions(db, plan_id)[RESIDUE]["exclusao"]])
        shown = execution.preview(db, plan_id)
        monkeypatch.setattr(recycle, "send_to_recycle_bin", crash)
        with pytest.raises(KeyboardInterrupt):
            execution.execute(db, plan_id, confirm=shown["confirmacao"], operator="ana")
        monkeypatch.setattr(recycle, "send_to_recycle_bin", recording)

        (entry,) = execution.recover(db)["itens"]
        execution_id = db.execute("SELECT id FROM executions").fetchone()[0]
        log = execution.journal(db, execution_id)["itens"]
        (removed,) = [item for item in log if item["tipo"] == "excluir_arquivo"]
        if after:
            assert entry["estado"] == "recuperada"
            ((sent, _),) = bin_entries
            assert Path(removed["entrada_lixeira"]) == sent
            assert not (source / RESIDUE).exists()
        else:
            assert entry["estado"] == "nao_executada"
            assert removed["entrada_lixeira"] is None
            assert (source / RESIDUE).read_bytes() == b"lixo"
        result = execution.resume(db, execution_id, operator="ana")
        assert result["estado"] == "concluida", result
        assert not (source / RESIDUE).exists()

        undo = execution.reverse(db, execution_id, operator="ana")
        done = execution.reverse(
            db, execution_id, confirm=undo["confirmacao"], operator="ana"
        )
        assert {item["estado"] for item in done["itens"]} == {"confirmada"}, done
        assert (source / RESIDUE).read_bytes() == b"lixo"


def test_cli_suggests_approves_executes_and_restores(tmp_path):
    with open_catalog(tmp_path / "catalogo") as db:
        source, plan_id = _prepare(db, tmp_path)
    env = {
        **os.environ,
        "PYTHONPATH": str(Path("src").resolve()),
        "PYTHONUTF8": "1",
        "LOCALAPPDATA": str(tmp_path / "appdata"),
    }

    def command(*args, code=0):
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
        assert result.returncode == code, result.stderr
        return json.loads(result.stdout) if result.stdout else result.stderr

    try:
        suggested = command("exclusoes", "sugerir", plan_id)
        assert suggested["exclusoes"]["total"] == 5
        listed = command("exclusoes", "listar", plan_id, "--situacao", "liberada")
        residue = next(
            item["exclusao"] for item in listed["itens"] if item["caminho"] == RESIDUE
        )
        assert "motivo" in command(
            "exclusoes", "marcar", plan_id, "--caminho", COPY, "--nota", " ", code=1
        )
        shown = command("exclusoes", "aprovar", plan_id, "--exclusoes", residue)
        assert shown["elegiveis"] == 1 and shown["confirmacao_necessaria"]
        approved = command(
            "exclusoes",
            "aprovar",
            plan_id,
            "--exclusoes",
            residue,
            "--confirmar",
            shown["revisao_exclusoes"],
        )
        assert approved["aprovadas_agora"] == 1

        batch = command("execucao", "previa", plan_id, "--exclusoes", residue)
        assert batch["lixeira"]["arquivos"] == 1
        result = command(
            "execucao",
            "executar",
            plan_id,
            "--exclusoes",
            residue,
            "--confirmar",
            batch["confirmacao"],
        )
        assert result["estado"] == "concluida" and result["problemas"] == []
        assert not (source / RESIDUE).exists()
        (entry,) = [
            item
            for item in command("execucao", "journal", result["execucao"])["itens"]
            if item["tipo"] == "excluir_arquivo"
        ]
        assert Path(entry["entrada_lixeira"]).exists()

        undo = command("execucao", "reverter", result["execucao"])
        assert undo["restaurar_da_lixeira"] == 1
        command(
            "execucao",
            "reverter",
            result["execucao"],
            "--confirmar",
            undo["confirmacao"],
        )
        assert (source / RESIDUE).read_bytes() == b"lixo"
    finally:
        with open_catalog(tmp_path / "catalogo") as db:
            for row in db.execute(
                "SELECT recycle_entry, source FROM journal "
                "WHERE recycle_entry IS NOT NULL AND action = 'executar'"
            ):
                _purge(Path(row[0]), Path(row[1]), tmp_path)
