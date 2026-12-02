import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

from reorganizator.catalog import open_catalog
from reorganizator.planning import migration, migration_lab, simulation


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    return migration_lab.prepare_lab()


def _approve(lab):
    with open_catalog(lab["catalogo"]) as db:
        simulation.approve(
            db, lab["plano"], confirm=lab["revisao_plano"], operator="teste"
        )


def _execute(lab, ids, *, confirm=True):
    preview = migration.execute(lab["laboratorio"], lab["plano"], ids)
    if not confirm:
        return preview
    return migration.execute(
        lab["laboratorio"], lab["plano"], ids, confirm=preview["confirmacao"]
    )


def _paths(lab, position=0):
    item = lab["itens"][position]
    return (
        migration_lab.lab_path(lab["laboratorio"]) / "origem" / item["origem"],
        migration_lab.lab_path(lab["laboratorio"]) / "destino" / item["destino"],
    )


def _journal(lab):
    return migration.journal(lab["laboratorio"])["itens"]


def test_move_approved_files_then_reverse_batch(lab):
    ids = [item["operacao"] for item in lab["itens"]]
    source, destination = _paths(lab)
    original = source.read_bytes()
    with pytest.raises(ValueError, match="aprova"):
        _execute(lab, ids)
    _approve(lab)
    assert _execute(lab, ids, confirm=False)["operacoes"] == ids
    assert source.is_file() and not destination.exists() and not _journal(lab)
    with pytest.raises(ValueError, match="confirmação"):
        migration.execute(lab["laboratorio"], lab["plano"], ids, confirm="outro")
    result = _execute(lab, ids)
    assert all(item["estado"] == "confirmada" for item in result["itens"])
    assert not source.exists() and destination.read_bytes() == original
    moves = _journal(lab)
    assert moves[0]["sha256"] == hashlib.sha256(original).hexdigest()
    assert moves[0]["sincronizacao"] == "nao_se_aplica"
    move_ids = [item["id"] for item in moves]
    reverse = migration.reverse(lab["laboratorio"], move_ids)
    result = migration.reverse(
        lab["laboratorio"], move_ids, confirm=reverse["confirmacao"]
    )
    assert all(item["estado"] == "confirmada" for item in result["itens"])
    assert source.read_bytes() == original and not destination.exists()
    assert all(item["acao"] == "reverter" for item in _journal(lab)[len(ids) :])


@pytest.mark.parametrize("after_rename", [False, True])
def test_crash_recovers_by_identity_and_content(lab, monkeypatch, after_rename):
    _approve(lab)
    ids = [lab["itens"][0]["operacao"]]
    source, destination = _paths(lab)
    original = source.read_bytes()
    rename = migration.rename_without_replacement

    def interrupted(*args):
        database = Path(lab["catalogo"]) / "catalog.sqlite3"
        with closing(sqlite3.connect(database)) as reader:
            assert reader.execute("SELECT state FROM migration_journal").fetchone() == (
                "pendente",
            )
        if after_rename:
            rename(*args)
        raise KeyboardInterrupt

    with monkeypatch.context() as scope:
        scope.setattr(migration, "rename_without_replacement", interrupted)
        with pytest.raises(KeyboardInterrupt):
            _execute(lab, ids)

    result = migration.recover(lab["laboratorio"])["itens"]
    if after_rename:
        assert result[0]["estado"] == "recuperada"
        assert destination.read_bytes() == original and not source.exists()
    else:
        assert result[0]["estado"] == "nao_executada"
        assert source.read_bytes() == original and not destination.exists()
        with pytest.raises(ValueError, match="nova aprovação"):
            _execute(lab, ids)
        with open_catalog(lab["catalogo"]) as db:
            simulation.reject(db, lab["plano"], ids, operator="teste")
            preview = simulation.approve(db, lab["plano"], ids, operator="teste")
            simulation.approve(
                db,
                lab["plano"],
                ids,
                confirm=preview["revisao_plano"],
                operator="teste",
            )
        assert _execute(lab, ids)["itens"][0]["estado"] == "confirmada"
    assert not migration.recover(lab["laboratorio"])["itens"]


def test_destination_created_during_native_rename_is_never_overwritten(
    lab, monkeypatch
):
    _approve(lab)
    source, destination = _paths(lab)
    original = source.read_bytes()
    rename = migration.rename_without_replacement

    def race(*args):
        destination.write_bytes(b"concorrente")
        rename(*args)

    monkeypatch.setattr(migration, "rename_without_replacement", race)
    ids = [lab["itens"][0]["operacao"]]
    assert _execute(lab, ids)["itens"][0]["estado"] == "intervencao"
    assert (
        source.read_bytes() == original and destination.read_bytes() == b"concorrente"
    )


def test_reverse_refuses_occupied_path_and_modified_file(lab):
    _approve(lab)
    source, destination = _paths(lab)
    original = source.read_bytes()
    _execute(lab, [lab["itens"][0]["operacao"]])
    ids = [_journal(lab)[0]["id"]]
    reversal = migration.reverse(lab["laboratorio"], ids)
    source.write_bytes(b"novo item")
    result = migration.reverse(lab["laboratorio"], ids, confirm=reversal["confirmacao"])
    assert result["itens"][0]["estado"] == "bloqueada"
    assert source.read_bytes() == b"novo item" and destination.read_bytes() == original
    source.unlink()
    destination.write_bytes(b"alterado")
    result = migration.reverse(lab["laboratorio"], ids, confirm=reversal["confirmacao"])
    assert result["itens"][0]["estado"] == "bloqueada"
    assert not source.exists() and destination.read_bytes() == b"alterado"


def test_cli_only_moves_inside_a_registered_lab(tmp_path, monkeypatch):
    from test_classification import _command

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))

    def run(*args, check=True):
        result = subprocess.run(
            [sys.executable, "-m", "reorganizator", *map(str, args)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=check,
            env={
                **os.environ,
                "PYTHONPATH": str(Path("src").resolve()),
                "PYTHONUTF8": "1",
            },
        )
        return json.loads(result.stdout) if check else result

    unknown = run("laboratorio-migracao", "journal", "0" * 32, check=False)
    assert unknown.returncode == 1
    assert not list(tmp_path.glob("ReorganizatorLab-*"))
    lab = run("laboratorio-migracao", "preparar")
    _approve(lab)
    lab_id, plan_id = lab["laboratorio"], lab["plano"]
    operation_id = lab["itens"][0]["operacao"]
    preview = run(
        "laboratorio-migracao", "executar", lab_id, plan_id, "--operacoes", operation_id
    )
    assert preview["itens"][0]["origem"] == lab["itens"][0]["origem"]
    result = run(
        "laboratorio-migracao",
        "executar",
        lab_id,
        plan_id,
        "--operacoes",
        operation_id,
        "--confirmar",
        preview["confirmacao"],
    )
    assert result["itens"][0]["estado"] == "confirmada"
    assert (
        run("laboratorio-migracao", "journal", lab_id)["itens"][0]["estado"]
        == "confirmada"
    )
    assert _command(tmp_path, "laboratorio-migracao", "preparar", success=False)


def test_ui_shows_migration_and_reversal_in_operation_history(lab, qtbot):
    from test_interface import _window

    _approve(lab)
    operation_id = lab["itens"][0]["operacao"]
    entry_id = _execute(lab, [operation_id])["itens"][0]["id"]
    preview = migration.reverse(lab["laboratorio"], [entry_id])
    migration.reverse(lab["laboratorio"], [entry_id], confirm=preview["confirmacao"])

    window = _window(qtbot, Path(lab["catalogo"]).parent, None)
    operations = window.operations
    qtbot.waitUntil(lambda: operations.model.rowCount() > 0, timeout=10000)
    operations.view.setCurrentIndex(operations.model.index(0, 0))
    qtbot.waitUntil(
        lambda: "Migração confirmada" in operations.history.toPlainText(),
        timeout=4000,
    )
    assert "Reversão confirmada" in operations.history.toPlainText()


@pytest.mark.parametrize("after_rename", [False, True])
def test_recover_after_process_exit_without_cleanup(lab, after_rename):
    _approve(lab)
    operation = lab["itens"][0]["operacao"]
    preview = _execute(lab, [operation], confirm=False)
    source, destination = _paths(lab)
    original = source.read_bytes()
    script = """import os
import sys
from reorganizator.planning import migration

lab, plan, operation, token, after = sys.argv[1:]
rename = migration.rename_without_replacement

def interrupt(*args):
    if after == "True":
        rename(*args)
    os._exit(73)

migration.rename_without_replacement = interrupt
migration.execute(lab, int(plan), [int(operation)], confirm=token)
"""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            script,
            lab["laboratorio"],
            str(lab["plano"]),
            str(operation),
            preview["confirmacao"],
            str(after_rename),
        ],
        env={**os.environ, "PYTHONPATH": str(Path("src").resolve()), "PYTHONUTF8": "1"},
        capture_output=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 73, result.stderr
    assert [item["estado"] for item in _journal(lab)] == ["pendente"]
    expected = "recuperada" if after_rename else "nao_executada"
    assert migration.recover(lab["laboratorio"])["itens"][0]["estado"] == expected
    kept, absent = (destination, source) if after_rename else (source, destination)
    assert kept.read_bytes() == original and not absent.exists()


def test_forward_confirmation_rejects_substituted_destination_parent(lab):
    _approve(lab)
    source, destination = _paths(lab)
    ids = [lab["itens"][0]["operacao"]]
    preview = _execute(lab, ids, confirm=False)
    destination.parent.rename(destination.parent.with_name("Pasta anterior"))
    destination.parent.mkdir()
    with pytest.raises(ValueError, match="confirmação"):
        migration.execute(
            lab["laboratorio"], lab["plano"], ids, confirm=preview["confirmacao"]
        )
    assert source.is_file() and not destination.exists() and not _journal(lab)


def test_forward_blocks_modified_source_before_reading_its_bytes(lab, monkeypatch):
    from reorganizator.planning import migration_windows

    _approve(lab)
    source, destination = _paths(lab)
    source.write_bytes(b"conteudo diferente")
    reads = []

    def read_file(*args):
        reads.append(args)
        raise AssertionError("Nenhum conteúdo modificado pode ser lido.")

    monkeypatch.setattr(migration_windows.win32file, "ReadFile", read_file)
    assert (
        _execute(lab, [lab["itens"][0]["operacao"]])["itens"][0]["estado"]
        == "bloqueada"
    )
    assert not reads and not destination.exists() and not _journal(lab)


def test_exclusive_lab_lock_and_original_plan_binding(lab):
    with migration_lab.open_lab(lab["laboratorio"]) as (workspace, _, db):
        with pytest.raises(OSError):
            migration.journal(lab["laboratorio"])
        classification_id = db.execute(
            "SELECT classification_id FROM plans WHERE id = ?", (lab["plano"],)
        ).fetchone()[0]
        other = simulation.create_plan(
            db, classification_id, destination=workspace / "destino"
        )
        other_id = other["plano_id"]
        preview = simulation.approve(db, other_id, operator="teste")
        simulation.approve(
            db, other_id, confirm=preview["revisao_plano"], operator="teste"
        )
        operations = simulation.plan_page(db, other_id)["itens"]

    with pytest.raises(ValueError, match="fora das raízes"):
        migration.execute(lab["laboratorio"], other_id, [operations[0]["operacao"]])
    assert _paths(lab)[0].is_file() and not _journal(lab)


def test_junction_inside_lab_cannot_redirect_the_move(lab, tmp_path):
    _approve(lab)
    source, destination = _paths(lab)
    original = source.read_bytes()
    outside = tmp_path / "fora"
    outside.mkdir()
    sentinel = outside / "sentinela.txt"
    sentinel.write_bytes(b"preservar")
    destination.parent.rename(destination.parent.with_name("Destino anterior"))
    result = subprocess.run(
        ["cmd.exe", "/d", "/c", "mklink", "/J", str(destination.parent), str(outside)],
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    with pytest.raises(OSError, match="nova análise"):
        _execute(lab, [lab["itens"][0]["operacao"]])
    assert source.read_bytes() == original
    assert (
        list(outside.iterdir()) == [sentinel] and sentinel.read_bytes() == b"preservar"
    )
    assert not _journal(lab)


def test_prepare_rejects_a_file_replaced_before_inventory(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    resume = migration_lab.resume_scan

    def replace_then_scan(db, inventory):
        workspace = next(tmp_path.glob("ReorganizatorLab-*"))
        file = next((workspace / "origem").rglob("01-2026 - DAS.pdf"))
        substitute = file.with_suffix(".tmp")
        substitute.write_bytes(file.read_bytes())
        substitute.replace(file)
        resume(db, inventory)

    monkeypatch.setattr(migration_lab, "resume_scan", replace_then_scan)
    with pytest.raises(ValueError, match="identidade de um arquivo fictício"):
        migration_lab.prepare_lab()
    workspace = next(tmp_path.glob("ReorganizatorLab-*"))
    with pytest.raises(ValueError, match="identidade do laboratório"):
        migration.journal(workspace.name.removeprefix("ReorganizatorLab-"))


@pytest.fixture
def drive_lab(tmp_path, monkeypatch):
    # A suíte simula o volume do Drive numa pasta NTFS temporária.
    from reorganizator import inventory

    local = tmp_path / "local"
    drive = tmp_path / "drive"
    local.mkdir()
    drive.mkdir()
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    is_drive = lambda path: path.is_relative_to(drive)
    monkeypatch.setattr(migration_lab, "drive_fs_volume", is_drive)
    monkeypatch.setattr(inventory, "drive_fs_volume", is_drive)
    return migration_lab.prepare_lab(drive), drive, local


def test_drive_profile_keeps_catalog_local_and_tracks_sync(drive_lab):
    lab, drive, local = drive_lab
    area = drive / f"ReorganizatorLab-{lab['laboratorio']}"
    assert lab["perfil"] == "google_drive" and lab["area"] == str(area)
    assert Path(lab["catalogo"]).is_relative_to(local)
    assert sorted(path.name for path in area.iterdir()) == ["destino", "origem"]
    with pytest.raises(ValueError, match="journal"):
        migration.confirm_sync(lab["laboratorio"], result="confirmada", operator="op")

    _approve(lab)
    ids = [item["operacao"] for item in lab["itens"]]
    item = lab["itens"][0]
    source = area / "origem" / item["origem"]
    destination = area / "destino" / item["destino"]
    original = source.read_bytes()
    assert all(item["estado"] == "confirmada" for item in _execute(lab, ids)["itens"])
    assert not source.exists() and destination.read_bytes() == original
    report = migration.journal(lab["laboratorio"])
    assert report["perfil"] == "google_drive"
    assert {row["sincronizacao"] for row in report["itens"]} == {"pendente"}

    checked = migration.confirm_sync(
        lab["laboratorio"], result="confirmada", through=2, operator="op"
    )
    assert checked["ate"] == 2
    assert [row["sincronizacao"] for row in _journal(lab)] == [
        "confirmada",
        "confirmada",
        "pendente",
    ]
    moves = [row["id"] for row in _journal(lab)]
    preview = migration.reverse(lab["laboratorio"], moves)
    migration.reverse(lab["laboratorio"], moves, confirm=preview["confirmacao"])
    assert source.read_bytes() == original and not destination.exists()
    assert [row["sincronizacao"] for row in _journal(lab)][3:] == ["pendente"] * 3

    migration.confirm_sync(lab["laboratorio"], result="divergente", operator="op")
    assert {row["sincronizacao"] for row in _journal(lab)} == {"divergente"}
    migration.confirm_sync(lab["laboratorio"], result="confirmada", operator="op")
    assert {row["sincronizacao"] for row in _journal(lab)} == {"confirmada"}
    with pytest.raises(ValueError, match="ponto existente"):
        migration.confirm_sync(
            lab["laboratorio"], result="confirmada", through=99, operator="op"
        )


def test_drive_profile_requires_the_drive_volume(tmp_path, monkeypatch, drive_lab):
    lab, _, _ = drive_lab
    outside = tmp_path / "fora"
    outside.mkdir()
    with pytest.raises(ValueError, match="Google Drive"):
        migration_lab.prepare_lab(outside)
    assert not list(outside.iterdir())

    monkeypatch.setattr(migration_lab, "drive_fs_volume", lambda path: False)
    with pytest.raises(ValueError, match="Drive não confere"):
        migration.journal(lab["laboratorio"])


def test_drive_area_replaced_by_another_folder_is_refused(drive_lab):
    lab, drive, _ = drive_lab
    area = Path(lab["area"])
    area.rename(drive / "antiga")
    area.mkdir()
    with pytest.raises(ValueError, match="Drive não confere"):
        migration.journal(lab["laboratorio"])


def test_sync_check_only_applies_to_drive_labs(lab):
    _approve(lab)
    _execute(lab, [lab["itens"][0]["operacao"]])
    assert _journal(lab)[0]["sincronizacao"] == "nao_se_aplica"
    with pytest.raises(ValueError, match="só se aplica"):
        migration.confirm_sync(lab["laboratorio"], result="confirmada", operator="op")


def test_drive_scan_profile_is_refused_outside_the_drive(tmp_path):
    from reorganizator.inventory import start_scan

    source = tmp_path / "origem"
    source.mkdir()
    with open_catalog(tmp_path / "catalogo") as db:
        with pytest.raises(ValueError, match="perfil de volume"):
            start_scan(db, source, volume_profile="laboratorio_drive")
        with pytest.raises(ValueError, match="perfil de volume"):
            start_scan(db, source, volume_profile="outro")


def test_zero_links_are_accepted_only_on_the_drive_volume(tmp_path, monkeypatch):
    import win32file

    from reorganizator import windows

    file = tmp_path / "ficticio.txt"
    file.write_bytes(b"conteudo")
    with windows.path_handle(file, no_recall=True) as (handle, info):
        assert not windows.drive_fs_handle(handle)
        unlinked = (*info[:7], 0, *info[8:])
        with pytest.raises(windows.UnsafePathError):
            windows.file_fingerprint(handle, unlinked)
        monkeypatch.setattr(windows, "drive_fs_handle", lambda handle: True)
        assert windows.file_fingerprint(handle, unlinked) == windows.file_fingerprint(
            handle, win32file.GetFileInformationByHandle(handle)
        )
        linked_twice = (*info[:7], 2, *info[8:])
        with pytest.raises(windows.UnsafePathError):
            windows.file_fingerprint(handle, linked_twice)


def test_drive_fs_requires_fat32_remote_storage_without_hard_links():
    from reorganizator.windows import _drive_fs

    assert _drive_fs("FAT32", 0x106)
    assert not _drive_fs("FAT32", 0x006)
    assert not _drive_fs("NTFS", 0x106)
    assert not _drive_fs("FAT32", 0x106 | 0x00400000)
