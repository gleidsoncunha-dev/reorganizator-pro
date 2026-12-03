import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

from reorganizator import roots
from reorganizator.catalog import open_catalog
from reorganizator.inventory import register_root_path, resume_scan, start_scan
from reorganizator.roots import (
    authorize_execution,
    check_execution,
    declare_sync,
    detect_profile,
    drive_mirrors,
    get_root,
    list_roots,
    refresh_root,
    revoke_execution,
)

NTFS = {
    "tipo_unidade": "fixa",
    "sistema_arquivos": "NTFS",
    "indicadores": 0x3E72EFF,
    "rotulo": None,
    "volume": "\\\\?\\Volume{00000000-0000-0000-0000-000000000000}\\",
}


@pytest.fixture(autouse=True)
def no_drive_client(monkeypatch):
    """Sem cliente do Drive por padrão. Cada teste declara os espelhos que usa."""
    monkeypatch.setattr(roots, "drive_mirrors", lambda config_directory=None: [])


def _mirror(path, *, account="111", my_drive=True):
    return {"caminho": Path(path), "conta": f"drive:{account}", "meu_drive": my_drive}


@pytest.mark.parametrize(
    ("facts", "profile", "reason"),
    [
        ({**NTFS, "tipo_unidade": "rede"}, "somente_leitura", "unidade_de_rede"),
        ({**NTFS, "tipo_unidade": "removivel"}, "somente_leitura", "unidade_removivel"),
        (
            {**NTFS, "tipo_unidade": "outra"},
            "somente_leitura",
            "tipo_de_unidade_sem_suporte",
        ),
        (
            {
                **NTFS,
                "sistema_arquivos": "FAT32",
                "indicadores": 0x106,
                "rotulo": "Conta",
            },
            "drive_streaming",
            "drive_streaming",
        ),
        (
            {**NTFS, "sistema_arquivos": "exFAT", "indicadores": 0x6},
            "somente_leitura",
            "sistema_de_arquivos_sem_identidade",
        ),
        ({**NTFS, "volume": None}, "somente_leitura", "volume_sem_nome"),
        (NTFS, "ntfs_local", "ntfs_local"),
    ],
)
def test_profile_follows_the_volume_table(tmp_path, facts, profile, reason):
    detection = detect_profile(tmp_path, facts=facts, mirrors=[])
    assert (detection["perfil"], detection["motivo"]) == (profile, reason)
    if profile == "drive_streaming":
        assert detection["conta_drive"] == "drivefs:Conta"


def test_mirror_comes_from_the_drive_configuration(tmp_path):
    mirror = tmp_path / "GoogleDrive" / "Conta"
    inside = mirror / "Clientes"
    inside.mkdir(parents=True)

    detection = detect_profile(inside, facts=NTFS, mirrors=[_mirror(mirror)])
    assert detection["perfil"] == "drive_espelho"
    assert detection["motivo"] == "espelho_meu_drive"
    assert detection["conta_drive"] == "drive:111"
    assert detection["raiz_drive"] == str(mirror)

    # A comparação ignora a caixa, como o Windows.
    upper = Path(str(inside).upper())
    assert detect_profile(upper, facts=NTFS, mirrors=[_mirror(mirror)])["perfil"] == (
        "drive_espelho"
    )
    computer = detect_profile(
        inside, facts=NTFS, mirrors=[_mirror(mirror, my_drive=False)]
    )
    assert computer["motivo"] == "pasta_sincronizada_pelo_drive"

    # Prefixo de nome não é pasta interna.
    sibling = tmp_path / "GoogleDrive" / "Conta-antiga"
    sibling.mkdir()
    assert detect_profile(sibling, facts=NTFS, mirrors=[_mirror(mirror)])["perfil"] == (
        "ntfs_local"
    )

    around = detect_profile(tmp_path, facts=NTFS, mirrors=[_mirror(mirror)])
    assert around["perfil"] == "ntfs_local"
    assert around["contem_sincronizada"]


def test_drive_temporary_folders_are_only_a_hint(tmp_path):
    mirror = tmp_path / "espelho"
    (mirror / ".tmp.drivedownload").mkdir(parents=True)
    (mirror / "Pasta").mkdir()
    detection = detect_profile(mirror / "Pasta", facts=NTFS, mirrors=None)
    assert detection["perfil"] == "ntfs_local"
    assert detection["indicio_sincronizacao"]
    assert not detect_profile(tmp_path, facts=NTFS, mirrors=None)[
        "indicio_sincronizacao"
    ]


def _drive_config(directory, rows, *, wal=False):
    """Cria uma configuração fictícia do cliente. Com ``wal``, devolve a conexão
    aberta: as linhas ficam só no WAL, como no cliente em execução."""
    directory.mkdir(parents=True, exist_ok=True)
    database = directory / "root_preference_sqlite.db"
    db = sqlite3.connect(database)
    if wal:
        db.execute("PRAGMA journal_mode = WAL")
        db.execute("PRAGMA wal_autocheckpoint = 0")
    db.execute(
        """
        CREATE TABLE roots (root_id INTEGER PRIMARY KEY, metadata BLOB,
            media_id TEXT NOT NULL, title TEXT NOT NULL, root_path TEXT NOT NULL,
            account_token TEXT NOT NULL, sync_type INTEGER NOT NULL,
            destination INTEGER NOT NULL, medium INTEGER NOT NULL,
            state INTEGER NOT NULL, one_shot BOOL NOT NULL,
            is_my_drive BOOL NOT NULL, doc_id TEXT NOT NULL,
            last_seen_absolute_path TEXT NOT NULL)
        """
    )
    db.executemany(
        "INSERT INTO roots VALUES (?, NULL, 'm', ?, ?, ?, 1, 1, 1, 2, 0, ?, 'd', ?)",
        rows,
    )
    db.commit()
    if wal:
        return database, db
    db.close()
    return database, None


def test_reads_mirrors_from_a_copy_of_the_drive_configuration(tmp_path, monkeypatch):
    monkeypatch.undo()
    config = tmp_path / "DriveFS"
    database, _ = _drive_config(
        config,
        [
            (1, "Conta", "GoogleDrive\\Conta", "111", 1, "C:\\GoogleDrive\\Conta"),
            (2, "Fotos", "Fotos", "222", 0, "D:\\Fotos"),
            (3, "Inválida", "x", "333", 1, "\\\\servidor\\pasta"),
        ],
    )
    before = database.stat().st_mtime_ns
    mirrors = drive_mirrors(config)
    assert [(str(m["caminho"]), m["conta"], m["meu_drive"]) for m in mirrors] == [
        ("C:\\GoogleDrive\\Conta", "drive:111", True),
        ("D:\\Fotos", "drive:222", False),
    ]
    assert database.stat().st_mtime_ns == before
    assert drive_mirrors(tmp_path / "sem-cliente") is None
    (tmp_path / "corrompida").mkdir()
    (tmp_path / "corrompida" / "root_preference_sqlite.db").write_bytes(b"x" * 512)
    assert drive_mirrors(tmp_path / "corrompida") is None


def test_reads_rows_still_in_the_drive_wal(tmp_path, monkeypatch):
    monkeypatch.undo()
    config = tmp_path / "DriveFS"
    rows = [(1, "Conta", "GoogleDrive\\Conta", "111", 1, "C:\\GoogleDrive\\Conta")]
    _, client = _drive_config(config, rows, wal=True)
    with closing(client):
        assert (config / "root_preference_sqlite.db-wal").stat().st_size > 0
        assert [m["conta"] for m in drive_mirrors(config)] == ["drive:111"]


def _root(tmp_path, name="origem"):
    folder = tmp_path / name
    folder.mkdir()
    (folder / "documento.txt").write_bytes(b"x")
    return folder


def test_authorization_records_recovery_and_can_be_revoked(tmp_path):
    folder = _root(tmp_path)
    with open_catalog(tmp_path / "catalogo") as db:
        root_id = register_root_path(db, folder)
        summary = get_root(db, root_id)
        assert summary["perfil"] == "ntfs_local"
        assert summary["execucao"] == "nao_autorizada"
        assert summary["impedimentos"] == []
        with pytest.raises(PermissionError):
            check_execution(db, root_id)

        with pytest.raises(ValueError, match="recuperados"):
            authorize_execution(db, root_id, recovery="nenhuma", operator="ana")
        with pytest.raises(ValueError, match="Descreva"):
            authorize_execution(db, root_id, recovery="outro", note=" ", operator="ana")
        with pytest.raises(ValueError, match="lixeira do Drive"):
            authorize_execution(db, root_id, recovery="lixeira_drive", operator="ana")
        with pytest.raises(ValueError, match="operador"):
            authorize_execution(
                db, root_id, recovery="backup_independente", operator=""
            )

        summary = authorize_execution(
            db, root_id, recovery="backup_independente", operator="ana"
        )
        assert summary["execucao"] == "autorizada"
        assert summary["recuperacao"] == "backup_independente"
        assert summary["operador"] == "ana"
        with pytest.raises(ValueError, match="já está autorizada"):
            authorize_execution(
                db, root_id, recovery="backup_independente", operator="ana"
            )
        assert check_execution(db, root_id)["execucao"] == "autorizada"

        assert revoke_execution(db, root_id, operator="ana")["execucao"] == "revogada"
        with pytest.raises(ValueError, match="revogar"):
            revoke_execution(db, root_id, operator="ana")
        with pytest.raises(PermissionError):
            check_execution(db, root_id)
        actions = [
            row["action"]
            for row in db.execute("SELECT action FROM root_authorizations ORDER BY id")
        ]
        assert actions == ["autorizar", "revogar"]
        # Registrar de novo o mesmo caminho, com outra caixa, reaproveita a raiz.
        assert register_root_path(db, Path(str(folder).upper())) == root_id
    assert sorted(path.name for path in folder.iterdir()) == ["documento.txt"]


def test_authorization_lapses_when_profile_or_folder_changes(tmp_path, monkeypatch):
    folder = _root(tmp_path)
    with open_catalog(tmp_path / "catalogo") as db:
        root_id = register_root_path(db, folder)
        authorize_execution(db, root_id, recovery="backup_independente", operator="ana")

        monkeypatch.setattr(roots, "drive_mirrors", lambda: [_mirror(folder)])
        summary = refresh_root(db, root_id)
        assert summary["perfil"] == "drive_espelho"
        assert summary["execucao"] == "invalidada"
        with pytest.raises(PermissionError):
            check_execution(db, root_id)
        summary = authorize_execution(
            db, root_id, recovery="lixeira_drive", operator="ana"
        )
        assert summary["execucao"] == "autorizada"

        # Outra conta do Drive no mesmo caminho também invalida.
        monkeypatch.setattr(
            roots, "drive_mirrors", lambda: [_mirror(folder, account="999")]
        )
        assert refresh_root(db, root_id)["execucao"] == "invalidada"

        monkeypatch.setattr(roots, "drive_mirrors", list)
        authorize_execution(db, root_id, recovery="backup_independente", operator="ana")
        # A pasta foi trocada por outra com o mesmo nome.
        (folder / "documento.txt").unlink()
        folder.rmdir()
        folder.mkdir()
        assert refresh_root(db, root_id)["execucao"] == "invalidada"

        folder.rmdir()
        with pytest.raises(ValueError, match="acessível"):
            refresh_root(db, root_id)


def test_read_only_profiles_refuse_authorization(tmp_path, monkeypatch):
    folder = _root(tmp_path)
    with open_catalog(tmp_path / "catalogo") as db:
        root_id = register_root_path(db, folder)
        for facts in (
            {**NTFS, "tipo_unidade": "rede"},
            {**NTFS, "sistema_arquivos": "FAT32", "indicadores": 0x106},
        ):
            monkeypatch.setattr(roots, "volume_facts", lambda path, f=facts: f)
            with pytest.raises(ValueError, match="perfil_"):
                authorize_execution(
                    db, root_id, recovery="backup_independente", operator="ana"
                )
        assert db.execute("SELECT count(*) FROM root_authorizations").fetchone()[0] == 0


def test_root_around_a_mirror_cannot_be_authorized(tmp_path, monkeypatch):
    folder = _root(tmp_path)
    monkeypatch.setattr(roots, "drive_mirrors", lambda: [_mirror(folder / "Drive")])
    with open_catalog(tmp_path / "catalogo") as db:
        root_id = register_root_path(db, folder)
        assert get_root(db, root_id)["impedimentos"] == ["contem_pasta_sincronizada"]
        with pytest.raises(ValueError, match="contem_pasta_sincronizada"):
            authorize_execution(
                db, root_id, recovery="backup_independente", operator="ana"
            )


def test_operator_declares_a_doubtful_root(tmp_path, monkeypatch):
    monkeypatch.setattr(roots, "drive_mirrors", lambda: None)
    mirror = tmp_path / "espelho"
    (mirror / ".tmp.driveupload").mkdir(parents=True)
    folder = _root(mirror, "Pasta")
    with open_catalog(tmp_path / "catalogo") as db:
        root_id = register_root_path(db, folder)
        summary = get_root(db, root_id)
        assert summary["impedimentos"] == ["sincronizacao_a_declarar"]
        with pytest.raises(ValueError, match="sincronizacao_a_declarar"):
            authorize_execution(
                db, root_id, recovery="backup_independente", operator="ana"
            )

        summary = declare_sync(db, root_id, True, operator="ana")
        assert (summary["perfil"], summary["motivo"]) == (
            "drive_espelho",
            "declarada_pelo_operador",
        )
        assert summary["conta_drive"] is None
        authorize_execution(db, root_id, recovery="lixeira_drive", operator="ana")

        summary = declare_sync(db, root_id, False, operator="ana")
        assert summary["perfil"] == "ntfs_local"
        assert summary["sincronizacao_declarada"] is False
        assert summary["execucao"] == "invalidada"
        assert (
            authorize_execution(
                db, root_id, recovery="backup_independente", operator="ana"
            )["execucao"]
            == "autorizada"
        )

        # A configuração do cliente prevalece sobre a declaração.
        monkeypatch.setattr(roots, "drive_mirrors", lambda: [_mirror(mirror)])
        with pytest.raises(ValueError, match="não aceita declaração"):
            declare_sync(db, root_id, False, operator="ana")
        summary = refresh_root(db, root_id)
        assert summary["motivo"] == "espelho_meu_drive"
        assert summary["conta_drive"] == "drive:111"
        assert summary["execucao"] == "invalidada"


def test_scan_records_the_root_and_skips_drive_temporary_folders(tmp_path, monkeypatch):
    mirror = tmp_path / "espelho"
    for name in (".tmp.drivedownload", ".tmp.driveupload", "Clientes"):
        (mirror / name).mkdir(parents=True)
    (mirror / ".tmp.drivedownload" / "parcial.tmp").write_bytes(b"x")
    (mirror / "Clientes" / "nota.txt").write_bytes(b"x")
    monkeypatch.setattr(roots, "drive_mirrors", lambda: [_mirror(mirror)])
    with open_catalog(tmp_path / "catalogo") as db:
        run_id = start_scan(db, mirror)
        resume_scan(db, run_id)
        run = db.execute("SELECT * FROM scan_runs WHERE id = ?", (run_id,)).fetchone()
        assert run["root_profile"] == "drive_espelho"
        assert list_roots(db)[0]["id"] == run["root_id"]
        paths = {row["path"] for row in db.execute("SELECT path FROM items")}
        assert paths == {"Clientes", "Clientes/nota.txt"}
        excluded = dict(
            db.execute(
                "SELECT reason, total FROM scan_counts WHERE run_id = ? "
                "AND category = 'exclusoes'",
                (run_id,),
            ).fetchall()
        )
        assert excluded == {"temporario_do_drive": 2}

    # Fora do espelho, as mesmas pastas são inventariadas.
    monkeypatch.setattr(roots, "drive_mirrors", list)
    with open_catalog(tmp_path / "outro-catalogo") as db:
        run_id = start_scan(db, mirror)
        resume_scan(db, run_id)
        paths = {row["path"] for row in db.execute("SELECT path FROM items")}
        assert ".tmp.driveupload" in paths


def test_cli_registers_lists_and_authorizes_roots(tmp_path):
    folder = _root(tmp_path)
    env = {
        **os.environ,
        "PYTHONPATH": str(Path("src").resolve()),
        "PYTHONUTF8": "1",
        # Sem configuração do Drive: a detecção não depende da estação.
        "LOCALAPPDATA": str(tmp_path / "appdata"),
    }

    def command(*args):
        result = subprocess.run(
            [sys.executable, "-m", "reorganizator", "--catalogo", str(tmp_path / "cat")]
            + list(args),
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    registered = command("raizes", "registrar", str(folder))
    assert registered["perfil"] == "ntfs_local"
    authorized = command(
        "raizes",
        "autorizar",
        str(registered["id"]),
        "--recuperacao",
        "outro",
        "--nota",
        "Cópia em disco externo",
    )
    assert authorized["execucao"] == "autorizada"
    assert authorized["nota_recuperacao"] == "Cópia em disco externo"
    listed = command("raizes", "listar")["raizes"]
    assert [(r["caminho"], r["execucao"]) for r in listed] == [
        (str(folder), "autorizada")
    ]
    assert command("raizes", "revogar", str(registered["id"]))["execucao"] == "revogada"
