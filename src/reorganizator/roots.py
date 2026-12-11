"""Perfil do volume e autorização de execução por raiz (SPEC §3 e §8.2).

Nada aqui escreve na raiz. A detecção lê metadados do volume, uma cópia da
configuração local do Google Drive para computador e a presença das pastas
temporárias que o cliente mantém no espelho.

A autorização é registrada por acréscimo em ``root_authorizations`` e guarda o
perfil, a conta do Drive, a identidade da pasta e o volume vistos naquele
momento. Se a conferência seguinte encontrar outro valor, a autorização deixa
de valer até o operador autorizar de novo.
"""

import os
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from .catalog import transaction
from .windows import (
    directory_handle,
    directory_identity,
    is_drive_fs,
    local_path,
    volume_facts,
    windows_key,
)

EXECUTABLE_PROFILES = ("ntfs_local", "drive_espelho")
RECOVERY_METHODS = ("backup_independente", "lixeira_drive", "outro")
DRIVE_TEMPORARY = frozenset({".tmp.drivedownload", ".tmp.driveupload"})
_DRIVE_CONFIG = "root_preference_sqlite.db"
_SNAPSHOT = ("profile", "drive_account", "identity", "volume")
_UNSET = object()


def drive_config_directory():
    base = os.environ.get("LOCALAPPDATA")
    return Path(base) / "Google" / "DriveFS" if base else None


def drive_mirrors(config_directory=None):
    """Pastas sincronizadas segundo a configuração local do Drive para computador.

    A base do cliente é copiada para uma pasta temporária antes da leitura, para
    não disputar travas com o cliente em execução. Retorna ``None`` quando a
    configuração não existe ou não pode ser lida, e a detecção trata o caso
    como dúvida.
    """
    directory = config_directory or drive_config_directory()
    if directory is None:
        return None
    source = Path(directory) / _DRIVE_CONFIG
    try:
        if not source.is_file():
            return None
        with tempfile.TemporaryDirectory(prefix="reorganizator-drivefs-") as temp:
            copy = Path(temp) / _DRIVE_CONFIG
            shutil.copyfile(source, copy)
            wal = source.with_name(_DRIVE_CONFIG + "-wal")
            if wal.is_file():
                shutil.copyfile(wal, copy.with_name(wal.name))
            with closing(sqlite3.connect(copy)) as db:
                rows = db.execute(
                    "SELECT last_seen_absolute_path, account_token, is_my_drive "
                    "FROM roots"
                ).fetchall()
    except OSError, sqlite3.Error:
        return None
    mirrors = []
    for path, account, my_drive in rows:
        try:
            mirrors.append(
                {
                    "caminho": local_path(path),
                    "conta": f"drive:{account}",
                    "meu_drive": bool(my_drive),
                }
            )
        except ValueError, TypeError:
            continue
    return mirrors


def _inside(path, base):
    path = windows_key(str(path)).rstrip("\\")
    base = windows_key(str(base)).rstrip("\\")
    return path == base or path.startswith(base + "\\")


def _temporary_hint(path):
    try:
        return any(
            (ancestor / name).is_dir()
            for ancestor in (path, *path.parents)
            for name in DRIVE_TEMPORARY
        )
    except OSError:
        return False


def detect_profile(path, *, facts=None, mirrors=_UNSET):
    """Perfil do volume da raiz, conforme a tabela da SPEC §3.

    Na dúvida, a raiz fica como NTFS local com ``indicio_sincronizacao`` e o
    operador declara se ela é sincronizada antes de autorizar a execução.
    """
    path = local_path(path)
    facts = volume_facts(path) if facts is None else facts
    result = {
        "perfil": "somente_leitura",
        "motivo": None,
        "conta_drive": None,
        "raiz_drive": None,
        "volume": facts["volume"],
        "contem_sincronizada": False,
        "indicio_sincronizacao": False,
    }
    file_system = facts["sistema_arquivos"]
    if facts["tipo_unidade"] == "rede":
        result["motivo"] = "unidade_de_rede"
    elif facts["tipo_unidade"] == "removivel":
        result["motivo"] = "unidade_removivel"
    elif facts["tipo_unidade"] != "fixa":
        result["motivo"] = "tipo_de_unidade_sem_suporte"
    elif file_system and is_drive_fs(file_system, facts["indicadores"]):
        result["perfil"] = "drive_streaming"
        result["motivo"] = "drive_streaming"
        if facts["rotulo"]:
            result["conta_drive"] = f"drivefs:{facts['rotulo']}"
    elif file_system != "NTFS":
        result["motivo"] = "sistema_de_arquivos_sem_identidade"
    elif not facts["volume"]:
        result["motivo"] = "volume_sem_nome"
    else:
        mirrors = drive_mirrors() if mirrors is _UNSET else mirrors
        for mirror in mirrors or ():
            if _inside(path, mirror["caminho"]):
                result.update(
                    perfil="drive_espelho",
                    motivo=(
                        "espelho_meu_drive"
                        if mirror["meu_drive"]
                        else "pasta_sincronizada_pelo_drive"
                    ),
                    conta_drive=mirror["conta"],
                    raiz_drive=str(mirror["caminho"]),
                )
                return result
        result["perfil"] = "ntfs_local"
        result["motivo"] = "ntfs_local"
        result["contem_sincronizada"] = any(
            _inside(mirror["caminho"], path) for mirror in mirrors or ()
        )
        result["indicio_sincronizacao"] = _temporary_hint(path)
    return result


def _effective(detection, declared_sync):
    """Aplica a declaração do operador sobre uma raiz NTFS local em dúvida."""
    if detection["perfil"] == "ntfs_local" and declared_sync == 1:
        return {
            **detection,
            "perfil": "drive_espelho",
            "motivo": "declarada_pelo_operador",
        }
    return detection


def _inspect(path):
    path = local_path(path)
    with directory_handle(path) as (_, info):
        identity = directory_identity(info)
    return path, identity, detect_profile(path)


def register_root(db, root, identity, detection):
    """Grava ou atualiza a raiz já validada. Deve rodar dentro de uma transação.

    Se a identidade da pasta mudou, a declaração de sincronização deixa de valer.
    """
    key = windows_key(str(root))
    existing = db.execute(
        "SELECT id, identity, declared_sync FROM roots WHERE path_key = ?", (key,)
    ).fetchone()
    declared = (
        existing["declared_sync"]
        if existing is not None and existing["identity"] == identity
        else None
    )
    current = _effective(detection, declared)
    values = (
        str(root),
        identity,
        current["volume"],
        current["perfil"],
        current["motivo"],
        current["conta_drive"],
        current["raiz_drive"],
        int(current["contem_sincronizada"]),
        int(current["indicio_sincronizacao"]),
        declared,
    )
    if existing is None:
        return db.execute(
            """
            INSERT INTO roots (path, identity, volume, profile, profile_reason,
                               drive_account, drive_root, contains_sync, sync_hint,
                               declared_sync, path_key)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (*values, key),
        ).lastrowid
    db.execute(
        """
        UPDATE roots SET path = ?, identity = ?, volume = ?, profile = ?,
               profile_reason = ?, drive_account = ?, drive_root = ?,
               contains_sync = ?, sync_hint = ?, declared_sync = ?,
               checked_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
        WHERE id = ?
        """,
        (*values, existing["id"]),
    )
    return existing["id"]


def _root(db, root_id):
    row = db.execute("SELECT * FROM roots WHERE id = ?", (root_id,)).fetchone()
    if row is None:
        raise ValueError("Raiz inexistente neste catálogo.")
    return row


def refresh_root(db, root_id):
    """Confere de novo, no disco, a identidade e o perfil de uma raiz registrada."""
    with transaction(db, write=False):
        row = _root(db, root_id)
    try:
        path, identity, detection = _inspect(row["path"])
    except OSError:
        raise ValueError(
            "A raiz não está acessível ou o caminho mudou. Confira a pasta."
        ) from None
    with transaction(db):
        register_root(db, path, identity, detection)
        return root_summary(db, _root(db, root_id))


def problems(row):
    """Impedimentos que a raiz tem para receber autorização de execução."""
    found = []
    if row["profile"] not in EXECUTABLE_PROFILES:
        found.append(f"perfil_{row['profile']}")
    if row["contains_sync"]:
        found.append("contem_pasta_sincronizada")
    if (
        row["profile"] == "ntfs_local"
        and row["sync_hint"]
        and row["declared_sync"] is None
    ):
        found.append("sincronizacao_a_declarar")
    return found


def _last_authorization(db, root_id):
    return db.execute(
        """
        SELECT * FROM root_authorizations
        WHERE root_id = ? AND action IN ('autorizar', 'revogar')
        ORDER BY id DESC LIMIT 1
        """,
        (root_id,),
    ).fetchone()


def execution_state(db, row):
    last = _last_authorization(db, row["id"])
    if last is None:
        return "nao_autorizada", last
    if last["action"] == "revogar":
        return "revogada", last
    if any(last[field] != row[field] for field in _SNAPSHOT) or problems(row):
        return "invalidada", last
    return "autorizada", last


def root_summary(db, row):
    state, last = execution_state(db, row)
    authorized = last is not None and last["action"] == "autorizar"
    return {
        "id": row["id"],
        "caminho": row["path"],
        "perfil": row["profile"],
        "motivo": row["profile_reason"],
        "conta_drive": row["drive_account"],
        "raiz_drive": row["drive_root"],
        "volume": row["volume"],
        "contem_sincronizada": bool(row["contains_sync"]),
        "indicio_sincronizacao": bool(row["sync_hint"]),
        "sincronizacao_declarada": (
            None if row["declared_sync"] is None else bool(row["declared_sync"])
        ),
        "execucao": state,
        "impedimentos": problems(row),
        "recuperacao": last["recovery"] if authorized else None,
        "nota_recuperacao": last["note"] if authorized else None,
        "operador": last["operator"] if last is not None else None,
        "decidido_em_utc": last["created_at"] if last is not None else None,
        "conferida_em_utc": row["checked_at"],
    }


def get_root(db, root_id):
    with transaction(db, write=False):
        return root_summary(db, _root(db, root_id))


def list_roots(db):
    with transaction(db, write=False):
        rows = db.execute("SELECT * FROM roots ORDER BY path_key").fetchall()
        return [root_summary(db, row) for row in rows]


def _operator(operator):
    if not operator or not operator.strip():
        raise ValueError("Informe o operador.")
    return operator.strip()


def _record(db, row, action, operator, *, recovery=None, note=None, synchronized=None):
    db.execute(
        """
        INSERT INTO root_authorizations (root_id, action, profile, drive_account,
                                         identity, volume, recovery, note,
                                         synchronized, operator)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            row["id"],
            action,
            row["profile"],
            row["drive_account"],
            row["identity"],
            row["volume"],
            recovery,
            note,
            synchronized,
            operator,
        ),
    )


def authorize_execution(db, root_id, *, recovery, note=None, operator):
    """Autoriza a execução na raiz depois de conferi-la de novo no disco.

    O operador informa como recuperará os arquivos se algo der errado (SPEC
    §8.2). ``lixeira_drive`` só vale para o espelho, e ``outro`` exige descrição.
    """
    operator = _operator(operator)
    note = note.strip() if note and note.strip() else None
    if recovery not in RECOVERY_METHODS:
        raise ValueError("Escolha como os arquivos serão recuperados.")
    if recovery == "outro" and note is None:
        raise ValueError("Descreva a forma de recuperação escolhida.")
    refresh_root(db, root_id)
    with transaction(db):
        row = _root(db, root_id)
        found = problems(row)
        if found:
            raise ValueError("A raiz não aceita execução: " + ", ".join(found) + ".")
        if recovery == "lixeira_drive" and row["profile"] != "drive_espelho":
            raise ValueError("A lixeira do Drive só vale para pasta espelhada.")
        if execution_state(db, row)[0] == "autorizada":
            raise ValueError("A raiz já está autorizada para execução.")
        _record(db, row, "autorizar", operator, recovery=recovery, note=note)
        return root_summary(db, row)


def revoke_execution(db, root_id, *, operator):
    operator = _operator(operator)
    with transaction(db):
        row = _root(db, root_id)
        last = _last_authorization(db, root_id)
        if last is None or last["action"] != "autorizar":
            raise ValueError("A raiz não tem autorização de execução a revogar.")
        _record(db, row, "revogar", operator)
        return root_summary(db, row)


def declare_sync(db, root_id, synchronized, *, operator):
    """Registra se uma raiz NTFS local em dúvida é sincronizada pelo Drive.

    A configuração do cliente prevalece: uma raiz detectada no espelho não aceita
    declaração. Declarar muda o perfil efetivo e invalida a autorização anterior.
    """
    operator = _operator(operator)
    with transaction(db, write=False):
        row = _root(db, root_id)
    try:
        path, identity, detection = _inspect(row["path"])
    except OSError:
        raise ValueError(
            "A raiz não está acessível ou o caminho mudou. Confira a pasta."
        ) from None
    if detection["perfil"] != "ntfs_local":
        raise ValueError("O perfil desta raiz foi detectado e não aceita declaração.")
    value = int(bool(synchronized))
    with transaction(db):
        # A primeira gravação atualiza a identidade. A declaração vale para a pasta
        # conferida agora, e a segunda aplica o perfil efetivo.
        register_root(db, path, identity, detection)
        db.execute("UPDATE roots SET declared_sync = ? WHERE id = ?", (value, root_id))
        register_root(db, path, identity, detection)
        row = _root(db, root_id)
        _record(db, row, "declarar_sincronizacao", operator, synchronized=value)
        return root_summary(db, row)


def check_execution(db, root_id):
    """Exige raiz autorizada, conferida no disco agora. Usada pelo executor."""
    summary = refresh_root(db, root_id)
    if summary["execucao"] != "autorizada":
        raise PermissionError(
            f"Raiz sem autorização de execução vigente ({summary['execucao']})."
        )
    return summary


def authorized_now(db, root_id):
    """Confere só no catálogo se a autorização segue vigente.

    O executor chama ``check_execution`` no início do lote e esta função entre
    uma operação e outra, para perceber uma revogação sem reler o disco.
    """
    return execution_state(db, _root(db, root_id))[0] == "autorizada"


def containing_root(db, path):
    """Raiz registrada mais específica que contém ``path``, ou ``None``."""
    key = windows_key(str(path)).rstrip("\\")
    best = None
    for row in db.execute("SELECT * FROM roots"):
        root_key = row["path_key"].rstrip("\\")
        if (key == root_key or key.startswith(root_key + "\\")) and (
            best is None or len(root_key) > len(best["path_key"].rstrip("\\"))
        ):
            best = row
    return best
