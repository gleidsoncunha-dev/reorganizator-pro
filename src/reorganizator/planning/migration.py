"""Execução, recuperação e reversão de planos no laboratório."""

import json
from contextlib import contextmanager
from hashlib import sha256
from uuid import uuid4

import ntsecuritycon
import win32api
import win32con

from ..catalog import transaction
from ..classification.review import review_mark
from ..inventory import POLICY_VERSION
from ..windows import UnsafePathError, directory_handle, directory_identity, path_handle
from . import simulation
from .migration_lab import lab_area, lab_file, open_lab
from .migration_windows import (
    RenameError,
    evidence,
    is_absent,
    rename_without_replacement,
    verify_directory,
    verify_name,
)

_CONFIRMED = ("confirmada", "recuperada")
_UNRESOLVED = ("pendente", "intervencao")


def _approved(db, workspace, lab, plan_id, operation_id, exclude=""):
    plan = simulation._plan(db, plan_id)
    area = lab_area(workspace, lab)
    if (
        plan_id != lab["plan_id"]
        or plan["verification"] != "disco"
        or plan["policy_version"] != POLICY_VERSION
        or plan["source_root"] != str(area / "origem")
        or plan["destination_root"] != str(area / "destino")
        or plan["root_identity"] != lab["source_identity"]
        or plan["review_mark"] != review_mark(db, plan["classification_id"])
    ):
        raise ValueError(
            "O plano está desatualizado ou fora das raízes do laboratório."
        )
    row = db.execute(
        """
        SELECT o.*, r.id AS approval_id, fixture.digest AS fixture_digest
        FROM operations AS o
        JOIN migration_fixture_files AS fixture ON fixture.operation_id = o.id
        JOIN reviews AS r ON r.id = (
            SELECT max(id) FROM reviews
            WHERE operation_id = o.id AND action IN ('aprovar', 'rejeitar')
        )
        WHERE o.id = ? AND o.plan_id = ? AND o.kind = 'arquivo'
          AND o.state = 'liberada' AND r.action = 'aprovar'
          AND r.operation_fingerprint = o.fingerprint
        """,
        (operation_id, plan_id),
    ).fetchone()
    if row is None or not row["source_token"]:
        raise ValueError(
            "A operação precisa de aprovação válida para um arquivo regular."
        )
    previous = db.execute(
        """
        SELECT state, approval_id FROM migration_journal
        WHERE operation_id = ? AND action = 'executar' AND id <> ?
        ORDER BY seq DESC LIMIT 1
        """,
        (operation_id, exclude),
    ).fetchone()
    if previous is not None:
        if previous["state"] in (*_UNRESOLVED, *_CONFIRMED):
            raise ValueError("A operação já tem uma execução registrada.")
        if previous["approval_id"] >= row["approval_id"]:
            raise ValueError("Uma tentativa interrompida exige nova aprovação.")
    return dict(row)


def _selection(ids):
    distinct = tuple(dict.fromkeys(ids))
    if not 1 <= len(distinct) <= 50:
        raise ValueError("Selecione entre 1 e 50 itens por lote.")
    return distinct


def _preview(lab, action, entries, confirm):
    digest = sha256(json.dumps([lab["id"], action, entries]).encode()).hexdigest()
    if confirm is not None and confirm != digest:
        raise ValueError("O código de confirmação não confere com a seleção atual.")
    return {"laboratorio": lab["id"], "acao": action, "confirmacao": digest}


@contextmanager
def _parents(workspace, lab, action, source_rel, destination_rel, *, rename=False):
    areas = ("origem", "destino") if action == "executar" else ("destino", "origem")
    roots = (lab["source_identity"], lab["destination_identity"])
    if action == "reverter":
        roots = roots[::-1]
    area = lab_area(workspace, lab)
    source = lab_file(area, areas[0], source_rel)
    destination = lab_file(area, areas[1], destination_rel)
    with (
        directory_handle(
            source.parent,
            expected_root=(area / areas[0], roots[0]),
            require_local=True,
        ) as (_, source_info),
        directory_handle(
            destination.parent,
            (ntsecuritycon.FILE_ADD_FILE | win32con.SYNCHRONIZE) if rename else 0,
            expected_root=(area / areas[1], roots[1]),
            require_local=True,
            share_final_write=rename,
        ) as (destination_handle, destination_info),
    ):
        if source_info[4] != destination_info[4]:
            raise UnsafePathError("Os caminhos não pertencem ao mesmo volume.")
        yield (
            source,
            destination,
            directory_identity(source_info),
            directory_identity(destination_info),
            destination_handle,
        )


@contextmanager
def _file(path, *, rename=False):
    access = ntsecuritycon.FILE_READ_DATA | (win32con.DELETE if rename else 0)
    with path_handle(
        path, access, share_write=False, no_recall=True, strict_missing=True
    ) as (handle, _):
        verify_name(handle, path)
        yield handle


def _finish(db, entry_id, state, *, fingerprint=None, error=None):
    db.execute(
        """
        UPDATE migration_journal SET state = ?, destination_fingerprint = ?,
               error_code = ?, checked_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
        WHERE id = ?
        """,
        (state, fingerprint, error, entry_id),
    )
    return {"id": entry_id, "estado": state, "codigo": error}


def _recover_entry(db, workspace, lab, entry, *, error=None):
    error = error or entry["error_code"]
    state, fingerprint = "intervencao", None
    try:
        with _parents(
            workspace, lab, entry["action"], entry["source"], entry["destination"]
        ) as (source, destination, source_parent, destination_parent, _):
            if (source_parent, destination_parent) != (
                entry["source_parent_identity"],
                entry["destination_parent_identity"],
            ):
                raise UnsafePathError("Uma pasta da operação mudou de identidade.")
            if is_absent(source):
                with _file(destination) as handle:
                    observed, digest = evidence(
                        handle, expected=entry["source_fingerprint"], allow_rename=True
                    )
                    if digest == entry["digest"] and is_absent(source):
                        state, fingerprint = "recuperada", observed
            else:
                with _file(source) as handle:
                    _, digest = evidence(handle, expected=entry["source_fingerprint"])
                    if digest == entry["digest"] and is_absent(destination):
                        state = "nao_executada"
            return _finish(
                db,
                entry["id"],
                state,
                fingerprint=fingerprint,
                error=error
                or ("estado_inconclusivo" if state == "intervencao" else None),
            )
    except ValueError, OSError:
        return _finish(db, entry["id"], "intervencao", error=error or "acesso_incerto")


def _move(db, workspace, lab, item, *, recheck):
    entry_id = uuid4().hex
    try:
        with (
            _parents(
                workspace,
                lab,
                item["action"],
                item["source"],
                item["destination"],
                rename=True,
            ) as (
                source,
                destination,
                source_parent,
                destination_parent,
                destination_handle,
            ),
            _file(source, rename=True) as handle,
        ):
            if not is_absent(destination):
                raise UnsafePathError("O destino está ocupado.")
            fingerprint, digest = evidence(handle, expected=item["fingerprint"])
            if digest != item["digest"]:
                raise UnsafePathError("O arquivo mudou desde a conferência.")
            if item["parents"] != (
                source_parent,
                destination_parent,
            ):
                raise UnsafePathError("Uma pasta da operação mudou de identidade.")
            with transaction(db):
                recheck()
                db.execute(
                    """
                    INSERT INTO migration_journal
                        (id, plan_id, operation_id, approval_id, action, reverses,
                         source, destination, source_parent_identity,
                         destination_parent_identity, source_fingerprint, digest, operator)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        entry_id,
                        item["plan_id"],
                        item["operation_id"],
                        item["approval_id"],
                        item["action"],
                        item["reverses"],
                        item["source"],
                        item["destination"],
                        source_parent,
                        destination_parent,
                        fingerprint,
                        digest,
                        win32api.GetUserName(),
                    ),
                )

            # O primeiro COMMIT é durável. Uma falha abaixo preserva a intenção.
            with transaction(db):
                recheck(entry_id)
                verify_directory(
                    destination_handle, destination.parent, destination_parent
                )
                rename_without_replacement(handle, destination, destination_handle)
                verify_directory(
                    destination_handle, destination.parent, destination_parent
                )
                verify_name(handle, destination)
                moved, digest_after = evidence(
                    handle, expected=fingerprint, allow_rename=True
                )
                if digest_after != digest or not is_absent(source):
                    raise UnsafePathError(
                        "Não foi possível confirmar a integridade após mover."
                    )
                return _finish(db, entry_id, "confirmada", fingerprint=moved)
    except (OSError, ValueError) as error:
        code = error.code if isinstance(error, RenameError) else "verificacao_recusada"
        entry = db.execute(
            "SELECT * FROM migration_journal WHERE id = ?", (entry_id,)
        ).fetchone()
        if entry is None:
            return {"estado": "bloqueada", "codigo": code}
        with transaction(db):
            return _recover_entry(db, workspace, lab, entry, error=code)


def execute(lab_id, plan_id, operation_ids, *, confirm=None):
    with open_lab(lab_id) as (workspace, lab, db):
        with transaction(db, write=False):
            rows = []
            for operation_id in _selection(operation_ids):
                row = _approved(db, workspace, lab, plan_id, operation_id)
                with _parents(
                    workspace, lab, "executar", row["source"], row["target"]
                ) as (_, _, source_parent, destination_parent, _):
                    rows.append((row, (source_parent, destination_parent)))
            preview = _preview(lab, "executar", rows, confirm)
        order = [row["id"] for row, _ in rows]
        if confirm is None:
            return {
                **preview,
                "operacoes": order,
                "itens": [
                    {
                        "operacao": row["id"],
                        "origem": row["source"],
                        "destino": row["target"],
                        "aprovacao": row["approval_id"],
                    }
                    for row, _ in rows
                ],
            }
        results = []
        for row, parents in rows:
            operation_id = row["id"]

            def recheck(exclude="", *, row=row):
                current = _approved(db, workspace, lab, plan_id, row["id"], exclude)
                if current != row:
                    raise ValueError("A aprovação ou a operação mudou.")

            item = {
                "plan_id": plan_id,
                "operation_id": operation_id,
                "action": "executar",
                "approval_id": row["approval_id"],
                "reverses": None,
                "source": row["source"],
                "destination": row["target"],
                "fingerprint": row["source_token"],
                "digest": row["fixture_digest"],
                "parents": parents,
            }
            results.append(
                {
                    "operacao": operation_id,
                    **_move(db, workspace, lab, item, recheck=recheck),
                }
            )
        return {**preview, "itens": results}


def _reversible(db, entry_id, exclude=""):
    entry = db.execute(
        "SELECT * FROM migration_journal WHERE id = ? AND action = 'executar'",
        (entry_id,),
    ).fetchone()
    if entry is None or entry["state"] not in _CONFIRMED:
        raise ValueError("A reversão exige uma execução confirmada.")
    latest = db.execute(
        "SELECT id, state FROM migration_journal WHERE reverses = ? AND id <> ? ORDER BY seq DESC LIMIT 1",
        (entry_id, exclude),
    ).fetchone()
    if latest is not None and latest["state"] != "nao_executada":
        raise ValueError("A execução já tem uma reversão registrada.")
    return dict(entry), latest["id"] if latest else None


def reverse(lab_id, entry_ids, *, confirm=None):
    with open_lab(lab_id) as (workspace, lab, db):
        rows = [_reversible(db, entry_id) for entry_id in _selection(entry_ids)]
        preview = _preview(lab, "reverter", rows, confirm)
        if confirm is None:
            return {
                **preview,
                "execucoes": [entry["id"] for entry, _ in rows],
                "itens": [
                    {
                        "execucao": entry["id"],
                        "origem": entry["destination"],
                        "destino": entry["source"],
                    }
                    for entry, _ in rows
                ],
            }
        results = []
        for entry, previous_id in sorted(
            rows, key=lambda row: row[0]["seq"], reverse=True
        ):

            def recheck(exclude="", *, entry=entry, previous_id=previous_id):
                if _reversible(db, entry["id"], exclude) != (entry, previous_id):
                    raise ValueError("A execução original ou a reversão mudou.")

            item = {
                **entry,
                "action": "reverter",
                "reverses": entry["id"],
                "source": entry["destination"],
                "destination": entry["source"],
                "fingerprint": entry["destination_fingerprint"],
                "parents": (
                    entry["destination_parent_identity"],
                    entry["source_parent_identity"],
                ),
            }
            results.append(
                {
                    "execucao": entry["id"],
                    **_move(db, workspace, lab, item, recheck=recheck),
                }
            )
        return {**preview, "itens": results}


def recover(lab_id):
    with open_lab(lab_id) as (workspace, lab, db):
        rows = db.execute(
            "SELECT * FROM migration_journal WHERE state IN (?, ?) ORDER BY seq",
            _UNRESOLVED,
        ).fetchall()
        results = []
        for entry in rows:
            with transaction(db):
                results.append(_recover_entry(db, workspace, lab, entry))
        return {"laboratorio": lab_id, "itens": results}


_SYNC_RESULTS = ("confirmada", "divergente")


def _sync_column(lab):
    # A confirmação no disco e a situação na nuvem são evidências distintas.
    # No Drive, só o operador atesta o que o site mostra depois das ações.
    if lab["volume_profile"] == "ntfs_local":
        return "'nao_se_aplica'"
    return """coalesce((
        SELECT c.result FROM migration_sync_checks AS c
        WHERE c.through_seq >= j.seq ORDER BY c.id DESC LIMIT 1
    ), 'pendente')"""


def confirm_sync(lab_id, *, result, through=None, operator):
    """Registra o que o operador conferiu no site do Drive até um ponto do journal."""
    if result not in _SYNC_RESULTS:
        raise ValueError("Informe confirmada ou divergente.")
    if not operator or not operator.strip():
        raise ValueError("Informe o operador que conferiu o site.")
    with open_lab(lab_id) as (_, lab, db), transaction(db):
        if lab["volume_profile"] != "google_drive":
            raise ValueError("A sincronização só se aplica ao laboratório no Drive.")
        last = db.execute("SELECT max(seq) AS seq FROM migration_journal").fetchone()[
            "seq"
        ]
        through = last if through is None else through
        if last is None or not 1 <= through <= last:
            raise ValueError("Informe um ponto existente do journal.")
        open_entries = db.execute(
            "SELECT 1 FROM migration_journal WHERE seq <= ? AND state IN (?, ?)",
            (through, *_UNRESOLVED),
        ).fetchone()
        if open_entries:
            raise ValueError("Resolva as tentativas pendentes antes de conferir.")
        check = db.execute(
            """
            INSERT INTO migration_sync_checks (lab_id, through_seq, result, operator)
            VALUES (?, ?, ?, ?)
            """,
            (lab_id, through, result, operator.strip()),
        ).lastrowid
        return {
            "laboratorio": lab_id,
            "conferencia": check,
            "ate": through,
            "sincronizacao": result,
        }


def journal(lab_id, *, after=0):
    if after < 0:
        raise ValueError("O cursor do journal deve ser positivo ou zero.")
    with open_lab(lab_id) as (_, lab, db):
        rows = db.execute(
            f"""
            SELECT seq, id, plan_id AS plano, operation_id AS operacao,
                   approval_id AS aprovacao, action AS acao, reverses AS reverte,
                   source AS origem, destination AS destino, digest AS sha256,
                   state AS estado, operator AS operador, started_at AS iniciado_em_utc,
                   checked_at AS conferido_em_utc, error_code AS codigo,
                   {_sync_column(lab)} AS sincronizacao
            FROM migration_journal AS j WHERE seq > ? ORDER BY seq LIMIT 51
            """,
            (after,),
        ).fetchall()
        return {
            "laboratorio": lab_id,
            "perfil": lab["volume_profile"],
            "itens": [dict(row) for row in rows[:50]],
            "proximo_cursor": rows[49]["seq"] if len(rows) > 50 else None,
        }
