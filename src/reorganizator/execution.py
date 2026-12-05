"""Execução de planos aprovados em raízes autorizadas (SPEC §8).

Executa ``criar_pasta``, ``mover_pasta``, ``mover_arquivo``,
``transferir_arquivo``, ``excluir_arquivo`` e ``excluir_pasta_vazia``. Entre
volumes diferentes, o arquivo é copiado, conferido por SHA-256 e só então a
origem vai para a Lixeira. As pastas a criar vêm das dependências das operações
aprovadas do lote. Antes de mover uma pasta, o executor confere a subárvore
inteira contra a última varredura. As exclusões, aprovadas à parte, vão sempre
para a Lixeira do Windows e só contam como feitas quando a origem sumiu e a
entrada da Lixeira existe com a mesma identidade. Cada escrita segue o
modelo do laboratório: revalidação no disco, intenção gravada no journal com
COMMIT durável, a ação pelo handle já conferido e a confirmação depois de
reler a identidade. Uma interrupção deixa a intenção ``pendente``, e a
recuperação decide o que aconteceu sem mover nada.

O lote é revalidado inteiro antes de começar, mostra uma prévia com código de
confirmação e grava um manifesto fora das raízes. Uma trava por raiz, na pasta
do catálogo, impede dois lotes ao mesmo tempo na mesma raiz.
"""

import json
import os
from contextlib import ExitStack, contextmanager
from datetime import UTC
from hashlib import sha256
from pathlib import Path, PurePosixPath
from uuid import uuid4

import ntsecuritycon
import pywintypes
import win32con
import win32file

from . import recycle, roots
from .catalog import transaction
from .classification.review import review_mark
from .inventory import POLICY_VERSION, protection_reason
from .planning import simulation
from .planning.migration_windows import (
    RenameError,
    delete_empty_directory,
    is_absent,
    rename_without_replacement,
    stable_identity,
    verify_directory,
    verify_name,
)
from .planning.paths import join
from .windows import (
    DIRECTORY,
    NONLOCAL_ATTRIBUTES,
    REPARSE_POINT,
    UnsafePathError,
    copy_file_times,
    create_private_directory,
    current_user_sid,
    directory_handle,
    directory_identity,
    file_fingerprint,
    local_path,
    path_handle,
    valid_component,
    windows_key,
)

DEFAULT_BATCH = 500
MAX_BATCH = 5000
TOKEN_LENGTH = 16
# Representações de itens nativos do Google Workspace e atalhos do Drive.
NATIVE_DRIVE = frozenset(
    {
        ".gdoc",
        ".gsheet",
        ".gslides",
        ".gdraw",
        ".gform",
        ".gjam",
        ".gmap",
        ".gsite",
        ".gtable",
        ".gshortcut",
    }
)
ITEM_STATES = (
    "pendente",
    "concluida",
    "ja_existia",
    "bloqueada",
    "falhou",
    "cancelada",
)
_DONE = ("confirmada", "recuperada")
_OPEN = ("pendente", "intervencao")
_NOW = "strftime('%Y-%m-%dT%H:%M:%fZ', 'now')"
_WINDOWS_CODES = {
    5: "acesso_negado",
    32: "arquivo_em_uso",
    33: "arquivo_em_uso",
    80: "destino_ocupado",
    145: "pasta_nao_vazia",
    183: "destino_ocupado",
}
_REPARSE_KINDS = frozenset({"juncao", "link_simbolico", "ponto_reanalise"})
_MOVES = ("mover_pasta", "mover_arquivo", "transferir_arquivo")
_DELETES = ("excluir_arquivo", "excluir_pasta_vazia")
_KINDS = ("criar_pasta", *_MOVES, *_DELETES)
_ITEM_FIELDS = (
    "kind",
    "operation_id",
    "approval_id",
    "operation_fingerprint",
    "source",
    "destination",
    "source_fingerprint",
    "bytes",
    "dependencies",
    "deletion_id",
    "deletion_approval_id",
)


class Refused(OSError):
    """Recusa do executor com código estável para o journal e a interface."""

    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _code(error, default="verificacao_recusada"):
    if isinstance(error, Refused):
        return error.code
    windows = getattr(error, "windows_code", None)
    if windows is not None:
        return _WINDOWS_CODES.get(windows, f"win32_{windows}")
    if isinstance(error, FileNotFoundError):
        return "caminho_ausente"
    if isinstance(error, PermissionError):
        return "acesso_negado"
    return default


def _operator(operator):
    if not operator or not operator.strip():
        raise ValueError("Informe o operador.")
    return operator.strip()


def _limit(limit):
    if not 1 <= limit <= MAX_BATCH:
        raise ValueError(f"Use um lote de 1 a {MAX_BATCH} operações.")
    return limit


def _durable(db):
    db.execute("PRAGMA synchronous = EXTRA")


# Raízes, travas e âncoras ----------------------------------------------------


def _plan_roots(db, plan):
    run = db.execute(
        "SELECT root_id FROM scan_runs WHERE id = ?", (plan["inventory_id"],)
    ).fetchone()
    if run is None or run["root_id"] is None:
        raise ValueError(
            "A varredura do plano não tem raiz registrada. Varra a origem de novo."
        )
    destination = roots.containing_root(db, plan["destination_root"])
    if destination is None:
        raise ValueError("Registre e autorize a raiz que contém o destino do plano.")
    return run["root_id"], destination["id"]


def _checked(db, root_id):
    try:
        return roots.check_execution(db, root_id)
    except PermissionError as error:
        raise ValueError(str(error)) from None


def _anchor(db, root_id):
    row = db.execute("SELECT path, identity FROM roots WHERE id = ?", (root_id,))
    row = row.fetchone()
    return local_path(row["path"]), row["identity"]


def _directory(path, anchor, access=0, *, share_final_write=False):
    # A identidade da raiz só é conferida se ela estiver no caminho percorrido.
    if anchor[0] != path and anchor[0] not in path.parents:
        raise Refused("fora_da_raiz")
    return directory_handle(
        path,
        access,
        expected_root=anchor,
        require_local=True,
        share_final_write=share_final_write,
    )


def _mirrored(db, root_ids):
    marks = ", ".join("?" for _ in root_ids)
    return bool(
        db.execute(
            f"""
            SELECT 1 FROM roots WHERE id IN ({marks}) AND profile = 'drive_espelho'
            """,
            tuple(root_ids),
        ).fetchone()
    )


# Subárvore de mover_pasta -------------------------------------------------------


def _folder_metadata(info):
    return f"{info[3].astimezone(UTC).isoformat()}:{info[0]}"


def _catalog_subtree(db, run_id, relative, mirror):
    """Subárvore da pasta na última varredura, por caminho relativo à pasta.

    Recusa o que o executor não consegue conferir no disco: ponto de nova
    análise, pasta cuja listagem falhou, arquivo sem impressão digital e, no
    espelho, item nativo do Drive. Itens excluídos pela política não estão no
    catálogo; a conferência no disco os encontra pelo nome.
    """
    prefix = relative + "/"
    rows = db.execute(
        """
        SELECT i.path, i.kind, i.size, i.modified_at, i.attributes, i.fingerprint,
               l.path IS NOT NULL AS listed
        FROM items AS i
        LEFT JOIN scan_listings AS l ON l.run_id = i.run_id AND l.path = i.path
        WHERE i.run_id = ? AND (i.path = ? OR (i.path >= ? AND i.path < ?))
        ORDER BY i.path
        """,
        # Em BINARY, "pasta/" <= descendente < "pasta0", porque "0" sucede "/".
        (run_id, relative, prefix, relative + "0"),
    ).fetchall()
    if not rows or rows[0]["path"] != relative or rows[0]["kind"] != "diretorio":
        raise Refused("origem_alterada")
    entries, size = {}, 0
    for row in rows:
        name = row["path"][len(prefix) :] if row["path"] != relative else ""
        if row["kind"] in _REPARSE_KINDS:
            raise Refused("ponto_reanalise_na_subarvore")
        if mirror and PurePosixPath(row["path"]).suffix.casefold() in NATIVE_DRIVE:
            raise Refused("item_nativo_do_drive")
        if row["kind"] == "diretorio":
            if not row["listed"]:
                raise Refused("acesso_incerto")
            entries[name] = ("diretorio", f"{row['modified_at']}:{row['attributes']}")
            continue
        if not row["fingerprint"]:
            raise Refused("identidade_nao_confirmada")
        entries[name] = ("arquivo", row["fingerprint"])
        size += row["size"] or 0
    digest = sha256(
        json.dumps(sorted(entries.items()), ensure_ascii=False).encode()
    ).hexdigest()
    return {
        "entries": entries,
        "fingerprint": f"subarvore:{digest}",
        "items": len(entries) - 1,
        "bytes": size,
    }


def _verify_subtree(folder, anchor, subtree, mirror):
    """Enumera a pasta no disco e compara com a varredura, sem abrir conteúdo.

    Contagem, nomes exatos, impressões digitais dos arquivos e metadados das
    pastas precisam coincidir. Retorna a identidade da pasta.
    """
    expected = subtree["entries"]
    identity, seen, pending = None, 0, [""]
    try:
        while pending:
            relative = pending.pop()
            path = folder.joinpath(*relative.split("/")) if relative else folder
            with _directory(path, anchor) as (_, info):
                if not relative:
                    identity = directory_identity(info)
                if expected.get(relative) != ("diretorio", _folder_metadata(info)):
                    raise Refused("subarvore_alterada")
                seen += 1
                try:
                    listing = list(win32file.FindFilesIterator(str(path / "*")))
                except pywintypes.error:
                    raise Refused("acesso_incerto") from None
            for attributes, *_, name, _ in listing:
                if name in (".", ".."):
                    continue
                directory = bool(attributes & DIRECTORY)
                if protection_reason(name, directory=directory) or (
                    mirror and name.casefold() in roots.DRIVE_TEMPORARY
                ):
                    raise Refused("ramo_excluido")
                if attributes & REPARSE_POINT:
                    raise Refused("ponto_reanalise_na_subarvore")
                if not valid_component(name):
                    raise Refused("subarvore_alterada")
                child = f"{relative}/{name}" if relative else name
                if directory:
                    pending.append(child)
                    continue
                if expected.get(child, ("",))[0] != "arquivo":
                    raise Refused("subarvore_alterada")
                with path_handle(
                    path / name, share_write=False, no_recall=True, strict_missing=True
                ) as (handle, file_info):
                    observed, _ = file_fingerprint(handle, file_info)
                if observed != expected[child][1]:
                    raise Refused("subarvore_alterada")
                seen += 1
    except UnsafePathError:
        raise Refused("acesso_incerto") from None
    except FileNotFoundError, NotADirectoryError:
        raise Refused("subarvore_alterada") from None
    if seen != len(expected):
        raise Refused("subarvore_alterada")
    return identity


@contextmanager
def _locks(db, root_ids):
    """Trava exclusiva por raiz. O Windows a libera se o processo terminar."""
    folder = simulation.catalog_directory(db) / "travas"
    create_private_directory(folder, current_user_sid())
    with ExitStack() as stack:
        for root_id in sorted(set(root_ids)):
            path = folder / f"raiz-{root_id}.lock"
            try:
                handle = win32file.CreateFile(
                    str(path),
                    win32con.GENERIC_READ | win32con.GENERIC_WRITE,
                    0,
                    None,
                    win32con.OPEN_ALWAYS,
                    win32con.FILE_ATTRIBUTE_NORMAL,
                    None,
                )
            except pywintypes.error as error:
                if error.winerror in (32, 33):
                    raise ValueError(
                        "Outra execução está em andamento nesta raiz."
                    ) from None
                raise OSError("Não foi possível criar a trava da raiz.") from None
            stack.callback(handle.Close)
        yield


def _execution_roots(execution):
    return execution["source_root_id"], execution["destination_root_id"]


def _unresolved(db, root_ids):
    marks = ", ".join("?" for _ in root_ids)
    row = db.execute(
        f"""
        SELECT id, state FROM executions
        WHERE state IN ('em_andamento', 'pausada')
          AND (source_root_id IN ({marks}) OR destination_root_id IN ({marks}))
        ORDER BY started_at LIMIT 1
        """,
        (*root_ids, *root_ids),
    ).fetchone()
    if row is not None:
        raise ValueError(
            f"O lote {row['id']} está {row['state'].replace('_', ' ')}. "
            "Retome ou cancele esse lote antes de iniciar outro."
        )
    row = db.execute(
        f"""
        SELECT j.execution_id FROM journal AS j
        JOIN executions AS e ON e.id = j.execution_id
        WHERE j.state IN ('pendente', 'intervencao')
          AND (e.source_root_id IN ({marks}) OR e.destination_root_id IN ({marks}))
        LIMIT 1
        """,
        (*root_ids, *root_ids),
    ).fetchone()
    if row is not None:
        raise ValueError(
            f"O lote {row['execution_id']} tem tentativas sem conclusão. "
            "Use recuperar antes de iniciar outro."
        )


# Prévia ------------------------------------------------------------------------


def _check_plan(db, plan):
    if plan["verification"] != "disco":
        raise ValueError("Só planos conferidos no disco podem ser executados.")
    if plan["policy_version"] != POLICY_VERSION:
        raise ValueError(
            "A varredura do plano usa outra política de exclusões. Varra de novo."
        )
    if plan["review_mark"] != review_mark(db, plan["classification_id"]):
        raise ValueError(
            "Há revisões de sugestões posteriores ao plano. Gere um novo plano."
        )


def _executed(db, operation_id):
    return db.execute(
        """
        SELECT 1 FROM journal AS j
        WHERE j.operation_id = ? AND j.action = 'executar'
          AND j.state IN ('confirmada', 'recuperada')
          AND NOT EXISTS (
              SELECT 1 FROM journal AS r
              WHERE r.reverses = j.id AND r.state IN ('confirmada', 'recuperada')
          )
        """,
        (operation_id,),
    ).fetchone()


def _deleted(db, deletion_id):
    return db.execute(
        """
        SELECT 1 FROM journal AS j
        WHERE j.deletion_id = ? AND j.action = 'executar'
          AND j.state IN ('confirmada', 'recuperada')
          AND NOT EXISTS (
              SELECT 1 FROM journal AS r
              WHERE r.reverses = j.id AND r.state IN ('confirmada', 'recuperada')
          )
        """,
        (deletion_id,),
    ).fetchone()


_DELETION_CANDIDATES = """
    SELECT d.id, d.path, d.kind, d.reason, d.kept, d.evidence, d.bytes, d.state,
           d.fingerprint, d.source_token, i.fingerprint AS item_fingerprint,
           r.id AS approval_id, r.action AS review_action,
           r.deletion_fingerprint AS reviewed_fingerprint
    FROM deletions AS d
    JOIN plans AS p ON p.id = d.plan_id
    JOIN items AS i ON i.run_id = p.inventory_id AND i.path = d.path
    LEFT JOIN deletion_reviews AS r ON r.id = (
        SELECT max(id) FROM deletion_reviews WHERE deletion_id = d.id
    )
    WHERE d.plan_id = ?
    ORDER BY d.id
"""


def _capacity_problem(path, size):
    """Recusa antecipada pela configuração da Lixeira do volume (SPEC §8.5).

    A mesma regra roda de novo dentro do receptor, imediatamente antes da
    exclusão.
    """
    return recycle.fit_problem(path, size)


def _empty_folder_identity(folder, anchor):
    """Identidade da pasta, conferida vazia por enumeração completa."""
    try:
        with _directory(folder, anchor) as (_, info):
            identity = directory_identity(info)
            try:
                listing = win32file.FindFilesIterator(str(folder / "*"))
                if any(entry[8] not in (".", "..") for entry in listing):
                    raise Refused("pasta_nao_vazia")
            except pywintypes.error:
                raise Refused("acesso_incerto") from None
    except UnsafePathError:
        raise Refused("origem_alterada") from None
    except NotADirectoryError:
        raise Refused("origem_alterada") from None
    return identity


def _deletion_rows(db, plan, wanted, mirrors, source_anchor):
    rows = db.execute(_DELETION_CANDIDATES, (plan["id"],)).fetchall()
    if wanted is not None and wanted - {row["id"] for row in rows}:
        raise ValueError("A seleção contém exclusões que não pertencem ao plano.")
    eligible, blocked = [], []
    for row in rows:
        if wanted is not None and row["id"] not in wanted:
            continue
        approved = (
            row["review_action"] == "aprovar"
            and row["reviewed_fingerprint"] == row["fingerprint"]
        )
        executed = _deleted(db, row["id"])
        if wanted is None and (executed or not approved):
            continue
        source = local_path(join(plan["source_root"], row["path"]))
        identity = row["item_fingerprint"]
        if executed:
            reason = "ja_executada"
        elif not approved:
            reason = "sem_aprovacao_valida"
        elif row["state"] != "liberada":
            reason = "bloqueada_na_revalidacao"
        elif row["kind"] == "excluir_arquivo" and (
            not identity or row["source_token"] != identity
        ):
            reason = "identidade_nao_confirmada"
        elif any(mirrors) and source.suffix.casefold() in NATIVE_DRIVE:
            reason = "item_nativo_do_drive"
        else:
            reason = _capacity_problem(source, row["bytes"])
        if reason is None and row["kind"] == "excluir_pasta_vazia":
            # A pasta ainda tem conteúdo antes dos movimentos do lote; aqui só a
            # identidade é fixada. O vazio é conferido na hora de excluir.
            try:
                with _directory(source, source_anchor) as (_, info):
                    identity = directory_identity(info)
            except (OSError, ValueError) as error:
                reason = _code(error, "acesso_incerto")
        if reason is None:
            eligible.append((row, source, identity))
        else:
            blocked.append((row["id"], reason))
    return eligible, blocked


_CANDIDATES = """
    SELECT o.id, o.source, o.kind, o.target, o.bytes, o.source_token, o.dependencies,
           o.state, o.fingerprint, i.fingerprint AS item_fingerprint,
           r.id AS approval_id, r.action AS review_action,
           r.operation_fingerprint AS reviewed_fingerprint
    FROM operations AS o
    JOIN plans AS p ON p.id = o.plan_id
    JOIN items AS i ON i.run_id = p.inventory_id AND i.path = o.source
    LEFT JOIN reviews AS r ON r.id = (
        SELECT max(id) FROM reviews
        WHERE operation_id = o.id AND action IN ('aprovar', 'rejeitar')
    )
    WHERE o.plan_id = ?
    ORDER BY o.id
"""


def _free_space(path):
    try:
        return win32file.GetDiskFreeSpaceEx(str(local_path(path).anchor))[0]
    except pywintypes.error:
        return None


def _transfer_problem(plan, row, free, reserved):
    """Bloqueios próprios da transferência entre volumes, já na prévia."""
    if row["kind"] == "diretorio":
        # A SPEC só prevê transferir arquivos. Pasta inteira entre volumes fica
        # bloqueada; os arquivos dela podem ir um a um.
        return "pasta_entre_volumes", reserved
    size = row["bytes"] or 0
    problem = _capacity_problem(
        local_path(join(plan["source_root"], row["source"])), size
    )
    if problem is not None:
        return problem, reserved
    if free is None or reserved + size > free:
        return "espaco_insuficiente_no_destino", reserved
    return None, reserved + size


def _root_view(summary):
    return {
        "id": summary["id"],
        "caminho": summary["caminho"],
        "perfil": summary["perfil"],
        "conta_drive": summary["conta_drive"],
    }


def _build(
    db, plan_id, operation_ids, limit, source_root, destination_root, deletion_ids=None
):
    """Monta o lote dentro da transação de escrita atual."""
    fingerprint = simulation._revalidate(db, plan_id)
    plan = simulation._plan(db, plan_id)
    _check_plan(db, plan)
    wanted = None if operation_ids is None else set(operation_ids)
    rows = db.execute(_CANDIDATES, (plan_id,)).fetchall()
    if wanted is not None and wanted - {row["id"] for row in rows}:
        raise ValueError("A seleção contém operações que não pertencem ao plano.")
    if wanted is not None and deletion_ids is None:
        # Uma seleção só de movimentações não leva exclusões junto.
        deletion_ids = ()

    mirrors = [
        root["perfil"] == "drive_espelho" for root in (source_root, destination_root)
    ]
    same_root = source_root["id"] == destination_root["id"]
    common = None
    # Entre volumes diferentes o arquivo é transferido: copiado, conferido por
    # SHA-256 e só então a origem vai para a Lixeira (SPEC §8.4).
    across = source_root["volume"] != destination_root["volume"]
    if source_root["volume"] is None or destination_root["volume"] is None:
        common = "volume_sem_identidade"
    elif all(mirrors) and source_root["conta_drive"] != destination_root["conta_drive"]:
        common = "entre_contas_do_drive"
    free = _free_space(plan["destination_root"]) if across else None
    reserved = 0
    crossing = not same_root and mirrors[0] != mirrors[1]
    source_anchor = _anchor(db, source_root["id"])
    subtrees = {}

    eligible, blocked = [], []
    for row in rows:
        if wanted is not None and row["id"] not in wanted:
            continue
        approved = (
            row["review_action"] == "aprovar"
            and row["reviewed_fingerprint"] == row["fingerprint"]
        )
        executed = _executed(db, row["id"])
        if wanted is None and (executed or not approved):
            # Sem seleção, o lote reúne só o que está aprovado e ainda não foi feito.
            continue
        if executed:
            reason = "ja_executada"
        elif not approved:
            reason = "sem_aprovacao_valida"
        elif row["state"] != "liberada":
            reason = "bloqueada_na_revalidacao"
        elif row["kind"] == "arquivo" and (
            not row["item_fingerprint"]
            or row["source_token"] != (row["item_fingerprint"])
        ):
            reason = "identidade_nao_confirmada"
        elif any(mirrors) and Path(row["source"]).suffix.casefold() in NATIVE_DRIVE:
            reason = "item_nativo_do_drive"
        else:
            reason = common
        if reason is None and across:
            reason, reserved = _transfer_problem(plan, row, free, reserved)
        if reason is None and row["kind"] == "diretorio" and len(eligible) < limit:
            # A pasta vai com todo o conteúdo: a subárvore inteira é conferida
            # no catálogo e no disco já na prévia (SPEC §8.4). As que ficam fora
            # do lote são conferidas no lote delas.
            try:
                subtree = _catalog_subtree(
                    db, plan["inventory_id"], row["source"], any(mirrors)
                )
                _verify_subtree(
                    local_path(join(plan["source_root"], row["source"])),
                    source_anchor,
                    subtree,
                    any(mirrors),
                )
                subtrees[row["id"]] = subtree
            except (OSError, ValueError) as error:
                reason = _code(error, "acesso_incerto")
        if reason is None:
            eligible.append(row)
        else:
            blocked.append((row["id"], reason))
    removals, removals_blocked = _deletion_rows(
        db,
        plan,
        None if deletion_ids is None else set(deletion_ids),
        mirrors,
        source_anchor,
    )
    # As movimentações ocupam o lote primeiro; as exclusões vêm depois delas.
    remaining = max(0, len(eligible) + len(removals) - limit)
    eligible = eligible[:limit]
    removals = removals[: limit - len(eligible)]

    folders = {}
    for row in eligible:
        for dependency in json.loads(row["dependencies"]):
            folders.setdefault(windows_key(dependency), dependency)

    def absolute_key(relative):
        return windows_key(join(plan["destination_root"], relative))

    items = []
    for key, folder in sorted(
        folders.items(), key=lambda pair: (pair[1].count("/"), pair[0])
    ):
        parent = folder.rpartition("/")[0]
        items.append(
            {
                "kind": "criar_pasta",
                "operation_id": None,
                "approval_id": None,
                "operation_fingerprint": None,
                "source": None,
                "destination": join(plan["destination_root"], folder),
                "source_fingerprint": None,
                "bytes": None,
                "dependencies": [absolute_key(parent)]
                if parent and windows_key(parent) in folders
                else [],
                "deletion_id": None,
                "deletion_approval_id": None,
            }
        )
    # Ordem fixa da SPEC §8.3: pastas a criar, pastas movidas e arquivos.
    for row in sorted(eligible, key=lambda row: row["kind"] != "diretorio"):
        subtree = subtrees.get(row["id"])
        items.append(
            {
                "kind": (
                    "mover_pasta"
                    if subtree is not None
                    else "transferir_arquivo"
                    if across
                    else "mover_arquivo"
                ),
                "operation_id": row["id"],
                "approval_id": row["approval_id"],
                "operation_fingerprint": row["fingerprint"],
                "source": join(plan["source_root"], row["source"]),
                "destination": join(plan["destination_root"], row["target"]),
                "source_fingerprint": row["item_fingerprint"]
                if subtree is None
                else subtree["fingerprint"],
                "bytes": row["bytes"] if subtree is None else subtree["bytes"],
                "dependencies": [
                    absolute_key(dependency)
                    for dependency in json.loads(row["dependencies"])
                ],
                "contained": None if subtree is None else subtree["items"],
                "deletion_id": None,
                "deletion_approval_id": None,
            }
        )
    # Exclusões por último: arquivos e depois pastas, das mais fundas às mais rasas.
    sid = current_user_sid()
    for row, source, identity in sorted(
        removals,
        key=lambda entry: (
            entry[0]["kind"] == "excluir_pasta_vazia",
            -entry[0]["path"].count("/"),
            entry[0]["path"],
        ),
    ):
        items.append(
            {
                "kind": row["kind"],
                "operation_id": None,
                "approval_id": None,
                "operation_fingerprint": row["fingerprint"],
                "source": str(source),
                "destination": str(recycle.bin_folder(source, sid)),
                "source_fingerprint": identity,
                "bytes": row["bytes"],
                "dependencies": [],
                "deletion_id": row["id"],
                "deletion_approval_id": row["approval_id"],
                "reason": row["reason"],
                "kept": row["kept"],
                "transferred": (
                    json.loads(row["evidence"])["destino"]
                    if row["reason"] == "origem_ja_transferida"
                    else None
                ),
            }
        )

    code = sha256(
        json.dumps(
            [
                plan_id,
                fingerprint,
                plan["deletion_fingerprint"],
                source_root["id"],
                destination_root["id"],
                [[item[field] for field in _ITEM_FIELDS] for item in items],
                blocked,
                removals_blocked,
            ],
            ensure_ascii=False,
        ).encode()
    ).hexdigest()[:TOKEN_LENGTH]
    reasons = {}
    for _, reason in (*blocked, *removals_blocked):
        reasons[reason] = reasons.get(reason, 0) + 1
    moves = [item for item in items if item["kind"] in _MOVES]
    transfers = [item for item in moves if item["kind"] == "transferir_arquivo"]
    removed = [item for item in items if item["kind"] in _DELETES]
    risks = {"atravessa_sincronizacao": len(moves)} if crossing and moves else {}
    if removed and mirrors[0]:
        # No espelho, a exclusão local também manda o item à lixeira do Drive.
        risks["exclusao_no_espelho"] = len(removed)
    by_reason = {}
    for item in removed:
        by_reason[item["reason"]] = by_reason.get(item["reason"], 0) + 1
    preview = {
        "plano_id": plan_id,
        "revisao_plano": fingerprint[:TOKEN_LENGTH],
        "confirmacao": code,
        "raiz_origem": _root_view(source_root),
        "raiz_destino": _root_view(destination_root),
        "operacoes": {
            kind: sum(1 for item in items if item["kind"] == kind) for kind in _KINDS
        },
        "total": len(items),
        "bytes": sum(item["bytes"] or 0 for item in moves),
        "itens_nas_pastas_movidas": sum(item.get("contained") or 0 for item in items),
        "arquivos_sem_tamanho": sum(1 for item in moves if item["bytes"] is None),
        # A origem de cada transferência vai para a Lixeira depois da conferência.
        "transferencias": {
            "arquivos": len(transfers),
            "bytes": sum(item["bytes"] or 0 for item in transfers),
            "espaco_livre_no_destino": free,
        },
        # A SPEC §8.5 pede a lista e o volume do que vai para a Lixeira.
        "lixeira": {
            "arquivos": sum(1 for item in removed if item["kind"] == "excluir_arquivo"),
            "pastas": sum(
                1 for item in removed if item["kind"] == "excluir_pasta_vazia"
            ),
            "bytes": sum(item["bytes"] or 0 for item in removed),
            "por_motivo": by_reason,
            "itens": [_item_view(item) for item in removed[:50]],
            "itens_omitidos": max(0, len(removed) - 50),
        },
        "riscos": risks,
        "bloqueadas": reasons,
        "operacoes_bloqueadas": [
            {"operacao": operation_id, "motivo": reason}
            for operation_id, reason in blocked[:50]
        ],
        "exclusoes_bloqueadas": [
            {"exclusao": deletion_id, "motivo": reason}
            for deletion_id, reason in removals_blocked[:50]
        ],
        "fora_do_lote": remaining,
        "exige_sem_envios_pendentes": any(mirrors),
        "itens": [_item_view(item) for item in items[:50]],
        "itens_omitidos": max(0, len(items) - 50),
    }
    return preview, items, plan


def _item_view(item):
    view = {
        "tipo": item["kind"],
        "operacao": item["operation_id"],
        "origem": item["source"],
        "destino": item["destination"],
        "bytes": item["bytes"],
    }
    if item["kind"] == "mover_pasta":
        view["itens_contidos"] = item["contained"]
    if item["kind"] in _DELETES:
        view["exclusao"] = item["deletion_id"]
        view["motivo"] = item["reason"]
        if item["kept"] is not None:
            view["copia_mantida"] = item["kept"]
        if item.get("transferred") is not None:
            view["destino_conferido"] = item["transferred"]
    return view


def _context(db, plan_id):
    with transaction(db, write=False):
        plan = simulation._plan(db, plan_id)
        return _plan_roots(db, plan)


def preview(db, plan_id, operation_ids=None, *, limit=DEFAULT_BATCH, deletion_ids=None):
    """Revalida o plano e mostra o lote que seria executado, sem escrever.

    Sem seleção, o lote reúne as movimentações e as exclusões aprovadas. Uma
    seleção de operações sem ``deletion_ids`` deixa as exclusões de fora.
    """
    _limit(limit)
    source_id, destination_id = _context(db, plan_id)
    with transaction(db, write=False):
        _unresolved(db, (source_id, destination_id))
    source_root = _checked(db, source_id)
    destination_root = _checked(db, destination_id)
    with transaction(db):
        result, _, _ = _build(
            db,
            plan_id,
            operation_ids,
            limit,
            source_root,
            destination_root,
            deletion_ids,
        )
    return result


# Manifesto ---------------------------------------------------------------------


def _write_manifest(
    db, execution_id, plan, source_root, destination_root, items, operator
):
    catalog = simulation.catalog_directory(db)
    key = windows_key(str(catalog)).rstrip("\\")
    for root in (source_root, destination_root):
        root_key = windows_key(root["caminho"]).rstrip("\\")
        if key == root_key or key.startswith(root_key + "\\"):
            raise ValueError(
                "O catálogo está dentro de uma raiz de execução. "
                "Use um catálogo fora das pastas que serão reorganizadas."
            )
    folder = catalog / "execucoes"
    create_private_directory(folder, current_user_sid())
    path = folder / f"{execution_id}.json"
    content = {
        "execucao": execution_id,
        "plano": plan["id"],
        "operador": operator,
        "raiz_origem": source_root["caminho"],
        "raiz_destino": destination_root["caminho"],
        "itens": [
            {
                "posicao": position,
                "tipo": item["kind"],
                "operacao": item["operation_id"],
                "origem": item["source"],
                "destino": item["destination"],
                "bytes": item["bytes"],
                "impressao_digital": item["source_fingerprint"],
                **(
                    {"itens_contidos": item["contained"]}
                    if item["kind"] == "mover_pasta"
                    else {}
                ),
                **(
                    {
                        "exclusao": item["deletion_id"],
                        "motivo": item["reason"],
                        "copia_mantida": item["kept"],
                        "destino_conferido": item.get("transferred"),
                    }
                    if item["kind"] in _DELETES
                    else {}
                ),
            }
            for position, item in enumerate(items, 1)
        ],
    }
    with path.open("x", encoding="utf-8") as output:
        json.dump(content, output, ensure_ascii=False, indent=1)
        output.flush()
        os.fsync(output.fileno())
    return str(path)


# Journal -----------------------------------------------------------------------


def _intent(db, entry_id, execution, position, kind, action, operator, **fields):
    db.execute(
        """
        INSERT INTO journal
            (id, execution_id, position, kind, action, reverses, operation_id,
             approval_id, source, destination, source_parent_identity,
             destination_parent_identity, source_fingerprint, operator,
             deletion_id, deletion_approval_id, recycle_entry)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            entry_id,
            execution["id"],
            position,
            kind,
            action,
            fields.get("reverses"),
            fields.get("operation_id"),
            fields.get("approval_id"),
            fields.get("source"),
            fields["destination"],
            fields.get("source_parent"),
            fields["destination_parent"],
            fields.get("source_fingerprint"),
            operator,
            fields.get("deletion_id"),
            fields.get("deletion_approval_id"),
            fields.get("recycle_entry"),
        ),
    )
    if action == "executar":
        db.execute(
            """
            UPDATE execution_items SET journal_id = ?
            WHERE execution_id = ? AND position = ?
            """,
            (entry_id, execution["id"], position),
        )


def _item_state(state, error):
    if state in _DONE:
        return "concluida", None
    if state == "ja_existia":
        return "ja_existia", None
    if state == "nao_executada":
        # Sem código, a tentativa foi interrompida antes de escrever e volta à fila.
        return ("pendente", None) if error is None else ("bloqueada", error)
    return "falhou", error


def _finish(db, entry_id, state, *, fingerprint=None, error=None, entry=None):
    entry = db.execute(
        f"""
        UPDATE journal SET state = ?,
               destination_fingerprint = coalesce(?, destination_fingerprint),
               recycle_entry = coalesce(?, recycle_entry),
               error_code = ?, checked_at = {_NOW}
        WHERE id = ? RETURNING execution_id, position, action
        """,
        (state, fingerprint, entry, error, entry_id),
    ).fetchone()
    if entry["action"] == "executar":
        item_state, reason = _item_state(state, error)
        db.execute(
            """
            UPDATE execution_items SET state = ?, reason = ?
            WHERE execution_id = ? AND position = ? AND journal_id = ?
            """,
            (item_state, reason, entry["execution_id"], entry["position"], entry_id),
        )
    return {"id": entry_id, "estado": state, "codigo": error}


def _anchors(db, execution, entry):
    source = _anchor(db, execution["source_root_id"])
    destination = _anchor(db, execution["destination_root_id"])
    if entry["kind"] == "criar_pasta" or entry["action"] == "executar":
        return source, destination
    return destination, source


def _recover_file(entry, anchors):
    source, destination = local_path(entry["source"]), local_path(entry["destination"])
    with _directory(source.parent, anchors[0]) as (_, info):
        if directory_identity(info) != entry["source_parent_identity"]:
            raise Refused("pasta_mudou")
    with _directory(destination.parent, anchors[1]) as (_, info):
        if directory_identity(info) != entry["destination_parent_identity"]:
            raise Refused("pasta_mudou")
    expected = stable_identity(entry["source_fingerprint"])
    if is_absent(source):
        with path_handle(destination, no_recall=True, strict_missing=True) as (
            handle,
            info,
        ):
            verify_name(handle, destination)
            observed, _ = file_fingerprint(handle, info)
            if stable_identity(observed) == expected and is_absent(source):
                return "recuperada", observed
        return "intervencao", None
    with path_handle(source, no_recall=True, strict_missing=True) as (handle, info):
        verify_name(handle, source)
        observed, _ = file_fingerprint(handle, info)
        # O índice do arquivo é único no volume: se ele está na origem, o item
        # que ocupar o destino é outro, e nada foi movido.
        if stable_identity(observed) == expected:
            return "nao_executada", None
    return "intervencao", None


def _folder_identity(path):
    with path_handle(path, no_recall=True, strict_missing=True) as (handle, info):
        if not info[0] & DIRECTORY or info[0] & NONLOCAL_ATTRIBUTES:
            raise Refused("destino_ocupado")
        verify_name(handle, path)
        return directory_identity(info)


def _recover_folder_move(entry, anchors):
    source, destination = local_path(entry["source"]), local_path(entry["destination"])
    with _directory(source.parent, anchors[0]) as (_, info):
        if directory_identity(info) != entry["source_parent_identity"]:
            raise Refused("pasta_mudou")
    with _directory(destination.parent, anchors[1]) as (_, info):
        if directory_identity(info) != entry["destination_parent_identity"]:
            raise Refused("pasta_mudou")
    # A identidade da pasta não muda com a renomeação e é única no volume.
    expected = entry["source_fingerprint"]
    if is_absent(source):
        if not is_absent(destination) and _folder_identity(destination) == expected:
            return "recuperada", expected
        return "intervencao", None
    if _folder_identity(source) == expected:
        return "nao_executada", None
    return "intervencao", None


def _recover_folder(entry, anchors):
    folder = local_path(entry["destination"])
    with _directory(folder.parent, anchors[1]) as (_, info):
        if directory_identity(info) != entry["destination_parent_identity"]:
            raise Refused("pasta_mudou")
    present = not is_absent(folder)
    if entry["action"] == "executar":
        if not present:
            return "nao_executada", None
        return "recuperada", _folder_identity(folder)
    if not present:
        return "recuperada", None
    if _folder_identity(folder) == entry["source_fingerprint"]:
        return "nao_executada", None
    return "intervencao", None


def _item_identity(path, folder):
    """Identidade de arquivo ou pasta sem abrir conteúdo, inclusive na Lixeira."""
    with path_handle(path, no_recall=True, strict_missing=True) as (handle, info):
        if bool(info[0] & DIRECTORY) != folder or info[0] & NONLOCAL_ATTRIBUTES:
            raise Refused("origem_alterada")
        verify_name(handle, path)
        if folder:
            return directory_identity(info)
        return file_fingerprint(handle, info)[0]


def _same_item(observed, expected, folder):
    if observed is None or expected is None:
        return False
    if folder:
        return observed == expected
    return stable_identity(observed) == stable_identity(expected)


def _has_children(folder):
    try:
        listing = win32file.FindFilesIterator(str(folder / "*"))
        return any(entry[8] not in (".", "..") for entry in listing)
    except pywintypes.error:
        return True


def _recover_deletion(entry, anchors):
    """Origem intacta: nada foi feito. Origem ausente: procura a entrada da Lixeira."""
    source = local_path(entry["source"])
    folder = entry["kind"] == "excluir_pasta_vazia"
    expected = entry["source_fingerprint"]
    with _directory(source.parent, anchors[0]) as (_, info):
        if directory_identity(info) != entry["source_parent_identity"]:
            raise Refused("pasta_mudou")
    if not is_absent(source):
        if _same_item(_item_identity(source, folder), expected, folder):
            return "nao_executada", None, None
        return "intervencao", None, None
    if entry["recycle_entry"]:
        candidates = [Path(entry["recycle_entry"])]
    else:
        candidates = recycle.find_entries(Path(entry["destination"]), source)
    for candidate in candidates:
        if is_absent(candidate):
            continue
        observed = _item_identity(candidate, folder)
        if not _same_item(observed, expected, folder):
            continue
        if folder and _has_children(candidate):
            # Um filho chegou entre a última conferência e o envio e foi junto.
            return "intervencao", observed, str(candidate)
        return "recuperada", observed, str(candidate)
    return "intervencao", None, None


def _recover_restore(entry):
    """Restauração em aberto: a entrada da Lixeira ou o caminho original."""
    folder = entry["kind"] == "excluir_pasta_vazia"
    bin_entry, original = local_path(entry["source"]), local_path(entry["destination"])
    expected = entry["source_fingerprint"]
    if is_absent(bin_entry):
        if not is_absent(original):
            observed = _item_identity(original, folder)
            if _same_item(observed, expected, folder):
                return "recuperada", observed, None
        return "intervencao", None, None
    if _same_item(_item_identity(bin_entry, folder), expected, folder):
        return "nao_executada", None, None
    return "intervencao", None, None


def _recover_entry(db, execution, entry, *, error=None):
    """Confere os dois lados de uma tentativa em aberto. Não move nada."""
    error = error or entry["error_code"]
    state, fingerprint, bin_entry = "intervencao", None, None
    try:
        anchors = _anchors(db, execution, entry)
        if entry["kind"] == "criar_pasta":
            state, fingerprint = _recover_folder(entry, anchors)
        elif entry["kind"] == "mover_pasta":
            state, fingerprint = _recover_folder_move(entry, anchors)
        elif entry["kind"] in _DELETES and entry["action"] == "executar":
            state, fingerprint, bin_entry = _recover_deletion(entry, anchors)
        elif entry["kind"] in _DELETES:
            state, fingerprint, _ = _recover_restore(entry)
        elif entry["kind"] == "transferir_arquivo" and entry["action"] == "executar":
            state, fingerprint, bin_entry = _recover_transfer(entry, anchors)
        elif entry["kind"] == "transferir_arquivo":
            state, fingerprint, bin_entry = _recover_untransfer(db, entry)
        else:
            state, fingerprint = _recover_file(entry, anchors)
    except (OSError, ValueError) as failure:
        error = error or _code(failure, "acesso_incerto")
    if state == "intervencao" and error is None:
        error = "estado_inconclusivo"
    return _finish(
        db, entry["id"], state, fingerprint=fingerprint, error=error, entry=bin_entry
    )


def _failed(db, execution, entry_id, error):
    code = _code(error)
    entry = db.execute("SELECT * FROM journal WHERE id = ?", (entry_id,)).fetchone()
    if entry is None:
        return {"id": None, "estado": "bloqueada", "codigo": code}
    with transaction(db):
        return _recover_entry(db, execution, entry, error=code)


# Escritas ----------------------------------------------------------------------


def _create_folder(db, execution, item, operator, recheck):
    entry_id = uuid4().hex
    folder = local_path(item["destination"])
    anchor = _anchor(db, execution["destination_root_id"])
    fields = {"destination": str(folder)}
    try:
        with _directory(folder.parent, anchor) as (_, info):
            fields["destination_parent"] = directory_identity(info)
            if not is_absent(folder):
                identity = _folder_identity(folder)
                with transaction(db):
                    recheck()
                    _intent(
                        db,
                        entry_id,
                        execution,
                        item["position"],
                        "criar_pasta",
                        "executar",
                        operator,
                        **fields,
                    )
                    return _finish(db, entry_id, "ja_existia", fingerprint=identity)
            with transaction(db):
                recheck()
                _intent(
                    db,
                    entry_id,
                    execution,
                    item["position"],
                    "criar_pasta",
                    "executar",
                    operator,
                    **fields,
                )
            # O primeiro COMMIT é durável. Uma falha abaixo preserva a intenção.
            try:
                folder.mkdir()
            except FileExistsError:
                # Outro processo criou o item entre a conferência e a criação.
                try:
                    identity = _folder_identity(folder)
                except Refused:
                    with transaction(db):
                        return _finish(
                            db, entry_id, "nao_executada", error="destino_ocupado"
                        )
                with transaction(db):
                    return _finish(db, entry_id, "ja_existia", fingerprint=identity)
            identity = _folder_identity(folder)
            with transaction(db):
                return _finish(db, entry_id, "confirmada", fingerprint=identity)
    except (OSError, ValueError) as error:
        return _failed(db, execution, entry_id, error)


def _move(db, execution, spec, operator):
    """Renomeia o arquivo pelo handle, sem substituir, e confere a identidade."""
    entry_id = uuid4().hex
    source = local_path(spec["source"])
    destination = local_path(spec["destination"])
    try:
        with _directory(source.parent, spec["anchors"][0]) as (_, info):
            source_parent = directory_identity(info)
        with (
            _directory(
                destination.parent,
                spec["anchors"][1],
                ntsecuritycon.FILE_ADD_FILE | win32con.SYNCHRONIZE,
                share_final_write=True,
            ) as (destination_handle, destination_info),
            path_handle(
                source,
                win32con.DELETE,
                share_write=False,
                no_recall=True,
                strict_missing=True,
            ) as (handle, file_info),
        ):
            verify_name(handle, source)
            if file_info[4] != destination_info[4]:
                raise Refused("volumes_diferentes")
            fingerprint, _ = file_fingerprint(handle, file_info)
            if fingerprint != spec["expected"]:
                raise Refused("origem_alterada")
            if not is_absent(destination):
                raise Refused("destino_ocupado")
            destination_parent = directory_identity(destination_info)
            with transaction(db):
                spec["recheck"]()
                _intent(
                    db,
                    entry_id,
                    execution,
                    spec["position"],
                    "mover_arquivo",
                    spec["action"],
                    operator,
                    reverses=spec.get("reverses"),
                    operation_id=spec.get("operation_id"),
                    approval_id=spec.get("approval_id"),
                    source=str(source),
                    destination=str(destination),
                    source_parent=source_parent,
                    destination_parent=destination_parent,
                    source_fingerprint=fingerprint,
                )
            # O primeiro COMMIT é durável. Uma falha abaixo preserva a intenção.
            verify_directory(destination_handle, destination.parent, destination_parent)
            rename_without_replacement(handle, destination, destination_handle)
            verify_name(handle, destination)
            moved, _ = file_fingerprint(
                handle, win32file.GetFileInformationByHandle(handle)
            )
            if stable_identity(moved) != stable_identity(fingerprint) or not (
                is_absent(source)
            ):
                raise Refused("integridade_nao_confirmada")
            with transaction(db):
                return _finish(db, entry_id, "confirmada", fingerprint=moved)
    except (OSError, ValueError) as error:
        return _failed(db, execution, entry_id, error)


def _move_folder(db, execution, spec, operator):
    """Renomeia a pasta pelo handle, sem substituir, depois de conferir a subárvore.

    A subárvore é enumerada antes de abrir a pasta com DELETE: enquanto esse
    handle existir, nenhuma abertura sem FILE_SHARE_DELETE passa pela pasta.
    Depois, o handle impede renomear ou excluir a própria pasta até o fim, e a
    data de modificação conferida de novo revela filhos diretos que mudaram.
    """
    entry_id = uuid4().hex
    source = local_path(spec["source"])
    destination = local_path(spec["destination"])
    try:
        with _directory(source.parent, spec["anchors"][0]) as (_, info):
            source_parent = directory_identity(info)
        identity = _verify_subtree(
            source, spec["anchors"][0], spec["subtree"], spec["mirror"]
        )
        if spec["expected"] is not None and identity != spec["expected"]:
            raise Refused("origem_alterada")
        with (
            _directory(
                destination.parent,
                spec["anchors"][1],
                ntsecuritycon.FILE_ADD_SUBDIRECTORY | win32con.SYNCHRONIZE,
                share_final_write=True,
            ) as (destination_handle, destination_info),
            path_handle(
                source,
                win32con.DELETE,
                share_write=False,
                no_recall=True,
                strict_missing=True,
            ) as (handle, folder_info),
        ):
            verify_name(handle, source)
            if (
                not folder_info[0] & DIRECTORY
                or folder_info[0] & NONLOCAL_ATTRIBUTES
                or directory_identity(folder_info) != identity
                or spec["subtree"]["entries"][""][1] != _folder_metadata(folder_info)
            ):
                raise Refused("origem_alterada")
            if folder_info[4] != destination_info[4]:
                raise Refused("volumes_diferentes")
            if not is_absent(destination):
                raise Refused("destino_ocupado")
            destination_parent = directory_identity(destination_info)
            with transaction(db):
                spec["recheck"]()
                _intent(
                    db,
                    entry_id,
                    execution,
                    spec["position"],
                    "mover_pasta",
                    spec["action"],
                    operator,
                    reverses=spec.get("reverses"),
                    operation_id=spec["operation_id"],
                    approval_id=spec["approval_id"],
                    source=str(source),
                    destination=str(destination),
                    source_parent=source_parent,
                    destination_parent=destination_parent,
                    source_fingerprint=identity,
                )
            # O primeiro COMMIT é durável. Uma falha abaixo preserva a intenção.
            verify_directory(destination_handle, destination.parent, destination_parent)
            try:
                rename_without_replacement(handle, destination, destination_handle)
            except RenameError as error:
                # As permissões já foram conferidas ao abrir com DELETE e
                # FILE_ADD_SUBDIRECTORY. Aqui, acesso negado é o NTFS recusando
                # renomear pasta com arquivo aberto dentro.
                if error.windows_code == 5:
                    raise Refused("pasta_em_uso") from None
                raise
            verify_name(handle, destination)
            moved = directory_identity(win32file.GetFileInformationByHandle(handle))
            if moved != identity or not is_absent(source):
                raise Refused("integridade_nao_confirmada")
            with transaction(db):
                return _finish(db, entry_id, "confirmada", fingerprint=moved)
    except (OSError, ValueError) as error:
        return _failed(db, execution, entry_id, error)


def _deletion_identity(source, anchor, folder):
    """Revalida a origem da exclusão no disco, ancorada na raiz."""
    if folder:
        return _empty_folder_identity(source, anchor)
    with (
        _directory(source.parent, anchor),
        path_handle(source, share_write=False, no_recall=True, strict_missing=True) as (
            handle,
            info,
        ),
    ):
        verify_name(handle, source)
        return file_fingerprint(handle, info)[0]


def _volume_identity(path):
    with path_handle(Path(path.anchor)) as (_, info):
        return directory_identity(info)


def _recycle(db, execution, spec, operator):
    """Envia à Lixeira um arquivo ou uma pasta vazia (SPEC §8.5).

    A origem é conferida antes da intenção e de novo dentro do receptor do
    ``IFileOperation``, imediatamente antes da exclusão. A exclusão só é
    confirmada quando a origem sumiu e a entrada da Lixeira tem a mesma
    identidade e o índice aponta para o caminho original.
    """
    entry_id = uuid4().hex
    source = local_path(spec["source"])
    folder = spec["kind"] == "excluir_pasta_vazia"
    anchor = spec["anchor"]
    try:
        with _directory(source.parent, anchor) as (_, info):
            source_parent = directory_identity(info)
        observed = _deletion_identity(source, anchor, folder)
        if observed != spec["expected"]:
            raise Refused("origem_alterada")
        problem = _capacity_problem(source, spec["bytes"])
        if problem is not None:
            raise Refused(problem)
        if spec["kept"] is not None:
            spec["kept"]()
        destination = Path(spec["destination"])
        with transaction(db):
            spec["recheck"]()
            _intent(
                db,
                entry_id,
                execution,
                spec["position"],
                spec["kind"],
                "executar",
                operator,
                deletion_id=spec["deletion_id"],
                deletion_approval_id=spec["deletion_approval_id"],
                source=str(source),
                destination=str(destination),
                source_parent=source_parent,
                destination_parent=_volume_identity(source),
                source_fingerprint=observed,
            )

        # O primeiro COMMIT é durável. Uma falha abaixo preserva a intenção.
        def before_delete():
            if _deletion_identity(source, anchor, folder) != observed:
                raise Refused("origem_alterada")
            if spec["kept"] is not None:
                spec["kept"]()

        try:
            bin_entry = Path(recycle.send_to_recycle_bin(source, before_delete))
        except recycle.RecycleRefused as error:
            raise Refused(error.code) from None
        moved = _item_identity(bin_entry, folder)
        if (
            not _same_item(moved, observed, folder)
            or not is_absent(source)
            or windows_key(
                recycle.read_index(recycle.index_path(bin_entry))["original"]
            )
            != windows_key(str(source))
        ):
            raise Refused("integridade_nao_confirmada")
        if folder and _has_children(bin_entry):
            with transaction(db):
                return _finish(
                    db,
                    entry_id,
                    "intervencao",
                    fingerprint=moved,
                    error="pasta_recebeu_filho",
                    entry=str(bin_entry),
                )
        with transaction(db):
            return _finish(
                db, entry_id, "confirmada", fingerprint=moved, entry=str(bin_entry)
            )
    except (OSError, ValueError) as error:
        return _failed(db, execution, entry_id, error)


def _restore(db, execution, entry, operator, recheck):
    """Devolve ao caminho original o que o lote enviou à Lixeira.

    Só restaura se a entrada ainda existir com a mesma identidade, o índice
    apontar para o caminho original, a pasta de origem for a mesma e o caminho
    estiver livre. A entrada volta pelo handle, sem substituir.
    """
    entry_id = uuid4().hex
    folder = entry["kind"] == "excluir_pasta_vazia"
    original = local_path(entry["source"])
    anchor = _anchor(db, execution["source_root_id"])
    try:
        if not entry["recycle_entry"]:
            raise Refused("lixeira_esvaziada")
        bin_entry = local_path(entry["recycle_entry"])
        try:
            index = recycle.read_index(recycle.index_path(bin_entry))
        except FileNotFoundError:
            raise Refused("lixeira_esvaziada") from None
        if is_absent(bin_entry):
            raise Refused("lixeira_esvaziada")
        if windows_key(index["original"]) != windows_key(str(original)):
            raise Refused("entrada_da_lixeira_mudou")
        with path_handle(bin_entry.parent) as (_, info):
            bin_parent = directory_identity(info)
        access = (
            ntsecuritycon.FILE_ADD_SUBDIRECTORY
            if folder
            else ntsecuritycon.FILE_ADD_FILE
        )
        with (
            _directory(
                original.parent,
                anchor,
                access | win32con.SYNCHRONIZE,
                share_final_write=True,
            ) as (parent_handle, parent_info),
            path_handle(
                bin_entry,
                win32con.DELETE,
                share_write=False,
                no_recall=True,
                strict_missing=True,
            ) as (handle, info),
        ):
            parent = directory_identity(parent_info)
            if parent != entry["source_parent_identity"]:
                raise Refused("pasta_mudou")
            if bool(info[0] & DIRECTORY) != folder:
                raise Refused("entrada_da_lixeira_mudou")
            observed = (
                directory_identity(info)
                if folder
                else file_fingerprint(handle, info)[0]
            )
            if not _same_item(observed, entry["destination_fingerprint"], folder):
                raise Refused("entrada_da_lixeira_mudou")
            if info[4] != parent_info[4]:
                raise Refused("volumes_diferentes")
            if not is_absent(original):
                raise Refused("destino_ocupado")
            with transaction(db):
                recheck()
                _intent(
                    db,
                    entry_id,
                    execution,
                    entry["position"],
                    entry["kind"],
                    "reverter",
                    operator,
                    reverses=entry["id"],
                    deletion_id=entry["deletion_id"],
                    deletion_approval_id=entry["deletion_approval_id"],
                    source=str(bin_entry),
                    destination=str(original),
                    source_parent=bin_parent,
                    destination_parent=parent,
                    source_fingerprint=observed,
                    recycle_entry=str(bin_entry),
                )
            # O primeiro COMMIT é durável. Uma falha abaixo preserva a intenção.
            verify_directory(parent_handle, original.parent, parent)
            rename_without_replacement(handle, original, parent_handle)
            verify_name(handle, original)
            info = win32file.GetFileInformationByHandle(handle)
            restored = (
                directory_identity(info)
                if folder
                else file_fingerprint(handle, info)[0]
            )
            if not _same_item(restored, observed, folder) or not is_absent(bin_entry):
                raise Refused("integridade_nao_confirmada")
        try:
            recycle.discard_index(bin_entry, original)
        except OSError, ValueError:
            # O item já voltou. Um índice que sobrar não guarda conteúdo.
            pass
        with transaction(db):
            return _finish(db, entry_id, "confirmada", fingerprint=restored)
    except (OSError, ValueError) as error:
        return _failed(db, execution, entry_id, error)


# Transferência entre volumes (SPEC §8.4, EXE-07) ---------------------------------

_COPY_CHUNK = 1024 * 1024


def _file_id(fingerprint):
    """Volume e índice do arquivo: a parte da impressão digital que não muda."""
    return ":".join(fingerprint.split(":")[:3])


def _copy_content(source_handle, copy_handle, size):
    """Copia ``size`` bytes e devolve o SHA-256 do que foi lido da origem."""
    hasher = sha256()
    left = size
    while left:
        status, data = win32file.ReadFile(source_handle, min(left, _COPY_CHUNK))
        if status or not data:
            raise Refused("leitura_incompleta")
        hasher.update(data)
        written = win32file.WriteFile(copy_handle, data)[1]
        if written != len(data):
            raise Refused("escrita_incompleta")
        left -= len(data)
    win32file.FlushFileBuffers(copy_handle)
    return hasher.hexdigest()


def _after_copy(destination):
    """Ponto de verificação entre a cópia e a conferência. Os testes o usam."""


def _file_digest(path):
    """Impressão digital, metadados e SHA-256 do arquivo, lido sem escritores."""
    with path_handle(
        path,
        ntsecuritycon.FILE_READ_DATA,
        share_write=False,
        no_recall=True,
        strict_missing=True,
    ) as (handle, info):
        verify_name(handle, path)
        fingerprint, metadata = file_fingerprint(handle, info)
        hasher = sha256()
        left = metadata[0]
        while left:
            status, data = win32file.ReadFile(handle, min(left, _COPY_CHUNK))
            if status or not data:
                raise Refused("leitura_incompleta")
            hasher.update(data)
            left -= len(data)
        after, _ = file_fingerprint(
            handle, win32file.GetFileInformationByHandle(handle)
        )
        if after != fingerprint:
            raise Refused("copia_alterada")
        return fingerprint, metadata, hasher.hexdigest()


def _create_copy(destination):
    try:
        return win32file.CreateFile(
            str(destination),
            win32con.GENERIC_WRITE | ntsecuritycon.FILE_READ_ATTRIBUTES,
            0,
            None,
            win32con.CREATE_NEW,
            win32con.FILE_ATTRIBUTE_NORMAL | win32file.FILE_FLAG_OPEN_REPARSE_POINT,
            None,
        )
    except pywintypes.error as error:
        if error.winerror in (80, 183):
            raise Refused("destino_ocupado") from None
        raise Refused(
            _WINDOWS_CODES.get(error.winerror, f"win32_{error.winerror}")
        ) from None


def _discard_copy(path, copy_identity):
    """Manda para a Lixeira a cópia que o executor criou, e só ela."""

    def before_delete():
        if _file_id(_item_identity(path, False)) != copy_identity:
            raise Refused("copia_substituida")

    if _file_id(_item_identity(path, False)) != copy_identity:
        raise Refused("copia_substituida")
    try:
        return recycle.send_to_recycle_bin(path, before_delete)
    except recycle.RecycleRefused as error:
        raise Refused(error.code) from None


def _transfer(db, execution, spec, operator):
    """Copia para outro volume, confere e só então envia a origem à Lixeira.

    Etapas duráveis no journal: a intenção; a identidade da cópia criada; o
    SHA-256, gravado só se a cópia conferir em tamanho, data de modificação e
    hash; e a confirmação, com a entrada da Lixeira da origem. Se a conferência
    falhar, a cópia vai para a Lixeira e a origem fica intacta.
    """
    entry_id = uuid4().hex
    source = local_path(spec["source"])
    destination = local_path(spec["destination"])
    anchors = spec["anchors"]
    copy_identity = None
    try:
        with _directory(source.parent, anchors[0]) as (_, info):
            source_parent = directory_identity(info)
        problem = _capacity_problem(source, spec["bytes"])
        if problem is not None:
            raise Refused(problem)
        with (
            _directory(
                destination.parent,
                anchors[1],
                ntsecuritycon.FILE_ADD_FILE | win32con.SYNCHRONIZE,
                share_final_write=True,
            ) as (destination_handle, destination_info),
            # DELETE recusa já aqui uma origem aberta por outro programa, antes
            # de qualquer cópia, como no movimento dentro do volume.
            path_handle(
                source,
                ntsecuritycon.FILE_READ_DATA | win32con.DELETE,
                share_write=False,
                no_recall=True,
                strict_missing=True,
            ) as (source_handle, source_info),
        ):
            verify_name(source_handle, source)
            if source_info[4] == destination_info[4]:
                raise Refused("mesmo_volume")
            fingerprint, (size, _, _) = file_fingerprint(source_handle, source_info)
            if fingerprint != spec["expected"]:
                raise Refused("origem_alterada")
            if not is_absent(destination):
                raise Refused("destino_ocupado")
            destination_parent = directory_identity(destination_info)
            with transaction(db):
                spec["recheck"]()
                _intent(
                    db,
                    entry_id,
                    execution,
                    spec["position"],
                    "transferir_arquivo",
                    "executar",
                    operator,
                    operation_id=spec["operation_id"],
                    approval_id=spec["approval_id"],
                    source=str(source),
                    destination=str(destination),
                    source_parent=source_parent,
                    destination_parent=destination_parent,
                    source_fingerprint=fingerprint,
                )
            # O primeiro COMMIT é durável. Uma falha abaixo preserva a intenção.
            verify_directory(destination_handle, destination.parent, destination_parent)
            copy = _create_copy(destination)
            try:
                copy_identity = directory_identity(
                    win32file.GetFileInformationByHandle(copy)
                )
                with transaction(db):
                    db.execute(
                        "UPDATE journal SET copy_identity = ? WHERE id = ?",
                        (copy_identity, entry_id),
                    )
                digest = _copy_content(source_handle, copy, size)
                # A cópia leva as datas da origem; a conferência compara a de
                # modificação.
                copy_file_times(source_handle, copy)
                win32file.FlushFileBuffers(copy)
            finally:
                copy.Close()
        _after_copy(destination)
        copied, (copy_size, _, _), copy_digest = _file_digest(destination)
        if _file_id(copied) != copy_identity:
            raise Refused("copia_substituida")
        # A data de modificação é comparada em unidades de 100 ns (campo 4).
        if (copy_size, copied.split(":")[4], copy_digest) != (
            size,
            fingerprint.split(":")[4],
            digest,
        ):
            bin_copy = _discard_copy(destination, copy_identity)
            with transaction(db):
                return _finish(
                    db,
                    entry_id,
                    "nao_executada",
                    error="copia_divergente",
                    entry=str(bin_copy),
                )
        with transaction(db):
            db.execute(
                """
                UPDATE journal SET sha256 = ?, destination_fingerprint = ?
                WHERE id = ?
                """,
                (digest, copied, entry_id),
            )

        def before_delete():
            if _deletion_identity(source, anchors[0], False) != fingerprint:
                raise Refused("origem_alterada")
            if _item_identity(destination, False) != copied:
                raise Refused("copia_alterada")

        try:
            bin_entry = Path(recycle.send_to_recycle_bin(source, before_delete))
        except recycle.RecycleRefused as error:
            raise Refused(error.code) from None
        moved = _item_identity(bin_entry, False)
        if (
            not _same_item(moved, fingerprint, False)
            or not is_absent(source)
            or windows_key(
                recycle.read_index(recycle.index_path(bin_entry))["original"]
            )
            != windows_key(str(source))
        ):
            raise Refused("integridade_nao_confirmada")
        with transaction(db):
            return _finish(
                db, entry_id, "confirmada", fingerprint=copied, entry=str(bin_entry)
            )
    except (OSError, ValueError) as error:
        return _failed(db, execution, entry_id, error)


def _recover_transfer(entry, anchors):
    """Transferência em aberto. Devolve (estado, impressão da cópia, entrada).

    Origem intacta: nada foi transferido, e uma cópia criada pelo executor, parcial
    ou não, vai para a Lixeira. Origem ausente: só se recupera com a cópia
    conferida por SHA-256, intacta, e a origem achada na Lixeira.
    """
    source, destination = local_path(entry["source"]), local_path(entry["destination"])
    with _directory(source.parent, anchors[0]) as (_, info):
        if directory_identity(info) != entry["source_parent_identity"]:
            raise Refused("pasta_mudou")
    with _directory(destination.parent, anchors[1]) as (_, info):
        if directory_identity(info) != entry["destination_parent_identity"]:
            raise Refused("pasta_mudou")
    expected = entry["source_fingerprint"]
    observed = None if is_absent(destination) else _item_identity(destination, False)
    ours = (
        observed is not None
        and entry["copy_identity"] is not None
        and _file_id(observed) == entry["copy_identity"]
    )
    if not is_absent(source):
        if not _same_item(_item_identity(source, False), expected, False):
            return "intervencao", None, None
        if observed is None or entry["copy_identity"] is None:
            # A cópia não chegou a ser criada; o destino, se ocupado, é de outro.
            return "nao_executada", None, None
        if not ours:
            return "intervencao", None, None
        return (
            "nao_executada",
            None,
            str(_discard_copy(destination, entry["copy_identity"])),
        )
    if not ours or entry["sha256"] is None:
        return "intervencao", None, None
    if observed != entry["destination_fingerprint"]:
        return "intervencao", None, None
    if entry["recycle_entry"]:
        candidates = [Path(entry["recycle_entry"])]
    else:
        candidates = recycle.find_entries(
            recycle.bin_folder(source, current_user_sid()), source
        )
    for candidate in candidates:
        if is_absent(candidate):
            continue
        if _same_item(_item_identity(candidate, False), expected, False):
            return "recuperada", observed, str(candidate)
    return "intervencao", None, None


def _untransfer(db, execution, entry, operator, recheck):
    """Reverte uma transferência: a origem volta da Lixeira e depois a cópia vai.

    A origem só volta se a entrada continuar com a mesma identidade, o índice
    apontar para o caminho original e o caminho estiver livre. A cópia só sai se
    continuar igual à conferida. No journal da reversão, ``recycle_entry`` guarda
    a entrada da Lixeira da cópia.
    """
    entry_id = uuid4().hex
    original = local_path(entry["source"])
    copy = local_path(entry["destination"])
    anchor = _anchor(db, execution["source_root_id"])
    try:
        if not entry["recycle_entry"]:
            raise Refused("lixeira_esvaziada")
        bin_entry = local_path(entry["recycle_entry"])
        try:
            index = recycle.read_index(recycle.index_path(bin_entry))
        except FileNotFoundError:
            raise Refused("lixeira_esvaziada") from None
        if is_absent(bin_entry):
            raise Refused("lixeira_esvaziada")
        if windows_key(index["original"]) != windows_key(str(original)):
            raise Refused("entrada_da_lixeira_mudou")
        try:
            current = _item_identity(copy, False)
        except Refused:
            raise Refused("copia_alterada") from None
        except FileNotFoundError:
            raise Refused("copia_ausente") from None
        if current != entry["destination_fingerprint"]:
            raise Refused("copia_alterada")
        with path_handle(bin_entry.parent) as (_, info):
            bin_parent = directory_identity(info)
        with (
            _directory(
                original.parent,
                anchor,
                ntsecuritycon.FILE_ADD_FILE | win32con.SYNCHRONIZE,
                share_final_write=True,
            ) as (parent_handle, parent_info),
            path_handle(
                bin_entry,
                win32con.DELETE,
                share_write=False,
                no_recall=True,
                strict_missing=True,
            ) as (handle, info),
        ):
            parent = directory_identity(parent_info)
            if parent != entry["source_parent_identity"]:
                raise Refused("pasta_mudou")
            if info[0] & DIRECTORY:
                raise Refused("entrada_da_lixeira_mudou")
            observed = file_fingerprint(handle, info)[0]
            if not _same_item(observed, entry["source_fingerprint"], False):
                raise Refused("entrada_da_lixeira_mudou")
            if not is_absent(original):
                raise Refused("destino_ocupado")
            with transaction(db):
                recheck()
                _intent(
                    db,
                    entry_id,
                    execution,
                    entry["position"],
                    "transferir_arquivo",
                    "reverter",
                    operator,
                    reverses=entry["id"],
                    operation_id=entry["operation_id"],
                    approval_id=entry["approval_id"],
                    source=str(bin_entry),
                    destination=str(original),
                    source_parent=bin_parent,
                    destination_parent=parent,
                    source_fingerprint=observed,
                )
            # O primeiro COMMIT é durável. Uma falha abaixo preserva a intenção.
            verify_directory(parent_handle, original.parent, parent)
            rename_without_replacement(handle, original, parent_handle)
            verify_name(handle, original)
            restored = file_fingerprint(
                handle, win32file.GetFileInformationByHandle(handle)
            )[0]
            if not _same_item(restored, observed, False) or not is_absent(bin_entry):
                raise Refused("integridade_nao_confirmada")
        try:
            recycle.discard_index(bin_entry, original)
        except OSError, ValueError:
            # O item já voltou. Um índice que sobrar não guarda conteúdo.
            pass
        bin_copy = _discard_copy(copy, entry["copy_identity"])
        with transaction(db):
            return _finish(
                db, entry_id, "confirmada", fingerprint=restored, entry=str(bin_copy)
            )
    except (OSError, ValueError) as error:
        return _failed(db, execution, entry_id, error)


def _recover_untransfer(db, entry):
    """Reversão de transferência em aberto: a origem voltou? a cópia saiu?"""
    original = db.execute(
        "SELECT * FROM journal WHERE id = ?", (entry["reverses"],)
    ).fetchone()
    bin_entry, source = local_path(entry["source"]), local_path(entry["destination"])
    copy = local_path(original["destination"])
    expected = entry["source_fingerprint"]
    if not is_absent(bin_entry):
        if is_absent(source) and _same_item(
            _item_identity(bin_entry, False), expected, False
        ):
            return "nao_executada", None, None
        return "intervencao", None, None
    if is_absent(source):
        return "intervencao", None, None
    restored = _item_identity(source, False)
    if not _same_item(restored, expected, False):
        return "intervencao", None, None
    if is_absent(copy):
        return "recuperada", restored, None
    if _item_identity(copy, False) != original["destination_fingerprint"]:
        return "intervencao", restored, None
    return "recuperada", restored, str(_discard_copy(copy, original["copy_identity"]))


def _operation_subtree(db, execution, operation_id):
    """Subárvore esperada da pasta, pela varredura do plano do lote."""
    row = db.execute(
        """
        SELECT o.source, p.inventory_id FROM operations AS o
        JOIN plans AS p ON p.id = o.plan_id WHERE o.id = ?
        """,
        (operation_id,),
    ).fetchone()
    mirror = _mirrored(db, _execution_roots(execution))
    return _catalog_subtree(db, row["inventory_id"], row["source"], mirror), mirror


def _remove_folder(db, execution, entry, operator, recheck):
    """Reverte uma pasta criada pelo lote, só se ela estiver vazia."""
    entry_id = uuid4().hex
    folder = local_path(entry["destination"])
    anchor = _anchor(db, execution["destination_root_id"])
    try:
        with (
            _directory(folder.parent, anchor) as (_, parent_info),
            path_handle(
                folder, win32con.DELETE, no_recall=True, strict_missing=True
            ) as (handle, info),
        ):
            if not info[0] & DIRECTORY or (
                directory_identity(info) != entry["destination_fingerprint"]
            ):
                raise Refused("pasta_mudou")
            verify_name(handle, folder)
            with transaction(db):
                recheck()
                _intent(
                    db,
                    entry_id,
                    execution,
                    entry["position"],
                    "criar_pasta",
                    "reverter",
                    operator,
                    reverses=entry["id"],
                    destination=str(folder),
                    destination_parent=directory_identity(parent_info),
                    source_fingerprint=entry["destination_fingerprint"],
                )
            delete_empty_directory(handle)
        # A pasta sai quando o handle fecha.
        if not is_absent(folder):
            raise Refused("integridade_nao_confirmada")
        with transaction(db):
            return _finish(db, entry_id, "confirmada")
    except (OSError, ValueError) as error:
        return _failed(db, execution, entry_id, error)


# Lote --------------------------------------------------------------------------


def _execution(db, execution_id):
    row = db.execute(
        "SELECT * FROM executions WHERE id = ?", (execution_id,)
    ).fetchone()
    if row is None:
        raise ValueError("Lote de execução inexistente neste catálogo.")
    return row


def _approval_current(db, item):
    row = db.execute(
        """
        SELECT o.fingerprint, o.state, (
            SELECT max(id) FROM reviews
            WHERE operation_id = o.id AND action IN ('aprovar', 'rejeitar')
        ) AS review_id
        FROM operations AS o WHERE o.id = ?
        """,
        (item["operation_id"],),
    ).fetchone()
    return (
        row is not None
        and row["review_id"] == item["approval_id"]
        and row["fingerprint"] == item["operation_fingerprint"]
        and row["state"] == "liberada"
    )


def _blocking(db, execution, item, folders):
    for dependency in json.loads(item["dependencies"]):
        position = folders.get(dependency)
        if position is None:
            continue
        state = db.execute(
            "SELECT state FROM execution_items WHERE execution_id = ? AND position = ?",
            (execution["id"], position),
        ).fetchone()["state"]
        if state not in ("concluida", "ja_existia"):
            return "dependencia_falhou"
    if not all(roots.authorized_now(db, root) for root in _execution_roots(execution)):
        return "raiz_sem_autorizacao"
    if item["kind"] in _MOVES and not _approval_current(db, item):
        return "aprovacao_mudou"
    if item["kind"] in _DELETES and not _deletion_approval_current(db, item):
        return "aprovacao_mudou"
    return None


def _deletion_approval_current(db, item):
    row = db.execute(
        """
        SELECT d.fingerprint, d.state, (
            SELECT max(id) FROM deletion_reviews WHERE deletion_id = d.id
        ) AS review_id
        FROM deletions AS d WHERE d.id = ?
        """,
        (item["deletion_id"],),
    ).fetchone()
    return (
        row is not None
        and row["review_id"] == item["deletion_approval_id"]
        and row["fingerprint"] == item["operation_fingerprint"]
        and row["state"] == "liberada"
    )


def _kept_check(db, item):
    """Conferência da cópia mantida de uma ``copia_exata``, onde ela estiver agora.

    Se o plano já moveu a cópia mantida, ela é conferida no destino gravado no
    journal; senão, na origem da varredura. Devolve uma função só de disco, que
    o executor chama antes da intenção e de novo imediatamente antes da exclusão.
    """
    row = db.execute(
        """
        SELECT d.reason, d.kept, d.evidence, d.plan_id, p.source_root, i.fingerprint
        FROM deletions AS d
        JOIN plans AS p ON p.id = d.plan_id
        LEFT JOIN items AS i ON i.run_id = p.inventory_id AND i.path = d.kept
        WHERE d.id = ?
        """,
        (item["deletion_id"],),
    ).fetchone()
    if row["reason"] == "origem_ja_transferida":
        return _transferred_check(json.loads(row["evidence"]))
    if row["reason"] != "copia_exata":
        return None
    location, expected = None, row["fingerprint"]
    moved = db.execute(
        """
        SELECT j.destination, j.destination_fingerprint FROM journal AS j
        JOIN operations AS o ON o.id = j.operation_id
        WHERE o.plan_id = ? AND o.source = ? AND j.action = 'executar'
          AND j.state IN ('confirmada', 'recuperada')
          AND NOT EXISTS (
              SELECT 1 FROM journal AS r
              WHERE r.reverses = j.id AND r.state IN ('confirmada', 'recuperada')
          )
        ORDER BY j.seq DESC LIMIT 1
        """,
        (row["plan_id"], row["kept"]),
    ).fetchone()
    if moved is not None:
        location, expected = moved["destination"], moved["destination_fingerprint"]
    else:
        location = join(row["source_root"], row["kept"])
    location = local_path(location)
    if expected is None:
        raise Refused("copia_nao_confirmada")

    def check():
        try:
            observed = _item_identity(location, False)
        except Refused:
            raise Refused("copia_mantida_alterada") from None
        except OSError:
            raise Refused("copia_mantida_ausente") from None
        if not _same_item(observed, expected, False):
            raise Refused("copia_mantida_alterada")

    return check


def _transferred_check(evidence):
    """Conferência da cópia no destino de uma ``origem_ja_transferida``.

    A cópia precisa continuar com a impressão digital exata da conferência de
    transferência, que comprovou o SHA-256 igual.
    """
    location = local_path(evidence["destino"])
    expected = evidence["destino_impressao"]

    def check():
        try:
            observed = _item_identity(location, False)
        except Refused:
            raise Refused("destino_alterado") from None
        except OSError:
            raise Refused("destino_ausente") from None
        if observed != expected:
            raise Refused("destino_alterado")

    return check


def _set_item(db, execution_id, position, state, reason):
    db.execute(
        """
        UPDATE execution_items SET state = ?, reason = ?
        WHERE execution_id = ? AND position = ?
        """,
        (state, reason, execution_id, position),
    )


def _step(db, execution, item, folders, operator):
    with transaction(db, write=False):
        reason = _blocking(db, execution, item, folders)
    if reason is not None:
        with transaction(db):
            _set_item(db, execution["id"], item["position"], "bloqueada", reason)
        return

    def recheck():
        found = _blocking(db, execution, item, folders)
        if found is not None:
            raise Refused(found)

    anchors = (
        _anchor(db, execution["source_root_id"]),
        _anchor(db, execution["destination_root_id"]),
    )
    if item["kind"] == "criar_pasta":
        result = _create_folder(db, execution, item, operator, recheck)
    elif item["kind"] in _DELETES:
        try:
            with transaction(db, write=False):
                kept = _kept_check(db, item)
        except (OSError, ValueError) as error:
            kept, result = None, {"id": None, "codigo": _code(error)}
        else:
            result = _recycle(
                db,
                execution,
                {
                    "position": item["position"],
                    "kind": item["kind"],
                    "deletion_id": item["deletion_id"],
                    "deletion_approval_id": item["deletion_approval_id"],
                    "source": item["source"],
                    "destination": item["destination"],
                    "expected": item["source_fingerprint"],
                    "bytes": item["bytes"],
                    "kept": kept,
                    "anchor": anchors[0],
                    "recheck": recheck,
                },
                operator,
            )
    elif item["kind"] == "mover_pasta":
        try:
            with transaction(db, write=False):
                subtree, mirror = _operation_subtree(
                    db, execution, item["operation_id"]
                )
        except Refused as error:
            subtree, mirror = {"fingerprint": error.code}, False
        if subtree["fingerprint"] != item["source_fingerprint"]:
            result = {"id": None, "codigo": "origem_alterada"}
        else:
            result = _move_folder(
                db,
                execution,
                {
                    "position": item["position"],
                    "action": "executar",
                    "operation_id": item["operation_id"],
                    "approval_id": item["approval_id"],
                    "source": item["source"],
                    "destination": item["destination"],
                    "subtree": subtree,
                    "mirror": mirror,
                    "expected": None,
                    "anchors": anchors,
                    "recheck": recheck,
                },
                operator,
            )
    elif item["kind"] == "transferir_arquivo":
        result = _transfer(
            db,
            execution,
            {
                "position": item["position"],
                "operation_id": item["operation_id"],
                "approval_id": item["approval_id"],
                "source": item["source"],
                "destination": item["destination"],
                "expected": item["source_fingerprint"],
                "bytes": item["bytes"],
                "anchors": anchors,
                "recheck": recheck,
            },
            operator,
        )
    else:
        result = _move(
            db,
            execution,
            {
                "position": item["position"],
                "action": "executar",
                "operation_id": item["operation_id"],
                "approval_id": item["approval_id"],
                "source": item["source"],
                "destination": item["destination"],
                "expected": item["source_fingerprint"],
                "anchors": anchors,
                "recheck": recheck,
            },
            operator,
        )
    if result["id"] is None:
        with transaction(db):
            _set_item(
                db, execution["id"], item["position"], "bloqueada", result["codigo"]
            )


def _run(db, execution_id, operator, control):
    with transaction(db, write=False):
        execution = _execution(db, execution_id)
        folders = {
            windows_key(row["destination"]): row["position"]
            for row in db.execute(
                """
                SELECT destination, position FROM execution_items
                WHERE execution_id = ? AND kind = 'criar_pasta'
                """,
                (execution_id,),
            )
        }
    while True:
        with transaction(db, write=False):
            item = db.execute(
                """
                SELECT * FROM execution_items
                WHERE execution_id = ? AND state = 'pendente'
                ORDER BY position LIMIT 1
                """,
                (execution_id,),
            ).fetchone()
        if item is None:
            with transaction(db):
                db.execute(
                    f"""
                    UPDATE executions SET state = 'concluida', finished_at = {_NOW}
                    WHERE id = ?
                    """,
                    (execution_id,),
                )
            break
        request = control() if control is not None else None
        if request == "pausar":
            with transaction(db):
                db.execute(
                    f"""
                    UPDATE executions SET state = 'pausada', paused_at = {_NOW}
                    WHERE id = ?
                    """,
                    (execution_id,),
                )
            break
        if request == "cancelar":
            with transaction(db):
                _cancel(db, execution_id)
            break
        _step(db, execution, item, folders, operator)
    return status(db, execution_id)


def _cancel(db, execution_id):
    db.execute(
        """
        UPDATE execution_items SET state = 'cancelada', reason = 'cancelada_pelo_operador'
        WHERE execution_id = ? AND state = 'pendente'
        """,
        (execution_id,),
    )
    db.execute(
        f"""
        UPDATE executions SET state = 'cancelada', finished_at = {_NOW}
        WHERE id = ?
        """,
        (execution_id,),
    )


def execute(
    db,
    plan_id,
    operation_ids=None,
    *,
    confirm,
    operator,
    limit=DEFAULT_BATCH,
    no_pending_uploads=False,
    control=None,
    deletion_ids=None,
):
    """Executa o lote cuja prévia o operador confirmou.

    ``control`` é chamado antes de cada operação e pode devolver ``"pausar"`` ou
    ``"cancelar"``. A operação em curso sempre termina antes.
    """
    operator = _operator(operator)
    _limit(limit)
    _durable(db)
    source_id, destination_id = _context(db, plan_id)
    with _locks(db, (source_id, destination_id)):
        with transaction(db, write=False):
            _unresolved(db, (source_id, destination_id))
        source_root = _checked(db, source_id)
        destination_root = _checked(db, destination_id)
        with transaction(db):
            result, items, plan = _build(
                db,
                plan_id,
                operation_ids,
                limit,
                source_root,
                destination_root,
                deletion_ids,
            )
        if confirm != result["confirmacao"]:
            raise ValueError(
                "O lote mudou ou o código de confirmação não confere. "
                "Consulte a nova prévia antes de executar."
            )
        if not items:
            raise ValueError("Nenhuma operação aprovada e liberada para este lote.")
        if result["exige_sem_envios_pendentes"] and not no_pending_uploads:
            raise ValueError(
                "Confirme que o cliente do Drive não tem envios pendentes."
            )
        execution_id = uuid4().hex
        manifest = _write_manifest(
            db, execution_id, plan, source_root, destination_root, items, operator
        )
        with transaction(db):
            db.execute(
                """
                INSERT INTO executions (id, plan_id, plan_fingerprint, confirmation,
                                        source_root_id, destination_root_id,
                                        synchronized, manifest, operator)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    execution_id,
                    plan_id,
                    plan["fingerprint"],
                    result["confirmacao"],
                    source_id,
                    destination_id,
                    int(result["exige_sem_envios_pendentes"]),
                    manifest,
                    operator,
                ),
            )
            db.executemany(
                """
                INSERT INTO execution_items (execution_id, position, kind, operation_id,
                    approval_id, operation_fingerprint, source, destination,
                    source_fingerprint, bytes, dependencies, deletion_id,
                    deletion_approval_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    (
                        execution_id,
                        position,
                        *(
                            json.dumps(item[field], ensure_ascii=False)
                            if field == "dependencies"
                            else item[field]
                            for field in _ITEM_FIELDS
                        ),
                    )
                    for position, item in enumerate(items, 1)
                ),
            )
        return _run(db, execution_id, operator, control)


def _recover_open(db, rows):
    results = []
    executions = {}
    for entry in rows:
        execution = executions.get(entry["execution_id"])
        if execution is None:
            with transaction(db, write=False):
                execution = executions[entry["execution_id"]] = _execution(
                    db, entry["execution_id"]
                )
        with transaction(db):
            results.append(
                {"tipo": entry["kind"], **_recover_entry(db, execution, entry)}
            )
    return results


def recover(db, execution_id=None):
    """Confere as tentativas em aberto. Não move, não cria e não remove nada."""
    _durable(db)
    where = "" if execution_id is None else "AND j.execution_id = ?"
    params = () if execution_id is None else (execution_id,)
    with transaction(db, write=False):
        if execution_id is not None:
            _execution(db, execution_id)
        rows = db.execute(
            f"""
            SELECT j.* FROM journal AS j
            WHERE j.state IN ('pendente', 'intervencao') {where} ORDER BY j.seq
            """,
            params,
        ).fetchall()
        root_ids = {
            root
            for row in db.execute(
                f"""
                SELECT DISTINCT e.source_root_id, e.destination_root_id
                FROM journal AS j JOIN executions AS e ON e.id = j.execution_id
                WHERE j.state IN ('pendente', 'intervencao') {where}
                """,
                params,
            )
            for root in row
        }
    with _locks(db, root_ids):
        return {"execucao": execution_id, "itens": _recover_open(db, rows)}


def resume(db, execution_id, *, operator, no_pending_uploads=False, control=None):
    """Recupera as tentativas em aberto do lote e continua do primeiro pendente."""
    operator = _operator(operator)
    _durable(db)
    with transaction(db, write=False):
        execution = _execution(db, execution_id)
    if execution["state"] not in ("em_andamento", "pausada"):
        raise ValueError("Só um lote interrompido ou pausado pode ser retomado.")
    if execution["synchronized"] and not no_pending_uploads:
        raise ValueError("Confirme que o cliente do Drive não tem envios pendentes.")
    with _locks(db, _execution_roots(execution)):
        with transaction(db, write=False):
            rows = db.execute(
                """
                SELECT * FROM journal
                WHERE execution_id = ? AND state IN ('pendente', 'intervencao')
                ORDER BY seq
                """,
                (execution_id,),
            ).fetchall()
        _recover_open(db, rows)
        for root_id in set(_execution_roots(execution)):
            _checked(db, root_id)
        with transaction(db):
            db.execute(
                """
                UPDATE executions SET state = 'em_andamento', paused_at = NULL
                WHERE id = ?
                """,
                (execution_id,),
            )
        return _run(db, execution_id, operator, control)


def cancel(db, execution_id):
    """Encerra um lote interrompido ou pausado. O que falta fica sem executar."""
    with transaction(db, write=False):
        execution = _execution(db, execution_id)
    if execution["state"] not in ("em_andamento", "pausada"):
        raise ValueError("Só um lote interrompido ou pausado pode ser cancelado.")
    with _locks(db, _execution_roots(execution)), transaction(db):
        if db.execute(
            """
            SELECT 1 FROM journal
            WHERE execution_id = ? AND state IN ('pendente', 'intervencao')
            """,
            (execution_id,),
        ).fetchone():
            raise ValueError("Use recuperar antes de cancelar este lote.")
        _cancel(db, execution_id)
    return status(db, execution_id)


# Reversão ----------------------------------------------------------------------


def _not_reversed(db, entry_id):
    latest = db.execute(
        "SELECT state FROM journal WHERE reverses = ? ORDER BY seq DESC LIMIT 1",
        (entry_id,),
    ).fetchone()
    return latest is None or latest["state"] == "nao_executada"


def _reversible(db, execution_id, entry_ids=None):
    rows = db.execute(
        """
        SELECT * FROM journal
        WHERE execution_id = ? AND action = 'executar'
          AND state IN ('confirmada', 'recuperada')
        ORDER BY seq DESC
        """,
        (execution_id,),
    ).fetchall()
    found = [entry for entry in rows if _not_reversed(db, entry["id"])]
    if entry_ids is None:
        return found
    wanted = set(entry_ids)
    selected = [entry for entry in found if entry["id"] in wanted]
    if len(selected) != len(wanted):
        raise ValueError("A seleção contém entradas que não podem ser revertidas.")
    return selected


def reverse(db, execution_id, entry_ids=None, *, confirm=None, operator):
    """Desfaz o lote, da última escrita para a primeira.

    O que foi para a Lixeira volta primeiro, se a entrada ainda existir e o
    caminho original estiver livre. Arquivos e pastas movidas voltam ao lugar
    de origem, as pastas só se a subárvore continuar igual à varredura. Pastas
    criadas pelo lote saem só se estiverem vazias. Pastas que já existiam nunca
    são removidas.
    """
    operator = _operator(operator)
    with transaction(db, write=False):
        execution = _execution(db, execution_id)
        entries = _reversible(db, execution_id, entry_ids)
        open_entries = db.execute(
            """
            SELECT 1 FROM journal
            WHERE execution_id = ? AND state IN ('pendente', 'intervencao')
            """,
            (execution_id,),
        ).fetchone()
    if execution["state"] == "em_andamento":
        raise ValueError("Retome ou cancele o lote interrompido antes de revertê-lo.")
    if open_entries:
        raise ValueError("Use recuperar antes de reverter este lote.")
    if not entries:
        raise ValueError("Não há escritas deste lote a reverter.")
    code = sha256(
        json.dumps([execution_id, "reverter", [e["id"] for e in entries]]).encode()
    ).hexdigest()[:TOKEN_LENGTH]
    restores = [e for e in entries if e["kind"] in _DELETES]
    summary = {
        "execucao": execution_id,
        "confirmacao": code,
        "arquivos": sum(1 for e in entries if e["kind"] == "mover_arquivo"),
        "transferencias": sum(1 for e in entries if e["kind"] == "transferir_arquivo"),
        "pastas_movidas": sum(1 for e in entries if e["kind"] == "mover_pasta"),
        "pastas": sum(1 for e in entries if e["kind"] == "criar_pasta"),
        "restaurar_da_lixeira": len(restores),
        "riscos": (
            # No espelho, restaurar pela Lixeira do Windows pode criar um arquivo
            # novo na nuvem. A lixeira do Drive mantém o item original.
            {"restauracao_pela_lixeira_do_windows": len(restores)}
            if restores and execution["synchronized"]
            else {}
        ),
    }
    if confirm is None:
        return {
            **summary,
            "itens": [
                {
                    "entrada": entry["id"],
                    "tipo": entry["kind"],
                    **(
                        {
                            "de": entry["recycle_entry"],
                            "para": entry["source"],
                            # A tela avisa: o que saiu da Lixeira não volta pelo app.
                            "lixeira_esvaziada": not entry["recycle_entry"]
                            or is_absent(local_path(entry["recycle_entry"])),
                        }
                        if entry["kind"] in _DELETES
                        else {"de": entry["destination"], "para": entry["source"]}
                    ),
                }
                for entry in entries[:50]
            ],
        }
    if confirm != code:
        raise ValueError(
            "As escritas a reverter mudaram ou o código não confere. "
            "Consulte a nova prévia."
        )
    _durable(db)
    results = []
    with _locks(db, _execution_roots(execution)):
        for root_id in set(_execution_roots(execution)):
            _checked(db, root_id)
        for entry in entries:

            def recheck(entry=entry):
                if not _not_reversed(db, entry["id"]):
                    raise Refused("reversao_mudou")
                if not all(
                    roots.authorized_now(db, root)
                    for root in _execution_roots(execution)
                ):
                    raise Refused("raiz_sem_autorizacao")

            anchors = _anchors(db, execution, {**entry, "action": "reverter"})
            if entry["kind"] == "criar_pasta":
                result = _remove_folder(db, execution, entry, operator, recheck)
            elif entry["kind"] in _DELETES:
                result = _restore(db, execution, entry, operator, recheck)
            elif entry["kind"] == "transferir_arquivo":
                result = _untransfer(db, execution, entry, operator, recheck)
            elif entry["kind"] == "mover_pasta":
                # A pasta volta só se a subárvore continuar igual à varredura.
                try:
                    with transaction(db, write=False):
                        subtree, mirror = _operation_subtree(
                            db, execution, entry["operation_id"]
                        )
                except Refused as error:
                    results.append(
                        {
                            "entrada": entry["id"],
                            "tipo": entry["kind"],
                            "id": None,
                            "estado": "bloqueada",
                            "codigo": error.code,
                        }
                    )
                    continue
                result = _move_folder(
                    db,
                    execution,
                    {
                        "position": entry["position"],
                        "action": "reverter",
                        "reverses": entry["id"],
                        "operation_id": entry["operation_id"],
                        "approval_id": entry["approval_id"],
                        "source": entry["destination"],
                        "destination": entry["source"],
                        "subtree": subtree,
                        "mirror": mirror,
                        "expected": entry["destination_fingerprint"],
                        "anchors": anchors,
                        "recheck": recheck,
                    },
                    operator,
                )
            else:
                result = _move(
                    db,
                    execution,
                    {
                        "position": entry["position"],
                        "action": "reverter",
                        "reverses": entry["id"],
                        "operation_id": entry["operation_id"],
                        "approval_id": entry["approval_id"],
                        "source": entry["destination"],
                        "destination": entry["source"],
                        "expected": entry["destination_fingerprint"],
                        "anchors": anchors,
                        "recheck": recheck,
                    },
                    operator,
                )
            results.append({"entrada": entry["id"], "tipo": entry["kind"], **result})
    return {**summary, "itens": results}


# Consulta e sincronização ------------------------------------------------------


def status(db, execution_id):
    with transaction(db, write=False):
        execution = _execution(db, execution_id)
        states = dict.fromkeys(ITEM_STATES, 0)
        kinds = {}
        for row in db.execute(
            """
            SELECT kind, state, count(*) AS total FROM execution_items
            WHERE execution_id = ? GROUP BY kind, state
            """,
            (execution_id,),
        ):
            states[row["state"]] += row["total"]
            kinds[row["kind"]] = kinds.get(row["kind"], 0) + row["total"]
        problems = [
            {
                "posicao": row["position"],
                "tipo": row["kind"],
                "operacao": row["operation_id"],
                "origem": row["source"],
                "destino": row["destination"],
                "estado": row["state"],
                "motivo": row["reason"],
            }
            for row in db.execute(
                """
                SELECT * FROM execution_items
                WHERE execution_id = ? AND state IN ('bloqueada', 'falhou')
                ORDER BY position LIMIT 50
                """,
                (execution_id,),
            )
        ]
        journal_counts = db.execute(
            """
            SELECT coalesce(sum(action = 'reverter' AND state IN ('confirmada', 'recuperada')), 0)
                       AS reverted,
                   coalesce(sum(state IN ('pendente', 'intervencao')), 0) AS open
            FROM journal WHERE execution_id = ?
            """,
            (execution_id,),
        ).fetchone()
        sync = "nao_se_aplica"
        if execution["synchronized"]:
            # Vale a conferência mais recente que cobre a última escrita do lote.
            row = db.execute(
                """
                SELECT c.result FROM execution_sync_checks AS c
                WHERE c.execution_id = ? AND c.through_seq >= (
                    SELECT max(seq) FROM journal WHERE execution_id = ?
                )
                ORDER BY c.id DESC LIMIT 1
                """,
                (execution_id, execution_id),
            ).fetchone()
            sync = "pendente" if row is None else row["result"]
    return {
        "execucao": execution_id,
        "plano_id": execution["plan_id"],
        "estado": execution["state"],
        "operador": execution["operator"],
        "manifesto": execution["manifest"],
        "sincronizacao": sync,
        "iniciada_em_utc": execution["started_at"],
        "pausada_em_utc": execution["paused_at"],
        "encerrada_em_utc": execution["finished_at"],
        "itens": states,
        "por_tipo": kinds,
        "revertidas": journal_counts["reverted"],
        "tentativas_em_aberto": journal_counts["open"],
        "problemas": problems,
    }


def list_executions(db, plan_id=None):
    with transaction(db, write=False):
        rows = db.execute(
            "SELECT id FROM executions"
            + ("" if plan_id is None else " WHERE plan_id = ?")
            + " ORDER BY started_at, id",
            () if plan_id is None else (plan_id,),
        ).fetchall()
    return [status(db, row["id"]) for row in rows]


def journal(db, execution_id, *, after=0):
    if after < 0:
        raise ValueError("O cursor do journal deve ser positivo ou zero.")
    with transaction(db, write=False):
        execution = _execution(db, execution_id)
        sync = (
            """coalesce((
                SELECT c.result FROM execution_sync_checks AS c
                WHERE c.execution_id = j.execution_id AND c.through_seq >= j.seq
                ORDER BY c.id DESC LIMIT 1
            ), 'pendente')"""
            if execution["synchronized"]
            else "'nao_se_aplica'"
        )
        rows = db.execute(
            f"""
            SELECT seq, id, position AS posicao, kind AS tipo, action AS acao,
                   reverses AS reverte, operation_id AS operacao,
                   approval_id AS aprovacao, deletion_id AS exclusao,
                   deletion_approval_id AS aprovacao_exclusao,
                   recycle_entry AS entrada_lixeira,
                   source AS origem, destination AS destino,
                   state AS estado, operator AS operador,
                   started_at AS iniciado_em_utc, checked_at AS conferido_em_utc,
                   error_code AS codigo, {sync} AS sincronizacao
            FROM journal AS j WHERE execution_id = ? AND seq > ?
            ORDER BY seq LIMIT 51
            """,
            (execution_id, after),
        ).fetchall()
    return {
        "execucao": execution_id,
        "itens": [dict(row) for row in rows[:50]],
        "proximo_cursor": rows[49]["seq"] if len(rows) > 50 else None,
    }


def confirm_sync(db, execution_id, *, result, through=None, operator):
    """Registra o que o operador conferiu no site do Drive até um ponto do journal."""
    if result not in ("confirmada", "divergente"):
        raise ValueError("Informe confirmada ou divergente.")
    operator = _operator(operator)
    with transaction(db):
        execution = _execution(db, execution_id)
        if not execution["synchronized"]:
            raise ValueError(
                "A sincronização só se aplica a lotes no espelho do Drive."
            )
        seqs = db.execute(
            "SELECT min(seq) AS first, max(seq) AS last FROM journal WHERE execution_id = ?",
            (execution_id,),
        ).fetchone()
        through = seqs["last"] if through is None else through
        if seqs["last"] is None or not seqs["first"] <= through <= seqs["last"]:
            raise ValueError("Informe um ponto existente do journal deste lote.")
        if db.execute(
            """
            SELECT 1 FROM journal WHERE execution_id = ? AND seq <= ?
              AND state IN ('pendente', 'intervencao')
            """,
            (execution_id, through),
        ).fetchone():
            raise ValueError("Resolva as tentativas pendentes antes de conferir.")
        check = db.execute(
            """
            INSERT INTO execution_sync_checks (execution_id, through_seq, result, operator)
            VALUES (?, ?, ?, ?)
            """,
            (execution_id, through, result, operator),
        ).lastrowid
    return {
        "execucao": execution_id,
        "conferencia": check,
        "ate": through,
        "sincronizacao": result,
    }
