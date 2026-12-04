"""Exclusões do plano: sugestões, marcação, revalidação e aprovação (SPEC §6, §8.5).

Nenhuma função deste módulo apaga, move ou altera itens. O disco é consultado
só por metadados. Regras sugerem exclusões, mas só a aprovação do operador as
leva ao executor, e essa aprovação é separada da aprovação das movimentações.

Motivos e condições:

- ``copia_exata``: SHA-256 dos dois arquivos calculado na varredura do plano,
  igual, com a impressão digital atual de ambos. A cópia mantida não pode estar
  em outra exclusão.
- ``residuo``: nome que casa com um padrão de resíduo da revisão de regras do
  plano. Nunca por semelhança de nome.
- ``pasta_vazia``: pasta cujo conteúdo conhecido sai inteiro pelas demais
  operações do plano. O executor só a envia à Lixeira se a encontrar vazia.
- ``decisao_operador``: marcação manual com motivo escrito.
- ``origem_ja_transferida``: arquivo "presente igual" por SHA-256 numa
  conferência entre duas pastas (SPEC §8.8). A revalidação confere a cópia no
  destino, no disco, com a impressão digital da conferência.
"""

import json
from collections import defaultdict
from datetime import UTC
from fnmatch import fnmatchcase
from hashlib import sha256
from pathlib import PurePosixPath

import pywintypes
import win32file

from .. import transfer
from ..catalog import transaction
from ..classification.config import Revision
from ..classification.service import classification_run
from ..inventory import protection_reason
from ..roots import DRIVE_TEMPORARY
from ..windows import (
    UnsafePathError,
    directory_handle,
    local_path,
    verified_file,
    windows_key,
)
from . import simulation
from .paths import ancestors, is_protected, join

KINDS = ("excluir_arquivo", "excluir_pasta_vazia")
REASONS = (
    "copia_exata",
    "residuo",
    "origem_ja_transferida",
    "pasta_vazia",
    "decisao_operador",
)
SITUATIONS = simulation.SITUATIONS
TOKEN_LENGTH = simulation.TOKEN_LENGTH
NOTICE = "Simulação: nenhum arquivo ou pasta foi enviado à Lixeira."

DECISIONS = """
    SELECT d.*, CASE
        WHEN r.id IS NULL THEN 'pendente'
        WHEN r.deletion_fingerprint <> d.fingerprint THEN 'revalidacao_pendente'
        WHEN r.action = 'aprovar' THEN 'aprovada'
        ELSE 'rejeitada'
    END AS decision, r.id AS review_id
    FROM deletions AS d
    LEFT JOIN deletion_reviews AS r ON r.id = (
        SELECT max(id) FROM deletion_reviews WHERE deletion_id = d.id
    )
    WHERE d.plan_id = ?
"""


def _residues(db, plan):
    run = classification_run(db, plan["classification_id"])
    return Revision.model_validate_json(run["snapshot"]).nomenclatura.residuos


def _residue(name, patterns):
    folded = name.casefold()
    return next(
        (pattern for pattern in patterns if fnmatchcase(folded, pattern.casefold())),
        None,
    )


class _Context:
    """O que as demais operações do plano fazem com cada caminho de origem."""

    def __init__(self, db, plan):
        self.db = db
        self.plan = plan
        self.leaving = {}
        self.moved_folders = {}
        self.receiving = set()
        for row in db.execute(
            simulation.DECISIONS
            + """
            AND (decision <> 'rejeitada' OR EXISTS (
                SELECT 1 FROM journal AS j
                WHERE j.operation_id = o.id AND j.action = 'executar'
                  AND j.state IN ('confirmada', 'recuperada')
            ))
            """,
            (plan["id"],),
        ):
            key = windows_key(row["source"])
            self.leaving[key] = row["id"]
            if row["kind"] == "diretorio":
                self.moved_folders[key] = row["id"]
            target = windows_key(join(plan["destination_root"], row["target"]))
            self.receiving.add(target)
            for ancestor in ancestors(row["target"]):
                self.receiving.add(
                    windows_key(join(plan["destination_root"], ancestor))
                )
        self.deleted = {
            windows_key(row["path"]): row
            for row in db.execute(
                DECISIONS + " AND decision <> 'rejeitada'", (plan["id"],)
            )
        }
        self._children = {}
        self._empties = {}

    def children(self, path):
        if path not in self._children:
            self._children[path] = self.db.execute(
                "SELECT path, name, kind FROM items WHERE run_id = ? AND parent = ?",
                (self.plan["inventory_id"], path),
            ).fetchall()
        return self._children[path]

    def receives(self, path):
        return windows_key(join(self.plan["source_root"], path)) in self.receiving

    def inside_moved_folder(self, path):
        for ancestor in ancestors(path):
            owner = self.moved_folders.get(windows_key(ancestor))
            if owner is not None:
                return owner
        return None

    def empties(self, path, deletions=None):
        """A pasta fica sem nenhum item conhecido depois das demais operações."""
        deletions = self.deleted if deletions is None else deletions
        if path in self._empties:
            return self._empties[path]
        children = self.children(path)
        result = bool(children)
        for child in children:
            key = windows_key(child["path"])
            if key in self.leaving:
                continue
            marked = deletions.get(key)
            if child["kind"] == "arquivo" and marked and marked["kind"] == KINDS[0]:
                continue
            if (
                child["kind"] == "diretorio"
                and marked
                and marked["kind"] == KINDS[1]
                and self.empties(child["path"], deletions)
            ):
                continue
            result = False
            break
        self._empties[path] = result
        return result


def _file_hash(db, inventory_id, path):
    return db.execute(
        """
        SELECT h.digest, i.size FROM file_hashes AS h
        JOIN items AS i ON i.run_id = h.inventory_id AND i.path = h.path
        WHERE h.inventory_id = ? AND h.path = ? AND h.algorithm = 'sha256'
          AND i.kind = 'arquivo' AND i.fingerprint IS NOT NULL
          AND h.fingerprint = i.fingerprint
        """,
        (inventory_id, path),
    ).fetchone()


def _folder_check(plan, row, context):
    """Confere a pasta pelos metadados que não mudam quando o conteúdo sai."""
    token = f"pasta:{row['item_created']}"
    if plan["verification"] != "disco":
        return token, [("origem_nao_verificavel", "bloqueio")]
    root = local_path(plan["source_root"])
    path = root.joinpath(*row["path"].split("/"))
    known = {child["name"] for child in context.children(row["path"])}
    try:
        with directory_handle(
            path, expected_root=(root, plan["root_identity"]), require_local=True
        ) as (_, info):
            if info[1].astimezone(UTC).isoformat() != row["item_created"]:
                return token, [("origem_alterada", "bloqueio")]
            try:
                listing = list(win32file.FindFilesIterator(str(path / "*")))
            except pywintypes.error:
                return token, [("acesso_desconhecido", "bloqueio")]
    except UnsafePathError:
        return token, [("origem_alterada", "bloqueio")]
    except FileNotFoundError, NotADirectoryError:
        return token, [("origem_ausente", "bloqueio")]
    except OSError:
        return token, [("acesso_desconhecido", "bloqueio")]
    reasons = []
    for attributes, *_, name, _ in listing:
        if name in (".", "..") or name in known:
            continue
        directory = bool(attributes & 0x10)
        if (
            protection_reason(name, directory=directory)
            or name.casefold() in DRIVE_TEMPORARY
        ):
            reasons.append(("ramo_excluido", "bloqueio"))
        else:
            reasons.append(("conteudo_permanece", "bloqueio"))
    return token, reasons


def _evaluate_one(db, plan, row, context, patterns, cache):
    reasons = {}

    def flag(reason, severity="bloqueio", related=None):
        reasons.setdefault((reason, severity), related)

    token = None
    if row["item_kind"] is None:
        flag("origem_ausente")
        return token, reasons
    path = row["path"]
    if is_protected(path):
        flag("politica_de_exclusao")
    expected = "arquivo" if row["kind"] == KINDS[0] else "diretorio"
    if row["item_kind"] != expected:
        flag("tipo_incompativel")
        return token, reasons
    key = windows_key(path)
    if key in context.leaving:
        flag("item_com_movimento", related=str(context.leaving[key]))
    owner = context.inside_moved_folder(path)
    if owner is not None:
        flag("dentro_de_pasta_movida", related=str(owner))

    if row["kind"] == KINDS[0]:
        if not row["item_fingerprint"]:
            flag("identidade_nao_confirmada")
        else:
            token, found = simulation._source_check(
                plan,
                {
                    "source": path,
                    "size": row["size"],
                    "modified_at": row["modified_at"],
                    "attributes": row["attributes"],
                    "fingerprint": row["item_fingerprint"],
                },
                cache,
            )
            for reason, severity in found:
                flag(reason, severity)
    else:
        if not row["listed"]:
            flag("acesso_incerto")
        token, found = _folder_check(plan, row, context)
        for reason, severity in found:
            flag(reason, severity)
        if context.receives(path):
            flag("pasta_recebe_itens")
        if not context.empties(path):
            flag("conteudo_permanece")

    if row["reason"] == "copia_exata":
        _check_copy(db, plan, row, context, cache, flag)
    elif row["reason"] == "residuo":
        if _residue(PurePosixPath(path).name, patterns) is None:
            flag("residuo_nao_confirmado")
    elif row["reason"] == "origem_ja_transferida":
        _check_transferred(db, plan, row, context, flag)
    return token, reasons


def _transfer_evidence(db, evidence):
    """Item "presente igual" por SHA-256 que sustenta a exclusão, se ainda existe."""
    return db.execute(
        """
        SELECT i.*, d.source AS destination_root, d.root_identity
        FROM transfer_check_items AS i
        JOIN transfer_checks AS c ON c.id = i.check_id
        JOIN scan_runs AS d ON d.id = c.destination_run_id
        WHERE i.check_id = ? AND c.mode = 'pastas' AND i.result = 'presente_igual'
          AND i.kind = 'arquivo' AND i.destination = ? AND i.sha256 = ?
          AND i.source_fingerprint = ? AND i.destination_fingerprint = ?
        LIMIT 1
        """,
        (
            evidence.get("conferencia"),
            evidence.get("destino_relativo"),
            evidence.get("sha256"),
            evidence.get("origem_impressao"),
            evidence.get("destino_impressao"),
        ),
    ).fetchone()


def _check_transferred(db, plan, row, context, flag):
    """Confere a cópia no destino sobre o estado atual do disco (SPEC §8.5)."""
    evidence = json.loads(row["evidence"])
    found = _transfer_evidence(db, evidence)
    if found is None:
        flag("conferencia_nao_confirmada")
        return
    if row["item_fingerprint"] != evidence.get("origem_impressao"):
        flag("conferencia_desatualizada")
    destination = join(found["destination_root"], found["destination"])
    inside = transfer.relative_to(destination, plan["source_root"])
    if inside is not None:
        key = windows_key(inside)
        if key in context.deleted:
            flag("destino_excluido", related=inside)
        if key in context.leaving or context.inside_moved_folder(inside) is not None:
            flag("destino_no_plano", related=inside)
    if plan["verification"] != "disco":
        return
    root = local_path(found["destination_root"])
    try:
        with verified_file(
            local_path(destination),
            root,
            found["root_identity"],
            found["destination_fingerprint"],
        ):
            pass
    except FileNotFoundError, NotADirectoryError:
        flag("destino_ausente", related=destination)
    except UnsafePathError:
        flag("destino_alterado", related=destination)
    except OSError:
        flag("destino_inacessivel", related=destination)


def _check_copy(db, plan, row, context, cache, flag):
    kept = row["kept"]
    evidence = json.loads(row["evidence"])
    mine = _file_hash(db, plan["inventory_id"], row["path"])
    theirs = _file_hash(db, plan["inventory_id"], kept)
    if (
        kept == row["path"]
        or mine is None
        or theirs is None
        or mine["digest"] != theirs["digest"]
        or mine["size"] != theirs["size"]
        or evidence.get("sha256") != mine["digest"]
    ):
        flag("copia_nao_confirmada", related=kept)
        return
    if windows_key(kept) in context.deleted:
        flag("copia_mantida_excluida", related=kept)
    if windows_key(kept) in context.leaving:
        # A cópia mantida é conferida onde estiver no momento da execução.
        return
    item = db.execute(
        """
        SELECT size, modified_at, attributes, fingerprint FROM items
        WHERE run_id = ? AND path = ?
        """,
        (plan["inventory_id"], kept),
    ).fetchone()
    _, found = simulation._source_check(plan, {"source": kept, **dict(item)}, cache)
    if found:
        flag("copia_mantida_alterada", related=kept)


def evaluate(db, plan):
    """Recalcula conflitos, situação e impressão digital das exclusões.

    Roda dentro da transação de escrita de ``simulation._revalidate``.
    """
    rows = db.execute(
        """
        SELECT d.*, i.kind AS item_kind, i.size, i.created_at AS item_created,
               i.modified_at, i.attributes, i.fingerprint AS item_fingerprint,
               l.path IS NOT NULL AS listed
        FROM deletions AS d
        LEFT JOIN items AS i ON i.run_id = ? AND i.path = d.path
        LEFT JOIN scan_listings AS l ON l.run_id = ? AND l.path = d.path
        WHERE d.plan_id = ? ORDER BY d.id
        """,
        (plan["inventory_id"], plan["inventory_id"], plan["id"]),
    ).fetchall()
    digest = sha256(f"exclusoes:{plan['id']}".encode())
    if rows:
        context = _Context(db, plan)
        patterns = _residues(db, plan)
        cache = {}
        updates, conflicts = [], []
        for row in rows:
            token, reasons = _evaluate_one(db, plan, row, context, patterns, cache)
            listed = sorted(
                (reason, severity, related)
                for (reason, severity), related in reasons.items()
            )
            state = (
                "bloqueada"
                if any(severity == "bloqueio" for _, severity, _ in listed)
                else "liberada"
            )
            fingerprint = sha256(
                json.dumps(
                    [
                        row["path"],
                        row["kind"],
                        row["reason"],
                        row["kept"],
                        row["note"],
                        token,
                        plan["revision"],
                        listed,
                    ],
                    ensure_ascii=False,
                ).encode()
            ).hexdigest()
            updates.append((token, state, fingerprint, row["id"]))
            conflicts.extend(
                (plan["id"], row["id"], reason, severity, related)
                for reason, severity, related in listed
            )
            digest.update(f"{row['id']}:{fingerprint}\n".encode())
        db.executemany(
            "UPDATE deletions SET source_token = ?, state = ?, fingerprint = ? WHERE id = ?",
            updates,
        )
        db.execute("DELETE FROM deletion_conflicts WHERE plan_id = ?", (plan["id"],))
        db.executemany(
            """
            INSERT INTO deletion_conflicts (plan_id, deletion_id, reason, severity, related)
            VALUES (?, ?, ?, ?, ?)
            """,
            conflicts,
        )
    db.execute(
        "UPDATE plans SET deletion_fingerprint = ? WHERE id = ?",
        (digest.hexdigest(), plan["id"]),
    )


# Sugestões e marcação -----------------------------------------------------------


def _insert(db, plan_id, rows, operator):
    db.executemany(
        """
        INSERT INTO deletions (plan_id, path, kind, reason, origin, note, kept,
                               evidence, bytes, operator)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            (
                plan_id,
                row["path"],
                row["kind"],
                row["reason"],
                row["origin"],
                row.get("note"),
                row.get("kept"),
                json.dumps(row.get("evidence", {}), ensure_ascii=False),
                row.get("bytes"),
                operator,
            )
            for row in rows
        ),
    )


def _context_key(row):
    # Cópias só são sugeridas dentro do mesmo cliente, ou do mesmo ramo quando
    # não há vínculo, para não apagar o contexto de outro cliente.
    if row["client_id"] is not None:
        return ("cliente", row["client_id"])
    return ("ramo", row["path"].partition("/")[0])


def _copy_suggestions(db, plan, context, taken):
    rows = db.execute(
        """
        SELECT i.path, i.size, h.digest, s.client_id FROM items AS i
        JOIN file_hashes AS h
          ON h.inventory_id = i.run_id AND h.path = i.path AND h.algorithm = 'sha256'
         AND h.fingerprint = i.fingerprint
        LEFT JOIN suggestions AS s
          ON s.classification_id = ? AND s.path = i.path
        WHERE i.run_id = ? AND i.kind = 'arquivo' AND i.fingerprint IS NOT NULL
        ORDER BY i.size, h.digest, i.path
        """,
        (plan["classification_id"], plan["inventory_id"]),
    ).fetchall()
    groups = defaultdict(list)
    for row in rows:
        groups[row["size"], row["digest"]].append(row)
    found = []
    for (size, digest), members in groups.items():
        if len(members) < 2 or len({_context_key(row) for row in members}) > 1:
            continue
        # Fica a cópia que o plano organiza; depois a mais rasa.
        members.sort(
            key=lambda row: (
                windows_key(row["path"]) not in context.leaving,
                row["path"].count("/"),
                row["path"],
            )
        )
        kept = members[0]["path"]
        for row in members[1:]:
            key = windows_key(row["path"])
            if key in taken or key in context.leaving or is_protected(row["path"]):
                continue
            taken.add(key)
            found.append(
                {
                    "path": row["path"],
                    "kind": KINDS[0],
                    "reason": "copia_exata",
                    "origin": "sugestao",
                    "kept": kept,
                    "evidence": {"sha256": digest, "bytes": size},
                    "bytes": size,
                }
            )
    return found


def suggest(db, plan_id, *, operator):
    """Acrescenta sugestões de exclusão ao plano. Nenhuma fica aprovada."""
    operator = _operator(operator)
    with transaction(db):
        simulation._revalidate(db, plan_id)
        plan = simulation._plan(db, plan_id)
        if plan["verification"] != "disco":
            raise ValueError(
                "Sugestões de exclusão exigem um plano conferido no disco."
            )
        context = _Context(db, plan)
        taken = {
            windows_key(row["path"])
            for row in db.execute(
                "SELECT path FROM deletions WHERE plan_id = ?", (plan_id,)
            )
        }
        patterns = _residues(db, plan)
        found = []
        for row in db.execute(
            """
            SELECT path, name, size FROM items
            WHERE run_id = ? AND kind = 'arquivo' AND fingerprint IS NOT NULL
            ORDER BY path
            """,
            (plan["inventory_id"],),
        ):
            pattern = _residue(row["name"], patterns)
            key = windows_key(row["path"])
            if (
                pattern is None
                or key in taken
                or key in context.leaving
                or is_protected(row["path"])
            ):
                continue
            taken.add(key)
            found.append(
                {
                    "path": row["path"],
                    "kind": KINDS[0],
                    "reason": "residuo",
                    "origin": "sugestao",
                    "evidence": {"padrao": pattern, "revisao": plan["revision"]},
                    "bytes": row["size"],
                }
            )
        found.extend(_copy_suggestions(db, plan, context, taken))

        # Pastas que esvaziam com as operações e as exclusões acima, das mais
        # fundas para as mais rasas, para que a mãe enxergue as filhas.
        deletions = dict(context.deleted)
        for row in found:
            deletions[windows_key(row["path"])] = row
        folders = db.execute(
            """
            SELECT i.path FROM items AS i
            JOIN scan_listings AS l ON l.run_id = i.run_id AND l.path = i.path
            WHERE i.run_id = ? AND i.kind = 'diretorio'
            ORDER BY i.depth DESC, i.path
            """,
            (plan["inventory_id"],),
        ).fetchall()
        for row in folders:
            path = row["path"]
            key = windows_key(path)
            if (
                key in taken
                or key in context.leaving
                or is_protected(path)
                or context.receives(path)
                or context.inside_moved_folder(path) is not None
                or not context.empties(path, deletions)
            ):
                continue
            taken.add(key)
            suggestion = {
                "path": path,
                "kind": KINDS[1],
                "reason": "pasta_vazia",
                "origin": "sugestao",
            }
            found.append(suggestion)
            deletions[key] = suggestion
        _insert(db, plan_id, found, operator)
        simulation._revalidate(db, plan_id)
    counts = defaultdict(int)
    for row in found:
        counts[row["reason"]] += 1
    return {**deletion_summary(db, plan_id), "sugeridas_agora": dict(counts)}


def _normalized(path):
    value = path.replace("\\", "/").strip("/")
    if not value:
        raise ValueError("Informe o caminho relativo à raiz de origem.")
    return value


def mark(db, plan_id, paths, *, note, operator):
    """Marca arquivos ou pastas para exclusão por decisão do operador."""
    operator = _operator(operator)
    if not note or not note.strip():
        raise ValueError("Informe o motivo da exclusão.")
    if not paths:
        raise ValueError("Informe ao menos um caminho.")
    with transaction(db):
        plan = simulation._plan(db, plan_id)
        rows = []
        for path in dict.fromkeys(_normalized(path) for path in paths):
            item = db.execute(
                "SELECT kind, size FROM items WHERE run_id = ? AND path = ?",
                (plan["inventory_id"], path),
            ).fetchone()
            if item is None:
                raise ValueError(f"O item {path} não está na varredura do plano.")
            if item["kind"] not in ("arquivo", "diretorio"):
                raise ValueError(
                    f"O item {path} não pode ser excluído pelo aplicativo."
                )
            if is_protected(path):
                raise ValueError(f"O item {path} está na política de exclusões.")
            if db.execute(
                "SELECT 1 FROM deletions WHERE plan_id = ? AND path = ?",
                (plan_id, path),
            ).fetchone():
                raise ValueError(f"O item {path} já está entre as exclusões do plano.")
            rows.append(
                {
                    "path": path,
                    "kind": KINDS[0] if item["kind"] == "arquivo" else KINDS[1],
                    "reason": "decisao_operador",
                    "origin": "operador",
                    "note": note.strip(),
                    "bytes": item["size"] if item["kind"] == "arquivo" else None,
                }
            )
        _insert(db, plan_id, rows, operator)
        simulation._revalidate(db, plan_id)
    return deletion_summary(db, plan_id)


def from_transfer_check(db, plan_id, check_id, paths=None, *, operator):
    """Sugere ``origem_ja_transferida`` para os arquivos "presente igual" por
    SHA-256 de uma conferência entre duas pastas. Nenhuma fica aprovada.

    A origem da conferência precisa estar dentro da raiz de origem do plano, e
    cada arquivo, com a mesma impressão digital na varredura do plano.
    """
    operator = _operator(operator)
    with transaction(db):
        simulation._revalidate(db, plan_id)
        plan = simulation._plan(db, plan_id)
        if plan["verification"] != "disco":
            raise ValueError(
                "Sugestões de exclusão exigem um plano conferido no disco."
            )
        check = transfer._check(db, check_id)
        if check["mode"] != "pastas":
            raise ValueError(
                "Use uma conferência entre duas pastas. A conferência de lote "
                "não sustenta exclusão."
            )
        prefix = transfer.relative_to(check["source_root"], plan["source_root"])
        if prefix is None:
            raise ValueError(
                "A origem da conferência fica fora da raiz de origem do plano."
            )
        wanted = (
            None
            if paths is None
            else {windows_key(_normalized(path)): path for path in paths}
        )
        context = _Context(db, plan)
        taken = {
            windows_key(row["path"])
            for row in db.execute(
                "SELECT path FROM deletions WHERE plan_id = ?", (plan_id,)
            )
        }
        found, skipped, matched = [], defaultdict(int), set()
        for row in db.execute(
            """
            SELECT * FROM transfer_check_items
            WHERE check_id = ? AND result = 'presente_igual' AND kind = 'arquivo'
              AND sha256 IS NOT NULL
            ORDER BY position
            """,
            (check_id,),
        ).fetchall():
            path = transfer._join(prefix, row["source"])
            key = windows_key(path)
            if wanted is not None and key not in wanted:
                continue
            matched.add(key)
            item = db.execute(
                "SELECT kind, size, fingerprint FROM items WHERE run_id = ? AND path = ?",
                (plan["inventory_id"], path),
            ).fetchone()
            if item is None or item["kind"] != "arquivo":
                skipped["fora_da_varredura_do_plano"] += 1
            elif item["fingerprint"] != row["source_fingerprint"]:
                skipped["conferencia_desatualizada"] += 1
            elif key in taken:
                skipped["ja_marcado"] += 1
            elif key in context.leaving or context.inside_moved_folder(path):
                skipped["item_com_movimento"] += 1
            elif is_protected(path):
                skipped["politica_de_exclusao"] += 1
            else:
                taken.add(key)
                found.append(
                    {
                        "path": path,
                        "kind": KINDS[0],
                        "reason": "origem_ja_transferida",
                        "origin": "sugestao",
                        "evidence": {
                            "conferencia": check_id,
                            "sha256": row["sha256"],
                            "destino": join(
                                check["destination_root"], row["destination"]
                            ),
                            "destino_relativo": row["destination"],
                            "destino_impressao": row["destination_fingerprint"],
                            "origem_impressao": row["source_fingerprint"],
                        },
                        "bytes": item["size"],
                    }
                )
        if wanted is not None and set(wanted) - matched:
            missing = wanted[min(set(wanted) - matched)]
            raise ValueError(
                f"O item {missing} não está como presente igual na conferência."
            )
        _insert(db, plan_id, found, operator)
        simulation._revalidate(db, plan_id)
    return {
        **deletion_summary(db, plan_id),
        "sugeridas_agora": {"origem_ja_transferida": len(found)} if found else {},
        "ignoradas": dict(skipped),
    }


# Consulta e revisão -------------------------------------------------------------


def _operator(operator):
    if not operator or not operator.strip():
        raise ValueError("Informe o operador.")
    return operator.strip()


def _summary(db, plan_id):
    plan = simulation._plan(db, plan_id)
    totals = db.execute(
        f"""
        SELECT count(*) AS total,
               coalesce(sum(state = 'liberada'), 0) AS liberadas,
               coalesce(sum(state = 'bloqueada'), 0) AS bloqueadas,
               coalesce(sum(kind = 'excluir_arquivo'), 0) AS arquivos,
               coalesce(sum(kind = 'excluir_pasta_vazia'), 0) AS pastas,
               coalesce(sum(bytes), 0) AS bytes,
               coalesce(sum(decision = 'pendente'), 0) AS pendente,
               coalesce(sum(decision = 'aprovada'), 0) AS aprovada,
               coalesce(sum(decision = 'rejeitada'), 0) AS rejeitada,
               coalesce(sum(decision = 'revalidacao_pendente'), 0) AS revalidacao
        FROM ({DECISIONS})
        """,
        (plan_id,),
    ).fetchone()
    reasons = {
        row["reason"]: row["total"]
        for row in db.execute(
            """
            SELECT reason, count(*) AS total FROM deletions WHERE plan_id = ?
            GROUP BY reason ORDER BY reason
            """,
            (plan_id,),
        )
    }
    conflicts = {"bloqueio": {}, "risco": {}}
    for row in db.execute(
        """
        SELECT severity, reason, count(DISTINCT deletion_id) AS total
        FROM deletion_conflicts WHERE plan_id = ?
        GROUP BY severity, reason ORDER BY reason
        """,
        (plan_id,),
    ):
        conflicts[row["severity"]][row["reason"]] = row["total"]
    return {
        "plano_id": plan_id,
        "revisao_exclusoes": plan["deletion_fingerprint"][:TOKEN_LENGTH],
        "exclusoes": {
            "total": totals["total"],
            "liberadas": totals["liberadas"],
            "bloqueadas": totals["bloqueadas"],
            "arquivos": totals["arquivos"],
            "pastas": totals["pastas"],
            "bytes": totals["bytes"],
        },
        "decisoes": {
            "pendente": totals["pendente"],
            "aprovada": totals["aprovada"],
            "rejeitada": totals["rejeitada"],
            "revalidacao_pendente": totals["revalidacao"],
        },
        "por_motivo": reasons,
        "bloqueios": conflicts["bloqueio"],
        "riscos": conflicts["risco"],
        "aviso": NOTICE,
    }


def deletion_summary(db, plan_id):
    with transaction(db, write=False):
        return _summary(db, plan_id)


def _view(row, conflicts):
    return {
        "exclusao": row["id"],
        "caminho": row["path"],
        "tipo": row["kind"],
        "motivo": row["reason"],
        "origem_da_marcacao": row["origin"],
        "nota": row["note"],
        "copia_mantida": row["kept"],
        "evidencias": json.loads(row["evidence"]),
        "bytes": row["bytes"],
        "situacao": row["state"],
        "decisao": row["decision"],
        "bloqueios": conflicts["bloqueio"],
        "riscos": conflicts["risco"],
    }


def deletion_page(db, plan_id, *, after=0, limit=50, situation=None):
    if not 1 <= limit <= 500:
        raise ValueError("Use um limite de 1 a 500 exclusões por página.")
    if situation is not None and situation not in SITUATIONS:
        raise ValueError("Situação de exclusão inválida.")
    column = "state" if situation in ("liberada", "bloqueada") else "decision"
    where = f"AND {column} = ?" if situation else ""
    with transaction(db, write=False):
        summary = _summary(db, plan_id)
        rows = db.execute(
            f"SELECT * FROM ({DECISIONS}) WHERE id > ? {where} ORDER BY id LIMIT ?",
            (plan_id, after, *([situation] if situation else []), limit + 1),
        ).fetchall()
        conflicts = defaultdict(lambda: {"bloqueio": [], "risco": []})
        for row in db.execute(
            """
            SELECT deletion_id, reason, severity, related FROM deletion_conflicts
            WHERE plan_id = ? ORDER BY deletion_id, reason
            """,
            (plan_id,),
        ):
            entry = {"motivo": row["reason"]}
            if row["related"] is not None:
                entry["relacionado"] = row["related"]
            conflicts[row["deletion_id"]][row["severity"]].append(entry)
    return {
        **summary,
        "itens": [_view(row, conflicts[row["id"]]) for row in rows[:limit]],
        "proximo_cursor": rows[limit - 1]["id"] if len(rows) > limit else None,
    }


def _selection(db, plan_id, deletion_ids):
    rows = db.execute(DECISIONS + " ORDER BY d.id", (plan_id,)).fetchall()
    if deletion_ids is None:
        return rows
    wanted = set(deletion_ids)
    selected = [row for row in rows if row["id"] in wanted]
    if len(selected) != len(wanted):
        raise ValueError("A seleção contém exclusões que não pertencem ao plano.")
    return selected


def approve(db, plan_id, deletion_ids=None, *, confirm=None, operator):
    """Aprova exclusões liberadas. Sem ``confirm``, mostra a lista e o volume."""
    operator = _operator(operator)
    with transaction(db):
        simulation._revalidate(db, plan_id)
        plan = simulation._plan(db, plan_id)
        token = plan["deletion_fingerprint"][:TOKEN_LENGTH]
        selected = _selection(db, plan_id, deletion_ids)
        eligible = [
            row
            for row in selected
            if row["state"] == "liberada" and row["decision"] != "aprovada"
        ]
        blocked = [row for row in selected if row["state"] == "bloqueada"]
        reasons = defaultdict(int)
        for row in eligible:
            reasons[row["reason"]] += 1
        preview = {
            "plano_id": plan_id,
            "revisao_exclusoes": token,
            "selecionadas": len(selected),
            "elegiveis": len(eligible),
            "arquivos": sum(1 for row in eligible if row["kind"] == KINDS[0]),
            "pastas": sum(1 for row in eligible if row["kind"] == KINDS[1]),
            "bytes_para_a_lixeira": sum(row["bytes"] or 0 for row in eligible),
            "por_motivo": dict(reasons),
            "impedidas": len(blocked),
            "exclusoes_impedidas": [row["id"] for row in blocked[:50]],
            "ja_aprovadas": sum(1 for row in selected if row["decision"] == "aprovada"),
            "itens": [
                {
                    "exclusao": row["id"],
                    "caminho": row["path"],
                    "tipo": row["kind"],
                    "motivo": row["reason"],
                    "bytes": row["bytes"],
                    "copia_mantida": row["kept"],
                    "nota": row["note"],
                }
                for row in eligible[:50]
            ],
            "itens_omitidos": max(0, len(eligible) - 50),
            "aviso": NOTICE,
        }
        if confirm is None:
            return {**preview, "confirmacao_necessaria": True}
        if confirm != token:
            raise ValueError(
                "As exclusões mudaram ou o código de confirmação não confere. "
                "Consulte a nova prévia antes de aprovar."
            )
        if deletion_ids is not None and blocked:
            raise ValueError(
                f"{len(blocked)} exclusão(ões) selecionada(s) bloqueada(s)."
            )
        _record(db, plan, eligible, "aprovar", operator)
    return {**preview, "aprovadas_agora": len(eligible)}


def reject(db, plan_id, deletion_ids=None, *, operator):
    operator = _operator(operator)
    with transaction(db):
        simulation._revalidate(db, plan_id)
        plan = simulation._plan(db, plan_id)
        selected = [
            row
            for row in _selection(db, plan_id, deletion_ids)
            if row["decision"] != "rejeitada"
        ]
        _record(db, plan, selected, "rejeitar", operator)
        # Rejeitar tira o item das exclusões que as outras conferem.
        simulation._revalidate(db, plan_id)
    return {"plano_id": plan_id, "rejeitadas_agora": len(selected), "aviso": NOTICE}


def _record(db, plan, rows, action, operator):
    db.executemany(
        """
        INSERT INTO deletion_reviews (plan_id, deletion_id, action, deletion_fingerprint,
                                      revision, operator)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            (
                plan["id"],
                row["id"],
                action,
                row["fingerprint"],
                plan["deletion_fingerprint"],
                operator,
            )
            for row in rows
        ),
    )
