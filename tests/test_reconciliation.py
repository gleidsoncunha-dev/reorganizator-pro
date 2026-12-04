import json
import os
import subprocess
import sys
from contextlib import contextmanager
from itertools import count
from pathlib import Path

import pytest

from reorganizator import inventory
from reorganizator.catalog import open_catalog
from reorganizator.inventory import import_map, resume_scan, start_scan


def test_cli_compares_catalog_observations_without_reopening_the_source(tmp_path):
    root = tmp_path / "origem"
    root.mkdir()
    for name in ("igual.txt", "alterado.txt", "antigo.txt", "credenciais.pfx"):
        (root / name).write_bytes(b"a")
    catalog = tmp_path / "catalogo"
    with open_catalog(catalog) as db:
        base = start_scan(db, root)
        resume_scan(db, base)
        (root / "antigo.txt").unlink()
        (root / "alterado.txt").write_bytes(b"bb")
        (root / "novo.txt").write_bytes(b"ccc")
        recent = start_scan(db, root.with_name("ORIGEM"))
        resume_scan(db, recent)

    root.rename(tmp_path / "origem-fora-do-ar")
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "reorganizator",
            "--catalogo",
            str(catalog),
            "comparar",
            str(base),
            str(recent),
        ],
        capture_output=True,
        cwd=Path(__file__).resolve().parents[1] / "src",
        check=True,
    )
    report = json.loads(result.stdout)
    assert report["estado_base"] == report["estado_recente"] == "completo"
    assert report["itens"] == {
        "novos_confirmados": 1,
        "sem_observacao_na_base": 0,
        "ausencias_confirmadas": 1,
        "ausencias_indeterminadas": 0,
        "metadados_alterados": 1,
        "metadados_sem_diferencas": 1,
    }
    assert b".txt" not in result.stdout and b".pfx" not in result.stdout


def test_failed_listing_and_unvisited_descendants_keep_absences_indeterminate(
    tmp_path, monkeypatch
):
    from reorganizator.reconciliation import compare_scans

    root = tmp_path / "origem"
    (root / "inacessivel").mkdir(parents=True)
    (root / "removida").mkdir()
    (root / "removida" / "filho.txt").write_bytes(b"d")
    (root / "inacessivel" / "presente.txt").write_bytes(b"a")
    (root / "inacessivel" / "nao_listado.txt").write_bytes(b"a")
    original = inventory.directory_entries

    @contextmanager
    def fail_mid_listing(path, *args):
        with original(path, *args) as entries:
            if path.name != "inacessivel":
                yield entries
                return

            def interrupted():
                yield next(entry for entry in entries if entry[8] == "presente.txt")
                raise PermissionError("acesso interrompido")

            yield interrupted()

    with open_catalog(tmp_path / "catalogo") as db:
        base = start_scan(db, root)
        resume_scan(db, base)
        (root / "removida" / "filho.txt").unlink()
        (root / "removida").rmdir()
        recent = start_scan(db, root)
        resume_scan(db, recent, directory_limit=1)
        calls = count(1)
        assert (
            resume_scan(db, recent, should_stop=lambda: next(calls) == 3) == "pausada"
        )
        with pytest.raises(ValueError):
            compare_scans(db, base, recent)
        with monkeypatch.context() as scope:
            scope.setattr(inventory, "directory_entries", fail_mid_listing)
            resume_scan(db, recent)
        report = compare_scans(db, base, recent)
        assert report["estado_recente"] == "parcial"
        assert report["itens"]["ausencias_confirmadas"] == 1
        assert report["itens"]["ausencias_indeterminadas"] == 3
        assert sum(report["itens"].values()) == 5
        recovered = start_scan(db, root)
        resume_scan(db, recovered)
        counts = compare_scans(db, recent, recovered)["itens"]
        assert counts["sem_observacao_na_base"] == 2
        assert counts["novos_confirmados"] == 0


def test_ntfs_metadata_change_is_observed_with_the_same_size_and_mtime(tmp_path):
    from reorganizator.reconciliation import compare_scans

    root = tmp_path / "origem"
    root.mkdir()
    filename = root / "amostra.txt"
    filename.write_bytes(b"a")
    original = filename.stat()
    with open_catalog(tmp_path / "catalogo") as db:
        base = start_scan(db, root)
        resume_scan(db, base)
        filename.write_bytes(b"b")
        os.utime(filename, ns=(original.st_atime_ns, original.st_mtime_ns))
        recent = start_scan(db, root)
        resume_scan(db, recent)
        counts = compare_scans(db, base, recent)["itens"]
        assert counts["metadados_alterados"] == 1
        assert counts["metadados_sem_diferencas"] == 0


def test_older_catalogs_do_not_gain_listing_evidence_and_sources_must_match(tmp_path):
    from reorganizator.reconciliation import compare_scans

    root = tmp_path / "origem"
    other_root = tmp_path / "outra-origem"
    for folder in (root, other_root):
        folder.mkdir()
    (root / "antigo.txt").write_bytes(b"a")
    catalog = tmp_path / "catalogo"
    with open_catalog(catalog) as db:
        base = start_scan(db, root)
        resume_scan(db, base)
        # Reconstitui a estrutura anterior à migração, com as observações já gravadas.
        db.execute("DROP INDEX hashes_by_fingerprint")
        for table in (
            "transfer_check_items",
            "transfer_checks",
            "execution_sync_checks",
            "execution_items",
            "journal",
            "executions",
            "deletion_conflicts",
            "deletion_reviews",
            "deletions",
        ):
            db.execute(f"DROP TABLE {table}")
        db.execute("ALTER TABLE plans DROP COLUMN deletion_fingerprint")
        db.execute("ALTER TABLE scan_runs DROP COLUMN root_profile")
        db.execute("ALTER TABLE scan_runs DROP COLUMN root_id")
        db.execute("DROP TABLE root_authorizations")
        db.execute("DROP TABLE roots")
        db.execute("DROP TABLE scan_listings")
        db.execute("DROP TABLE migration_sync_checks")
        db.execute("ALTER TABLE scan_runs DROP COLUMN root_volume")
        db.execute("ALTER TABLE scan_runs DROP COLUMN volume_profile")
        for column in ("volume_profile", "area_root", "area_identity"):
            db.execute(f"ALTER TABLE migration_lab DROP COLUMN {column}")
        db.execute("PRAGMA user_version = 6")

    (root / "antigo.txt").unlink()
    (root / "novo.txt").write_bytes(b"b")
    with open_catalog(catalog) as db:
        recent = start_scan(db, root)
        resume_scan(db, recent)
        counts = compare_scans(db, base, recent)["itens"]
        assert counts["sem_observacao_na_base"] == 1
        assert counts["novos_confirmados"] == 0
        assert counts["ausencias_confirmadas"] == 1

        different = start_scan(db, other_root)
        resume_scan(db, different)
        with pytest.raises(ValueError):
            compare_scans(db, base, different)
        # Mesmo caminho textual com outra identidade de pasta.
        db.execute(
            "UPDATE scan_runs SET source = ? WHERE id = ?", (str(root), different)
        )
        map_file = tmp_path / "mapa.txt"
        map_file.write_text(
            "Folder PATH listing\nVolume serial number is 0000-0000\n"
            "Z:\\\nNo subfolders exist\n",
            encoding="utf-8",
        )
        map_id = import_map(db, map_file)
        db.execute("UPDATE scan_runs SET policy_version = 9 WHERE id = ?", (recent,))
        for pair in (
            (base, base),
            (recent, base),
            (base, different),
            (base, map_id),
            (base, recent),
        ):
            with pytest.raises(ValueError):
                compare_scans(db, *pair)


def test_drive_scans_compare_by_account_when_the_folder_index_changes(
    tmp_path, monkeypatch
):
    """O cliente do Drive troca o índice da pasta a cada reinício."""
    import shutil

    from reorganizator.reconciliation import compare_scans

    root = tmp_path / "origem"
    root.mkdir()
    (root / "antigo.txt").write_bytes(b"a")
    label = {"valor": "drivefs:conta-a@exemplo.test - Google Drive"}
    monkeypatch.setattr(inventory, "drive_fs_label", lambda path: label["valor"])
    with open_catalog(tmp_path / "catalogo") as db:
        base = start_scan(db, root)
        resume_scan(db, base)
        shutil.rmtree(root)
        root.mkdir()
        (root / "novo.txt").write_bytes(b"b")
        recent = start_scan(db, root)
        resume_scan(db, recent)
        identities = {
            row[0]
            for row in db.execute(
                "SELECT root_identity FROM scan_runs WHERE id IN (?, ?)",
                (base, recent),
            )
        }
        assert len(identities) == 2
        counts = compare_scans(db, base, recent)["itens"]
        assert counts["novos_confirmados"] == 1
        assert counts["ausencias_confirmadas"] == 1

        label["valor"] = "drivefs:conta-b@exemplo.test - Google Drive"
        other_account = start_scan(db, root)
        resume_scan(db, other_account)
        with pytest.raises(ValueError):
            compare_scans(db, recent, other_account)

        label["valor"] = None
        local = start_scan(db, root)
        resume_scan(db, local)
        with pytest.raises(ValueError):
            compare_scans(db, recent, local)
