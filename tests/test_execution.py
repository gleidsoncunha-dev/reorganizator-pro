import _winapi
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from test_classification import _register

from reorganizator import execution, roots
from reorganizator.catalog import open_catalog
from reorganizator.classification.config import load_revision
from reorganizator.classification.service import classify_inventory
from reorganizator.inventory import register_root_path, resume_scan, start_scan
from reorganizator.planning import simulation

FILES = {
    "00041 - ALFA/FISCAL/01-2026 - DAS - PAGO.PDF": b"aaaa",
    "00041 - ALFA/FISCAL/02-2026 - DAS.pdf": b"bb",
    "00041 - ALFA/FISCAL/03-2026 - DAS.pdf": b"c",
}
# Onze pastas novas em cinco níveis, criadas antes dos três movimentos.
FOLDERS = 11


@pytest.fixture(autouse=True)
def no_drive_client(monkeypatch):
    monkeypatch.setattr(roots, "drive_mirrors", lambda config_directory=None: [])


def _tree(root):
    files, folders = {}, set()
    for folder, directories, names in os.walk(root):
        for name in directories:
            folders.add(os.path.relpath(os.path.join(folder, name), root))
        for name in names:
            path = os.path.join(folder, name)
            files[os.path.relpath(path, root)] = Path(path).read_bytes()
    return files, folders


def _prepare(db, tmp_path, *, authorize=True, destination=None, adjust=None):
    source = tmp_path / "origem"
    for path, body in FILES.items():
        item = source / path
        item.parent.mkdir(parents=True, exist_ok=True)
        item.write_bytes(body)
    run_id = start_scan(db, source)
    resume_scan(db, run_id)
    register = _register(tmp_path, run_id)
    classification = classify_inventory(
        db, run_id, load_revision(register_path=register)
    )
    plan_id = simulation.create_plan(
        db, classification["classificacao_id"], destination=destination
    )["plano_id"]
    for origin, target in (adjust or {}).items():
        operation_id = db.execute(
            "SELECT id FROM operations WHERE plan_id = ? AND source = ?",
            (plan_id, origin),
        ).fetchone()[0]
        simulation.adjust(db, plan_id, operation_id, target, operator="ana")
    token = simulation.approve(db, plan_id, operator="ana")["revisao_plano"]
    simulation.approve(db, plan_id, confirm=token, operator="ana")
    root_id = db.execute(
        "SELECT root_id FROM scan_runs WHERE id = ?", (run_id,)
    ).fetchone()[0]
    if authorize:
        roots.authorize_execution(
            db, root_id, recovery="backup_independente", operator="ana"
        )
    return source, plan_id, root_id


def _targets(db, plan_id):
    return {
        row["source"]: row["target"]
        for row in db.execute(
            "SELECT source, target FROM operations WHERE plan_id = ? ORDER BY id",
            (plan_id,),
        )
    }


def _run(db, plan_id, **options):
    shown = execution.preview(db, plan_id)
    return execution.execute(
        db, plan_id, confirm=shown["confirmacao"], operator="ana", **options
    )


def _counter(action, at):
    calls = []

    def control():
        calls.append(None)
        return action(len(calls)) if len(calls) == at else None

    return control


def test_executes_folders_then_moves_and_reverses_the_batch(tmp_path):
    with open_catalog(tmp_path / "catalogo") as db:
        source, plan_id, _ = _prepare(db, tmp_path)
        before = _tree(source)
        targets = _targets(db, plan_id)

        shown = execution.preview(db, plan_id)
        assert shown["operacoes"] == {
            "criar_pasta": FOLDERS,
            "mover_pasta": 0,
            "mover_arquivo": 3,
            "transferir_arquivo": 0,
            "excluir_arquivo": 0,
            "excluir_pasta_vazia": 0,
        }
        assert shown["bytes"] == 7 and shown["bloqueadas"] == {}
        assert shown["riscos"] == {} and not shown["exige_sem_envios_pendentes"]
        kinds = [item["tipo"] for item in shown["itens"]]
        assert kinds == ["criar_pasta"] * FOLDERS + ["mover_arquivo"] * 3
        depths = [item["destino"].count("\\") for item in shown["itens"][:FOLDERS]]
        assert depths == sorted(depths)
        assert _tree(source) == before

        with pytest.raises(ValueError, match="não confere"):
            execution.execute(db, plan_id, confirm="0" * 16, operator="ana")
        assert _tree(source) == before

        result = execution.execute(
            db, plan_id, confirm=shown["confirmacao"], operator="ana"
        )
        assert result["estado"] == "concluida"
        assert result["itens"]["concluida"] == FOLDERS + 3
        assert result["problemas"] == [] and result["tentativas_em_aberto"] == 0
        for origin, target in targets.items():
            assert not (source / origin).exists()
            assert (source / target).read_bytes() == FILES[origin]

        manifest = Path(result["manifesto"])
        assert manifest.is_relative_to(tmp_path / "catalogo")
        listed = json.loads(manifest.read_text(encoding="utf-8"))["itens"]
        assert [item["tipo"] for item in listed] == kinds
        assert all(item["impressao_digital"] for item in listed[FOLDERS:])

        log = execution.journal(db, result["execucao"])["itens"]
        assert [entry["estado"] for entry in log] == ["confirmada"] * (FOLDERS + 3)
        assert {entry["sincronizacao"] for entry in log} == {"nao_se_aplica"}

        # O que foi executado não volta a entrar num lote.
        assert execution.preview(db, plan_id)["total"] == 0
        first = min(
            row[0]
            for row in db.execute(
                "SELECT id FROM operations WHERE plan_id = ?", (plan_id,)
            )
        )
        assert execution.preview(db, plan_id, [first])["bloqueadas"] == {
            "ja_executada": 1
        }

        undo = execution.reverse(db, result["execucao"], operator="ana")
        assert (undo["arquivos"], undo["pastas"]) == (3, FOLDERS)
        assert _tree(source) != before
        done = execution.reverse(
            db, result["execucao"], confirm=undo["confirmacao"], operator="ana"
        )
        assert {item["estado"] for item in done["itens"]} == {"confirmada"}
        assert _tree(source) == before
        with pytest.raises(ValueError, match="Não há escritas"):
            execution.reverse(db, result["execucao"], operator="ana")
        assert execution.status(db, result["execucao"])["revertidas"] == FOLDERS + 3


def test_renames_in_place_moves_up_and_into_a_new_subfolder(tmp_path):
    first, second, third = FILES
    adjust = {
        first: "00041 - ALFA/FISCAL/2026-01 - DAS - PAGO.PDF",
        second: "00041 - ALFA/02-2026 - DAS.pdf",
        third: "00041 - ALFA/FISCAL/2026/2026-03 - DAS.pdf",
    }
    with open_catalog(tmp_path / "catalogo") as db:
        source, plan_id, _ = _prepare(db, tmp_path, adjust=adjust)
        before = _tree(source)
        shown = execution.preview(db, plan_id)
        assert shown["operacoes"] == {
            "criar_pasta": 1,
            "mover_pasta": 0,
            "mover_arquivo": 3,
            "transferir_arquivo": 0,
            "excluir_arquivo": 0,
            "excluir_pasta_vazia": 0,
        }
        result = execution.execute(
            db, plan_id, confirm=shown["confirmacao"], operator="ana"
        )
        assert result["problemas"] == [], result
        for origin, target in adjust.items():
            assert not (source / origin).exists()
            assert (source / target).read_bytes() == FILES[origin]
        undo = execution.reverse(db, result["execucao"], operator="ana")
        done = execution.reverse(
            db, result["execucao"], confirm=undo["confirmacao"], operator="ana"
        )
        assert {item["estado"] for item in done["itens"]} == {"confirmada"}
        assert _tree(source) == before


def test_requires_authorization_and_one_batch_per_root(tmp_path):
    with open_catalog(tmp_path / "catalogo") as db:
        source, plan_id, root_id = _prepare(db, tmp_path, authorize=False)
        before = _tree(source)
        with pytest.raises(ValueError, match="autorização"):
            execution.preview(db, plan_id)
        roots.authorize_execution(
            db, root_id, recovery="backup_independente", operator="ana"
        )
        shown = execution.preview(db, plan_id)
        with (
            execution._locks(db, [root_id]),
            pytest.raises(ValueError, match="Outra execução"),
        ):
            execution.execute(db, plan_id, confirm=shown["confirmacao"], operator="ana")
        assert _tree(source) == before

        # Revogar no meio do lote bloqueia o que ainda não foi feito.
        def revoke(_):
            roots.revoke_execution(db, root_id, operator="ana")

        result = _run(db, plan_id, control=_counter(revoke, FOLDERS + 2))
        assert result["estado"] == "concluida"
        assert result["itens"]["concluida"] == FOLDERS + 1
        assert [item["motivo"] for item in result["problemas"]] == [
            "raiz_sem_autorizacao"
        ] * 2


def test_revalidation_blocks_changes_without_writing(tmp_path):
    with open_catalog(tmp_path / "catalogo") as db:
        source, plan_id, _ = _prepare(db, tmp_path)
        targets = list(_targets(db, plan_id).items())
        held = []

        def tamper(_):
            changed, opened, occupied = targets
            with (source / changed[0]).open("ab") as output:
                output.write(b"!")
            held.append((source / opened[0]).open("rb"))
            (source / occupied[1]).write_bytes(b"outro")

        try:
            result = _run(db, plan_id, control=_counter(tamper, FOLDERS + 1))
        finally:
            for handle in held:
                handle.close()
        assert result["itens"]["concluida"] == FOLDERS
        assert [item["motivo"] for item in result["problemas"]] == [
            "origem_alterada",
            "arquivo_em_uso",
            "destino_ocupado",
        ]
        for origin, _ in targets:
            assert (source / origin).exists()
        assert (source / targets[2][1]).read_bytes() == b"outro"
        log = execution.journal(db, result["execucao"])["itens"]
        assert {entry["tipo"] for entry in log} == {"criar_pasta"}


def test_failed_folder_blocks_its_dependents(tmp_path):
    with open_catalog(tmp_path / "catalogo") as db:
        source, plan_id, _ = _prepare(db, tmp_path)
        before = _tree(source)

        def occupy(_):
            (source / "01 - CLIENTES").write_bytes(b"arquivo no lugar da pasta")

        result = _run(db, plan_id, control=_counter(occupy, 1))
        reasons = [item["motivo"] for item in result["problemas"]]
        assert reasons[0] == "destino_ocupado"
        assert set(reasons[1:]) == {"dependencia_falhou"}
        assert len(reasons) == FOLDERS + 3
        (source / "01 - CLIENTES").unlink()
        assert _tree(source) == before
        assert execution.journal(db, result["execucao"])["itens"] == []


def test_interruption_is_recovered_and_resumed_without_repeating(tmp_path, monkeypatch):
    real = execution.rename_without_replacement

    def crash_after(handle, destination, parent):
        real(handle, destination, parent)
        raise KeyboardInterrupt

    def crash_before(*_):
        raise KeyboardInterrupt

    with open_catalog(tmp_path / "catalogo") as db:
        source, plan_id, _ = _prepare(db, tmp_path)
        targets = _targets(db, plan_id)
        shown = execution.preview(db, plan_id)

        monkeypatch.setattr(execution, "rename_without_replacement", crash_after)
        with pytest.raises(KeyboardInterrupt):
            execution.execute(db, plan_id, confirm=shown["confirmacao"], operator="ana")
        (batch,) = execution.list_executions(db, plan_id)
        assert batch["estado"] == "em_andamento"
        assert batch["tentativas_em_aberto"] == 1
        with pytest.raises(ValueError, match="em andamento"):
            execution.preview(db, plan_id)
        with pytest.raises(ValueError, match="recuperar"):
            execution.cancel(db, batch["execucao"])

        recovered = execution.recover(db)
        assert [item["estado"] for item in recovered["itens"]] == ["recuperada"]

        monkeypatch.setattr(execution, "rename_without_replacement", crash_before)
        with pytest.raises(KeyboardInterrupt):
            execution.resume(db, batch["execucao"], operator="ana")
        recovered = execution.recover(db, batch["execucao"])
        assert [item["estado"] for item in recovered["itens"]] == ["nao_executada"]

        monkeypatch.setattr(execution, "rename_without_replacement", real)
        result = execution.resume(db, batch["execucao"], operator="ana")
        assert result["estado"] == "concluida"
        assert result["itens"]["concluida"] == FOLDERS + 3
        for origin, target in targets.items():
            assert not (source / origin).exists()
            assert (source / target).read_bytes() == FILES[origin]
        done = db.execute(
            """
            SELECT operation_id, count(*) FROM journal
            WHERE action = 'executar' AND kind = 'mover_arquivo'
              AND state IN ('confirmada', 'recuperada')
            GROUP BY operation_id
            """
        ).fetchall()
        assert sorted(count for _, count in done) == [1, 1, 1]


def test_pause_resume_and_cancel(tmp_path):
    with open_catalog(tmp_path / "catalogo") as db:
        source, plan_id, _ = _prepare(db, tmp_path)
        paused = _run(db, plan_id, control=_counter(lambda _: "pausar", 3))
        assert paused["estado"] == "pausada"
        assert paused["itens"]["concluida"] == 2
        with pytest.raises(ValueError, match="pausada"):
            execution.preview(db, plan_id)

        cancelled = execution.resume(
            db,
            paused["execucao"],
            operator="ana",
            # Dois itens já feitos: a chamada FOLDERS - 1 antecede o primeiro movimento.
            control=_counter(lambda _: "cancelar", FOLDERS - 1),
        )
        assert cancelled["estado"] == "cancelada"
        assert cancelled["itens"]["concluida"] == FOLDERS
        assert cancelled["itens"]["cancelada"] == 3
        with pytest.raises(ValueError, match="retomado"):
            execution.resume(db, paused["execucao"], operator="ana")

        # As pastas já existem: o lote seguinte só move os arquivos.
        rest = execution.preview(db, plan_id)
        assert rest["operacoes"] == {
            "criar_pasta": 0,
            "mover_pasta": 0,
            "mover_arquivo": 3,
            "transferir_arquivo": 0,
            "excluir_arquivo": 0,
            "excluir_pasta_vazia": 0,
        }
        result = execution.execute(
            db, plan_id, confirm=rest["confirmacao"], operator="ana"
        )
        assert result["itens"]["concluida"] == 3
        assert not any((source / origin).exists() for origin in FILES)


def test_drive_mirror_requires_upload_check_and_blocks_other_accounts(
    tmp_path, monkeypatch
):
    mirrors = [
        {"caminho": tmp_path / "origem", "conta": "drive:111", "meu_drive": True}
    ]
    monkeypatch.setattr(roots, "drive_mirrors", lambda config_directory=None: mirrors)
    with open_catalog(tmp_path / "catalogo") as db:
        _, plan_id, root_id = _prepare(db, tmp_path)
        assert roots.get_root(db, root_id)["perfil"] == "drive_espelho"
        shown = execution.preview(db, plan_id)
        assert shown["exige_sem_envios_pendentes"]
        with pytest.raises(ValueError, match="envios pendentes"):
            execution.execute(db, plan_id, confirm=shown["confirmacao"], operator="ana")
        result = execution.execute(
            db,
            plan_id,
            confirm=shown["confirmacao"],
            operator="ana",
            no_pending_uploads=True,
        )
        assert result["sincronizacao"] == "pendente"
        log = execution.journal(db, result["execucao"])["itens"]
        assert {entry["sincronizacao"] for entry in log} == {"pendente"}
        execution.confirm_sync(
            db, result["execucao"], result="confirmada", operator="ana"
        )
        log = execution.journal(db, result["execucao"])["itens"]
        assert {entry["sincronizacao"] for entry in log} == {"confirmada"}
        assert execution.status(db, result["execucao"])["sincronizacao"] == (
            "confirmada"
        )


def test_destination_root_outside_the_mirror_or_in_another_account(
    tmp_path, monkeypatch
):
    destination = tmp_path / "destino"
    destination.mkdir()
    mirrors = [
        {"caminho": tmp_path / "origem", "conta": "drive:111", "meu_drive": True}
    ]
    monkeypatch.setattr(roots, "drive_mirrors", lambda config_directory=None: mirrors)
    with open_catalog(tmp_path / "catalogo") as db:
        _, plan_id, _ = _prepare(db, tmp_path, destination=destination)
        with pytest.raises(ValueError, match="Registre e autorize"):
            execution.preview(db, plan_id)
        target_id = register_root_path(db, destination)
        roots.authorize_execution(
            db, target_id, recovery="backup_independente", operator="ana"
        )
        shown = execution.preview(db, plan_id)
        assert shown["riscos"] == {"atravessa_sincronizacao": 3}
        assert shown["operacoes"]["mover_arquivo"] == 3

        mirrors.append(
            {"caminho": destination, "conta": "drive:222", "meu_drive": True}
        )
        roots.authorize_execution(
            db, target_id, recovery="lixeira_drive", operator="ana"
        )
        shown = execution.preview(db, plan_id)
        assert shown["bloqueadas"] == {"entre_contas_do_drive": 3}
        assert shown["total"] == 0


def test_cli_executes_and_reversal_keeps_folders_that_received_files(tmp_path):
    with open_catalog(tmp_path / "catalogo") as db:
        source, plan_id, _ = _prepare(db, tmp_path)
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
                "execucao",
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

    shown = command("previa", plan_id)
    assert command("executar", plan_id, "--confirmar", "x" * 16, code=1)
    result = command("executar", plan_id, "--confirmar", shown["confirmacao"])
    assert result["estado"] == "concluida"
    assert command("situacao", "--plano", plan_id)["execucoes"][0]["estado"] == (
        "concluida"
    )

    folder = next(
        path for path in (source / "01 - CLIENTES").rglob("2026-01") if path.is_dir()
    )
    (folder / "novo.txt").write_bytes(b"chegou depois")
    undo = command("reverter", result["execucao"])
    done = command(
        "reverter", result["execucao"], "--confirmar", undo["confirmacao"], code=1
    )
    kept = [item for item in done["itens"] if item["estado"] != "confirmada"]
    # A pasta que recebeu o arquivo e as que a contêm ficam no lugar.
    assert {item["codigo"] for item in kept} == {"pasta_nao_vazia"}
    assert (folder / "novo.txt").exists()
    for origin, body in FILES.items():
        assert (source / origin).read_bytes() == body


# mover_pasta ---------------------------------------------------------------------

FOLDER = "00041 - ALFA/FISCAL"
FOLDER_TARGET = "01 - CLIENTES/00041 - ALFA/FISCAL"
NESTED = {"00041 - ALFA/FISCAL/2025/12-2025 - DAS.pdf": b"dd"}
# Três arquivos diretos, um na subpasta 2025 e as pastas 2025 e vazia.
CONTAINED = 6


def _prepare_folder(db, tmp_path, *, setup=None):
    source = tmp_path / "origem"
    for path, body in {**FILES, **NESTED}.items():
        item = source / path
        item.parent.mkdir(parents=True, exist_ok=True)
        item.write_bytes(body)
    (source / FOLDER / "vazia").mkdir()
    if setup is not None:
        setup(source)
    run_id = start_scan(db, source)
    resume_scan(db, run_id)
    register = _register(tmp_path, run_id)
    classification_id = classify_inventory(
        db, run_id, load_revision(register_path=register)
    )["classificacao_id"]
    # Só a pasta FISCAL tem destino: ela vai inteira, com todo o conteúdo.
    db.execute(
        "UPDATE suggestions SET target = NULL WHERE classification_id = ?",
        (classification_id,),
    )
    db.execute(
        """
        UPDATE suggestions SET target = ?, state = 'alta'
        WHERE classification_id = ? AND path = ?
        """,
        (FOLDER_TARGET, classification_id, FOLDER),
    )
    plan_id = simulation.create_plan(db, classification_id, kinds=("diretorio",))[
        "plano_id"
    ]
    token = simulation.approve(db, plan_id, operator="ana")["revisao_plano"]
    simulation.approve(db, plan_id, confirm=token, operator="ana")
    root_id = db.execute(
        "SELECT root_id FROM scan_runs WHERE id = ?", (run_id,)
    ).fetchone()[0]
    roots.authorize_execution(
        db, root_id, recovery="backup_independente", operator="ana"
    )
    return source, plan_id


def _moved(path):
    return path.replace(FOLDER, FOLDER_TARGET, 1)


def test_moves_a_whole_folder_and_reverses_it(tmp_path):
    with open_catalog(tmp_path / "catalogo") as db:
        source, plan_id = _prepare_folder(db, tmp_path)
        before = _tree(source)

        shown = execution.preview(db, plan_id)
        assert shown["bloqueadas"] == {}
        assert shown["operacoes"] == {
            "criar_pasta": 2,
            "mover_pasta": 1,
            "mover_arquivo": 0,
            "transferir_arquivo": 0,
            "excluir_arquivo": 0,
            "excluir_pasta_vazia": 0,
        }
        assert shown["itens_nas_pastas_movidas"] == CONTAINED
        assert shown["bytes"] == 9
        folder = shown["itens"][-1]
        assert folder["tipo"] == "mover_pasta"
        assert folder["itens_contidos"] == CONTAINED
        assert _tree(source) == before

        result = execution.execute(
            db, plan_id, confirm=shown["confirmacao"], operator="ana"
        )
        assert result["estado"] == "concluida" and result["problemas"] == []
        assert result["itens"]["concluida"] == 3
        assert not (source / FOLDER).exists()
        assert (source / "00041 - ALFA").is_dir()
        for path, body in {**FILES, **NESTED}.items():
            assert (source / _moved(path)).read_bytes() == body
        assert (source / FOLDER_TARGET / "vazia").is_dir()

        manifest = json.loads(Path(result["manifesto"]).read_text(encoding="utf-8"))
        assert manifest["itens"][-1]["itens_contidos"] == CONTAINED
        assert manifest["itens"][-1]["impressao_digital"].startswith("subarvore:")
        log = execution.journal(db, result["execucao"])["itens"]
        assert [entry["tipo"] for entry in log] == ["criar_pasta"] * 2 + ["mover_pasta"]
        with pytest.raises(ValueError, match="Nenhuma operação"):
            _run(db, plan_id)

        undo = execution.reverse(db, result["execucao"], operator="ana")
        assert (undo["pastas_movidas"], undo["pastas"], undo["arquivos"]) == (1, 2, 0)
        done = execution.reverse(
            db, result["execucao"], confirm=undo["confirmacao"], operator="ana"
        )
        assert {item["estado"] for item in done["itens"]} == {"confirmada"}
        assert _tree(source) == before


def _junction(source):
    outside = source.parent / "fora"
    outside.mkdir()
    _winapi.CreateJunction(str(outside), str(source / FOLDER / "atalho"))


def _protected(source):
    (source / FOLDER / "2025" / "senhas.txt").write_bytes(b"segredo")


def _unlisted(source, db, held):
    db.execute("DELETE FROM scan_listings WHERE path = ?", (f"{FOLDER}/2025",))


def _added(source, db, held):
    (source / FOLDER / "2025" / "novo.pdf").write_bytes(b"novo")


def _changed(source, db, held):
    with (source / next(iter(NESTED))).open("ab") as output:
        output.write(b"!")


def _removed(source, db, held):
    (source / next(iter(NESTED))).unlink()


@pytest.mark.parametrize(
    ("setup", "tamper", "reason"),
    [
        (_protected, None, "ramo_excluido"),
        (_junction, None, "ponto_reanalise_na_subarvore"),
        (None, _unlisted, "acesso_incerto"),
        (None, _added, "subarvore_alterada"),
        (None, _changed, "subarvore_alterada"),
        (None, _removed, "subarvore_alterada"),
    ],
)
def test_subtree_that_differs_from_the_scan_blocks_the_folder(
    tmp_path, setup, tamper, reason
):
    held = []
    with open_catalog(tmp_path / "catalogo") as db:
        source, plan_id = _prepare_folder(db, tmp_path, setup=setup)
        try:
            if tamper is not None:
                tamper(source, db, held)
            shown = execution.preview(db, plan_id)
            assert shown["bloqueadas"] == {reason: 1}
            assert shown["total"] == 0
            with pytest.raises(ValueError, match="Nenhuma operação"):
                execution.execute(
                    db, plan_id, confirm=shown["confirmacao"], operator="ana"
                )
        finally:
            for handle in held:
                handle.close()
        assert (source / FOLDER).is_dir()
        assert not (source / "01 - CLIENTES").exists()
        assert db.execute("SELECT count(*) FROM journal").fetchone()[0] == 0


def test_subtree_change_during_the_batch_blocks_before_writing(tmp_path):
    with open_catalog(tmp_path / "catalogo") as db:
        source, plan_id = _prepare_folder(db, tmp_path)
        result = _run(
            db, plan_id, control=_counter(lambda _: _added(source, db, []), 3)
        )
        assert result["itens"]["concluida"] == 2
        assert [item["motivo"] for item in result["problemas"]] == [
            "subarvore_alterada"
        ]
        assert (source / FOLDER).is_dir()
        log = execution.journal(db, result["execucao"])["itens"]
        assert {entry["tipo"] for entry in log} == {"criar_pasta"}


def test_open_file_inside_keeps_the_folder_in_place(tmp_path):
    with open_catalog(tmp_path / "catalogo") as db:
        source, plan_id = _prepare_folder(db, tmp_path)
        before = _tree(source)
        with (source / next(iter(NESTED))).open("rb"):
            result = _run(db, plan_id)
        assert [item["motivo"] for item in result["problemas"]] == ["pasta_em_uso"]
        log = execution.journal(db, result["execucao"])["itens"]
        assert (log[-1]["tipo"], log[-1]["estado"]) == ("mover_pasta", "nao_executada")
        undo = execution.reverse(db, result["execucao"], operator="ana")
        execution.reverse(
            db, result["execucao"], confirm=undo["confirmacao"], operator="ana"
        )
        assert _tree(source) == before


def test_folder_move_interruption_is_recovered_without_repeating(tmp_path, monkeypatch):
    real = execution.rename_without_replacement

    def crash_after(handle, destination, parent):
        real(handle, destination, parent)
        raise KeyboardInterrupt

    def crash_before(*_):
        raise KeyboardInterrupt

    with open_catalog(tmp_path / "catalogo") as db:
        source, plan_id = _prepare_folder(db, tmp_path)
        shown = execution.preview(db, plan_id)

        monkeypatch.setattr(execution, "rename_without_replacement", crash_before)
        with pytest.raises(KeyboardInterrupt):
            execution.execute(db, plan_id, confirm=shown["confirmacao"], operator="ana")
        (batch,) = execution.list_executions(db, plan_id)
        recovered = execution.recover(db, batch["execucao"])
        assert [(item["tipo"], item["estado"]) for item in recovered["itens"]] == [
            ("mover_pasta", "nao_executada")
        ]
        assert (source / FOLDER).is_dir()

        monkeypatch.setattr(execution, "rename_without_replacement", crash_after)
        with pytest.raises(KeyboardInterrupt):
            execution.resume(db, batch["execucao"], operator="ana")
        recovered = execution.recover(db, batch["execucao"])
        assert [item["estado"] for item in recovered["itens"]] == ["recuperada"]

        monkeypatch.setattr(execution, "rename_without_replacement", real)
        result = execution.resume(db, batch["execucao"], operator="ana")
        assert result["estado"] == "concluida"
        assert result["itens"]["concluida"] == 3
        assert not (source / FOLDER).exists()
        for path, body in {**FILES, **NESTED}.items():
            assert (source / _moved(path)).read_bytes() == body

        # A reversão parte do estado recuperado.
        undo = execution.reverse(db, batch["execucao"], operator="ana")
        done = execution.reverse(
            db, batch["execucao"], confirm=undo["confirmacao"], operator="ana"
        )
        assert {item["estado"] for item in done["itens"]} == {"confirmada"}
        assert (source / FOLDER).is_dir()


def test_reversal_keeps_a_folder_whose_subtree_changed(tmp_path):
    with open_catalog(tmp_path / "catalogo") as db:
        source, plan_id = _prepare_folder(db, tmp_path)
        result = _run(db, plan_id)
        late = source / FOLDER_TARGET / "2025" / "chegou depois.pdf"
        late.write_bytes(b"novo")
        undo = execution.reverse(db, result["execucao"], operator="ana")
        done = execution.reverse(
            db, result["execucao"], confirm=undo["confirmacao"], operator="ana"
        )
        codes = [(item["tipo"], item["codigo"]) for item in done["itens"]]
        assert codes == [
            ("mover_pasta", "subarvore_alterada"),
            ("criar_pasta", "pasta_nao_vazia"),
            ("criar_pasta", "pasta_nao_vazia"),
        ]
        assert late.exists() and not (source / FOLDER).exists()
        assert execution.status(db, result["execucao"])["revertidas"] == 0


def test_native_drive_item_inside_a_mirrored_folder_blocks_it(tmp_path, monkeypatch):
    mirrors = [
        {"caminho": tmp_path / "origem", "conta": "drive:111", "meu_drive": True}
    ]
    monkeypatch.setattr(roots, "drive_mirrors", lambda config_directory=None: mirrors)

    def native(source):
        (source / FOLDER / "2025" / "planilha.gsheet").write_text("{}")

    with open_catalog(tmp_path / "catalogo") as db:
        _, plan_id = _prepare_folder(db, tmp_path, setup=native)
        shown = execution.preview(db, plan_id)
        assert shown["bloqueadas"] == {"item_nativo_do_drive": 1}
        assert shown["total"] == 0
