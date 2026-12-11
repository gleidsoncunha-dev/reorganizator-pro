import sqlite3
from contextlib import ExitStack, closing, contextmanager
from importlib.resources import files

import win32con

from .windows import (
    DIRECTORY,
    create_private_directory,
    current_user_sid,
    directory_handle,
    local_path,
    path_handle,
    verify_private_permissions,
)

_DATABASE = "catalog.sqlite3"
_APPLICATION_ID = 0x5250524F
_MIGRATIONS = (
    "001_inventory.sql",
    "002_classification.sql",
    "003_planning.sql",
    "004_interface.sql",
    "005_suggestion_reviews.sql",
    "006_migration_journal.sql",
    "007_scan_listings.sql",
    "008_drive_lab.sql",
    "009_drive_scope.sql",
    "010_roots.sql",
    "011_executions.sql",
    "012_deletions.sql",
    "013_transfer_checks.sql",
    "014_transfers.sql",
)


@contextmanager
def transaction(db, *, write=True):
    db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
    try:
        yield
        db.execute("COMMIT")
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise


@contextmanager
def open_catalog(directory):
    directory = local_path(directory)
    if any((parent / ".git").exists() for parent in (directory, *directory.parents)):
        raise PermissionError("Escolha uma pasta de catálogo fora de repositórios Git.")

    user_sid = current_user_sid()
    create_private_directory(directory, user_sid)
    database = directory / _DATABASE
    with directory_handle(directory, win32con.READ_CONTROL) as (handle, _):
        verify_private_permissions(handle, user_sid, directory=True)
        with ExitStack() as handles:
            for suffix in ("", "-journal", "-wal", "-shm"):
                path = directory / (_DATABASE + suffix)
                try:
                    handle, info = handles.enter_context(
                        path_handle(path, win32con.READ_CONTROL)
                    )
                except FileNotFoundError:
                    continue
                if info[0] & DIRECTORY or info[7] != 1:
                    raise PermissionError(
                        "Arquivo do catálogo com tipo ou vínculo inesperado."
                    )
                verify_private_permissions(handle, user_sid)
                if suffix in ("-wal", "-shm"):
                    raise ValueError(
                        "Catálogo em WAL. Use uma base com journal tradicional."
                    )
                if not suffix:
                    with path.open("rb") as source:
                        if 2 in source.read(20)[18:20]:
                            raise ValueError(
                                "Catálogo em WAL. Use uma base com journal tradicional."
                            )

            # Mantenha a pasta protegida aberta. O SQLite precisa poder remover o journal.
        with closing(sqlite3.connect(database, autocommit=True)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            _migrate(db)
            yield db


def _migrate(db):
    with transaction(db):
        version = db.execute("PRAGMA user_version").fetchone()[0]
        application_id = db.execute("PRAGMA application_id").fetchone()[0]
        empty = not (
            application_id
            or version
            or db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone()
        )
        if not empty and not (
            application_id == _APPLICATION_ID and 1 <= version <= len(_MIGRATIONS)
        ):
            raise ValueError("Catálogo incompatível com esta edição.")
        if empty:
            db.execute(f"PRAGMA application_id = {_APPLICATION_ID}")
        for number, name in enumerate(_MIGRATIONS[version:], version + 1):
            migration = files(__package__).joinpath("migrations", name)
            for statement in migration.read_text(encoding="utf-8-sig").split(";"):
                if statement.strip():
                    db.execute(statement)
            db.execute(f"PRAGMA user_version = {number}")
