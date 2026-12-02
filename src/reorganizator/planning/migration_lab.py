"""Laboratório persistente criado com arquivos fictícios em NTFS local."""

import msvcrt
import os
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

import ntsecuritycon
import win32con
import win32file

from ..catalog import open_catalog, transaction
from ..classification.config import load_revision
from ..classification.service import classify_inventory
from ..inventory import resume_scan, start_scan
from ..windows import (
    DIRECTORY,
    NONLOCAL_ATTRIBUTES,
    create_private_directory,
    current_user_sid,
    directory_handle,
    directory_identity,
    file_fingerprint,
    local_ntfs,
    local_path,
    path_handle,
    verify_private_permissions,
)
from . import simulation
from .migration_windows import stable_identity
from .paths import MAX_PATH_UNITS, target_problems, utf16_units

_LOCK = "migracao.lock"


def lab_path(lab_id):
    try:
        if UUID(lab_id).hex != lab_id:
            raise ValueError
    except TypeError, ValueError, AttributeError:
        raise ValueError(
            "Informe o identificador hexadecimal do laboratório."
        ) from None
    return local_path(Path(os.environ["LOCALAPPDATA"]) / f"ReorganizatorLab-{lab_id}")


def _directory_id(path):
    with directory_handle(path, require_local=True) as (_, info):
        return directory_identity(info)


def lab_file(workspace, area, relative):
    if area not in ("origem", "destino") or target_problems(relative):
        raise ValueError("O caminho do laboratório é inválido ou protegido.")
    path = workspace / area / relative
    if utf16_units(str(path)) > MAX_PATH_UNITS:
        raise ValueError("O caminho excede o limite do laboratório.")
    return path


def prepare_lab():
    lab_id = uuid4().hex
    workspace = lab_path(lab_id)
    if not local_ntfs(workspace):
        raise ValueError("O laboratório exige um volume NTFS local fixo.")
    user = current_user_sid()
    with directory_handle(workspace.parent, require_local=True):
        create_private_directory(workspace, user, exist_ok=False)
    with directory_handle(workspace, win32con.READ_CONTROL, require_local=True) as (
        handle,
        info,
    ):
        verify_private_permissions(handle, user, directory=True)
        workspace_identity = directory_identity(info)
        source, destination = workspace / "origem", workspace / "destino"
        for path in (source, destination):
            path.mkdir()
        lock = workspace / _LOCK
        with lock.open("xb"):
            pass
        with path_handle(lock, no_recall=True) as (_, lock_info):
            lock_identity = directory_identity(lock_info)

        entity = source / "00041 - EXEMPLO"
        files = entity / "FISCAL"
        fixtures = {}
        with directory_handle(source, require_local=True):
            entity.mkdir()
            with directory_handle(entity, require_local=True):
                files.mkdir()
                with directory_handle(files, require_local=True):
                    for month in range(1, 4):
                        path = files / f"{month:02}-2026 - DAS.pdf"
                        content = f"Documento fictício {month}\n".encode()
                        with path.open("xb") as output:
                            output.write(content)
                            output.flush()
                            os.fsync(output.fileno())
                            handle = msvcrt.get_osfhandle(output.fileno())
                            fingerprint, _ = file_fingerprint(
                                handle, win32file.GetFileInformationByHandle(handle)
                            )
                        fixtures[path.relative_to(source).as_posix()] = (
                            stable_identity(fingerprint),
                            sha256(content).hexdigest(),
                        )

        catalog = workspace / "catalogo"
        create_private_directory(catalog, user, exist_ok=False)
        with directory_handle(catalog, require_local=True), open_catalog(catalog) as db:
            inventory = start_scan(db, source)
            resume_scan(db, inventory)
            register = workspace / "cadastro.yaml"
            with register.open("x", encoding="utf-8") as output:
                output.write(
                    "clientes:\n"
                    "  - {id: exemplo, codigo: '00041', tipo: PJ,"
                    " nome: FICTICIA, status: ativo}\n"
                    "vinculos:\n"
                    f"  - {{inventario: {inventory}, prefixo: '00041 - EXEMPLO',"
                    " cliente: exemplo, evidencia: laboratorio}\n"
                )
            classification = classify_inventory(
                db, inventory, load_revision(register_path=register)
            )
            plan = simulation.create_plan(
                db, classification["classificacao_id"], destination=destination
            )
            plan_id = plan["plano_id"]
            with directory_handle(destination, require_local=True):
                (destination / "Conferência").mkdir()
            for item in simulation.plan_page(db, plan_id)["itens"]:
                simulation.adjust(
                    db,
                    plan_id,
                    item["operacao"],
                    f"Conferência/{Path(item['origem']).name}",
                    operator="laboratório",
                )
            plan = simulation.plan_page(db, plan_id)
            items = plan["itens"]
            if len(items) != 3 or any(item["situacao"] != "liberada" for item in items):
                raise ValueError("Não foi possível preparar o plano fictício.")
            with transaction(db):
                rows = db.execute(
                    "SELECT id, source, source_token FROM operations WHERE plan_id = ?",
                    (plan_id,),
                )
                for row in rows:
                    fixture = fixtures.get(row["source"])
                    if (
                        fixture is None
                        or not row["source_token"]
                        or (stable_identity(row["source_token"]) != fixture[0])
                    ):
                        raise ValueError(
                            "A identidade de um arquivo fictício mudou no preparo."
                        )
                    db.execute(
                        "INSERT INTO migration_fixture_files VALUES (?, ?)",
                        (row["id"], fixture[1]),
                    )
                db.execute(
                    "INSERT INTO migration_lab VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        lab_id,
                        workspace_identity,
                        _directory_id(source),
                        _directory_id(destination),
                        lock_identity,
                        plan_id,
                    ),
                )
    return {
        "laboratorio": lab_id,
        "catalogo": str(catalog),
        "plano": plan["plano_id"],
        "revisao_plano": plan["revisao_plano"],
        "itens": [
            {key: item[key] for key in ("operacao", "origem", "destino")}
            for item in items
        ],
    }


@contextmanager
def open_lab(lab_id):
    workspace = lab_path(lab_id)
    catalog = workspace / "catalogo"
    if not local_ntfs(workspace):
        raise ValueError("O laboratório exige um volume NTFS local fixo.")
    with directory_handle(workspace, win32con.READ_CONTROL, require_local=True) as (
        handle,
        info,
    ):
        verify_private_permissions(handle, current_user_sid(), directory=True)
        with (
            path_handle(
                workspace / _LOCK,
                ntsecuritycon.FILE_READ_DATA,
                share_read=False,
                share_write=False,
                no_recall=True,
                strict_missing=True,
            ) as (_, lock_info),
            directory_handle(catalog, require_local=True),
            open_catalog(catalog) as db,
        ):
            lab = db.execute(
                "SELECT * FROM migration_lab WHERE id = ?", (lab_id,)
            ).fetchone()
            if (
                lab is None
                or directory_identity(info) != lab["directory_identity"]
                or directory_identity(lock_info) != lab["lock_identity"]
                or lock_info[0] & (DIRECTORY | NONLOCAL_ATTRIBUTES)
                or lock_info[7] != 1
            ):
                raise ValueError("A identidade do laboratório não confere.")
            db.execute("PRAGMA synchronous = EXTRA")
            yield workspace, lab, db
