"""Plano de reorganização simulado, revisão e invalidação de aprovações.

Nenhuma função deste módulo cria, move, renomeia ou altera itens na origem ou
no destino. O disco é consultado apenas por metadados, sem hidratar arquivos.
"""

import json
from collections import defaultdict
from datetime import UTC
from hashlib import sha256
from pathlib import Path

from ..catalog import transaction
from ..classification.review import EFFECTIVE_COLUMNS, EFFECTIVE_JOINS, review_mark
from ..classification.service import classification_run
from ..inventory import POLICY_VERSION
from ..windows import (
    DIRECTORY,
    UnsafePathError,
    directory_handle,
    local_path,
    path_handle,
    verified_file,
    windows_key,
)
from .paths import (
    MAX_PATH_UNITS,
    ancestors,
    is_protected,
    join,
    loose_key,
    target_problems,
    utf16_units,
)

STATES = ("alta", "conferencia", "manual")
KINDS = ("arquivo", "diretorio")
SITUATIONS = (
    "liberada",
    "bloqueada",
    "pendente",
    "aprovada",
    "rejeitada",
    "revalidacao_pendente",
)
TOKEN_LENGTH = 16
NOTICE = "Simulação: nenhum arquivo ou diretório foi criado, movido ou alterado."

# Decisão efetiva: a última aprovação ou rejeição vale apenas para a impressão
# digital atual da operação. Qualquer mudança exige nova revisão.
DECISIONS = """
    SELECT o.*, CASE
        WHEN r.id IS NULL THEN 'pendente'
        WHEN r.operation_fingerprint <> o.fingerprint THEN 'revalidacao_pendente'
        WHEN r.action = 'aprovar' THEN 'aprovada'
        ELSE 'rejeitada'
    END AS decision
    FROM operations AS o
    LEFT JOIN reviews AS r ON r.id = (
        SELECT max(id) FROM reviews
        WHERE operation_id = o.id AND action IN ('aprovar', 'rejeitar')
    )
    WHERE o.plan_id = ?
"""


def _source_root(run):
    root = run["source"]
    # O TREE declara a raiz da unidade como "X:." e as demais como "X:\pasta".
    if run["kind"] == "mapa_txt" and root.endswith("."):
        return root[:2] + "\\" if len(root) == 3 else root[:-1]
    return root


def _plan(db, plan_id):
    plan = db.execute(
        """
        SELECT p.*, inv.kind AS source_kind, inv.root_identity, inv.policy_version
        FROM plans AS p JOIN scan_runs AS inv ON inv.id = p.inventory_id
        WHERE p.id = ?
        """,
        (plan_id,),
    ).fetchone()
    if plan is None:
        raise ValueError("ID de plano inexistente.")
    return plan


def create_plan(db, classification_id, *, states=None, kinds=None, destination=None):
    states = tuple(dict.fromkeys(states or ("alta", "conferencia")))
    kinds = tuple(dict.fromkeys(kinds or ("arquivo",)))
    if set(states) - set(STATES) or set(kinds) - set(KINDS):
        raise ValueError("Estados ou tipos de item inválidos para a simulação.")
    run = classification_run(db, classification_id)
    if run["kind"] == "varredura" and run["policy_version"] != POLICY_VERSION:
        raise ValueError("A simulação exige uma varredura com a política atual.")
    source_root = _source_root(run)
    destination_root = source_root
    if destination is not None:
        path = local_path(destination)
        if any(is_protected(part) for part in path.parts[1:]):
            raise ValueError("A raiz de destino está em um caminho protegido.")
        destination_root = str(path)
    verification = "disco" if run["kind"] == "varredura" else "somente_catalogo"
    same_root = windows_key(destination_root.rstrip("\\")) == windows_key(
        source_root.rstrip("\\")
    )
    marks = ", ".join("?" for _ in states)
    kind_marks = ", ".join("?" for _ in kinds)
    with transaction(db):
        # Proposta efetiva: a última correção do analista prevalece. Rejeitadas ficam
        # fora; aceitas e corrigidas entram mesmo fora dos estados escolhidos.
        rows = db.execute(
            f"""
            SELECT path, kind, eff_target AS target, size FROM (
                SELECT s.path, s.state, i.kind, i.size, {EFFECTIVE_COLUMNS}
                FROM suggestions AS s
                JOIN items AS i ON i.run_id = s.inventory_id AND i.path = s.path
                {EFFECTIVE_JOINS}
                WHERE s.classification_id = ? AND i.kind IN ({kind_marks})
            )
            WHERE eff_target IS NOT NULL AND review_state <> 'rejeitada'
              AND (state IN ({marks}) OR review_state IN ('aceita', 'corrigida'))
            ORDER BY path
            """,
            (classification_id, *kinds, *states),
        ).fetchall()
        unchanged = sum(1 for row in rows if same_root and row["target"] == row["path"])
        plan_id = db.execute(
            """
            INSERT INTO plans (classification_id, inventory_id, revision, source_root,
                               destination_root, scope, verification, fingerprint,
                               plan_revision, unchanged, review_mark)
            VALUES (?, ?, ?, ?, ?, ?, ?, '', 0, ?, ?)
            """,
            (
                classification_id,
                run["inventory_id"],
                run["revision"],
                source_root,
                destination_root,
                json.dumps({"estados": states, "tipos": kinds}),
                verification,
                unchanged,
                review_mark(db, classification_id),
            ),
        ).lastrowid
        db.executemany(
            """
            INSERT INTO operations (plan_id, classification_id, source, kind, proposed_target,
                                    target, bytes, dependencies, state, fingerprint)
            VALUES (?, ?, ?, ?, ?, ?, ?, '[]', 'bloqueada', '')
            """,
            (
                (
                    plan_id,
                    classification_id,
                    row["path"],
                    row["kind"],
                    row["target"],
                    row["target"],
                    row["size"] if row["kind"] == "arquivo" else None,
                )
                for row in rows
                if not (same_root and row["target"] == row["path"])
            ),
        )
        _revalidate(db, plan_id)
    return plan_summary(db, plan_id)


def _probe(path):
    try:
        with path_handle(path, no_recall=True) as (_, info):
            return "diretorio" if info[0] & DIRECTORY else "arquivo"
    except UnsafePathError:
        return "reanalise"
    except FileNotFoundError:
        return "ausente"
    except OSError:
        return "incerto"


def _source_check(plan, row, cache):
    """Revalida a origem só por metadados. Retorna (token, motivos)."""
    known = f"{row['size']}:{row['modified_at']}:{row['attributes']}"
    if plan["verification"] != "disco":
        return known, [("origem_nao_verificavel", "bloqueio")]
    root = cache.get("source_root")
    if root is None:
        root = cache["source_root"] = local_path(plan["source_root"])
    path = root.joinpath(*row["source"].split("/"))
    try:
        if row["fingerprint"]:
            with verified_file(path, root, plan["root_identity"], row["fingerprint"]):
                return row["fingerprint"], []
        with (
            directory_handle(path.parent, expected_root=(root, plan["root_identity"])),
            path_handle(path, no_recall=True) as (_, info),
        ):
            attributes, _, _, modified = info[:4]
            is_directory = bool(attributes & DIRECTORY)
            size = None if is_directory else (info[5] << 32) + info[6]
            observed = (
                is_directory,
                None if is_directory else size,
                modified.astimezone(UTC).isoformat(),
                attributes,
            )
            stored = (
                row["kind"] == "diretorio",
                row["size"] if row["kind"] == "arquivo" else None,
                row["modified_at"],
                row["attributes"],
            )
            if observed != stored:
                return known, [("origem_alterada", "bloqueio")]
            if row["kind"] == "arquivo":
                return known, [("identidade_nao_confirmada", "risco")]
            return known, []
    except UnsafePathError:
        return known, [("origem_alterada", "bloqueio")]
    except FileNotFoundError, NotADirectoryError:
        return known, [("origem_ausente", "bloqueio")]
    except OSError:
        return known, [("acesso_desconhecido", "bloqueio")]


def _destination_root_problem(plan):
    if plan["verification"] != "disco":
        return None
    try:
        with directory_handle(local_path(plan["destination_root"])):
            return None
    except UnsafePathError:
        # Ponto de nova análise ou alias, como unidade SUBST ou nome curto.
        return "raiz_de_destino_insegura"
    except FileNotFoundError, NotADirectoryError:
        return "raiz_de_destino_indisponivel"
    except OSError:
        return "acesso_desconhecido"


def _evaluate(db, plan, operations):
    disk = plan["verification"] == "disco"
    source_root = plan["source_root"]
    destination_root = plan["destination_root"]
    existing = {}
    loose = {}
    for path, kind in db.execute(
        "SELECT path, kind FROM items WHERE run_id = ?", (plan["inventory_id"],)
    ):
        absolute = join(source_root, path)
        key = windows_key(absolute)
        existing[key] = kind
        loose.setdefault(loose_key(absolute), key)

    sources = {}
    directory_sources = {}
    targets = defaultdict(list)
    loose_targets = defaultdict(set)
    prepared = {}
    for row in operations:
        source_key = windows_key(join(source_root, row["source"]))
        sources[source_key] = row["id"]
        if row["kind"] == "diretorio":
            directory_sources[source_key] = row["id"]
        problems = target_problems(row["target"])
        target_absolute = None if problems else join(destination_root, row["target"])
        prepared[row["id"]] = (source_key, problems, target_absolute)
        if target_absolute:
            targets[windows_key(target_absolute)].append(row["id"])
            loose_targets[loose_key(target_absolute)].add(windows_key(target_absolute))

    reasons = defaultdict(dict)

    def flag(operation_id, reason, severity="bloqueio", related=None):
        reasons[operation_id].setdefault((reason, severity), related)

    root_problem = _destination_root_problem(plan)
    probes = {}

    def probe(path):
        if path not in probes:
            probes[path] = _probe(path)
        return probes[path]

    cache = {}
    results = {}
    for row in operations:
        operation_id = row["id"]
        source_key, problems, target_absolute = prepared[operation_id]
        token, source_reasons = _source_check(plan, row, cache)
        for reason, severity in source_reasons:
            flag(operation_id, reason, severity)
        if is_protected(row["source"]):
            flag(operation_id, "politica_de_exclusao")
        for ancestor in ancestors(row["source"]):
            owner = directory_sources.get(windows_key(join(source_root, ancestor)))
            if owner is not None and owner != operation_id:
                flag(operation_id, "movimento_encadeado", related=owner)
                flag(owner, "movimento_encadeado", related=operation_id)
        for problem in problems:
            flag(operation_id, problem)
        dependencies = []
        if target_absolute is None:
            results[operation_id] = (token, dependencies)
            continue
        target_key = windows_key(target_absolute)
        if root_problem:
            flag(operation_id, root_problem)
        if utf16_units(target_absolute) > MAX_PATH_UNITS:
            flag(operation_id, "caminho_longo")
        if target_key == source_key:
            flag(operation_id, "mudanca_apenas_de_caixa")
        elif target_key.startswith(source_key + "\\"):
            flag(operation_id, "destino_dentro_da_origem")
        others = [other for other in targets[target_key] if other != operation_id]
        if others:
            flag(operation_id, "destinos_sobrepostos", related=min(others))
        if len(loose_targets[loose_key(target_absolute)]) > 1:
            flag(operation_id, "colisao_normalizada", "risco")
        loose_existing = loose.get(loose_key(target_absolute))
        if loose_existing not in (None, target_key, source_key):
            flag(operation_id, "colisao_normalizada", "risco")

        stopped = root_problem is not None
        missing = False
        for ancestor in ancestors(row["target"]):
            absolute = join(destination_root, ancestor)
            key = windows_key(absolute)
            owner = directory_sources.get(key)
            if owner is not None and owner != operation_id:
                flag(operation_id, "movimento_encadeado", related=owner)
            planned = [other for other in targets.get(key, ()) if other != operation_id]
            if planned:
                flag(operation_id, "ancestral_e_arquivo", related=min(planned))
            if stopped:
                continue
            if disk:
                state = "ausente" if missing else probe(absolute)
            else:
                kind = existing.get(key)
                state = "ausente" if kind is None else kind
            if state == "diretorio":
                continue
            if state == "ausente":
                missing = True
                dependencies.append(ancestor)
                continue
            # Qualquer outro tipo de item no catálogo também impede criar a pasta.
            flag(
                operation_id,
                {
                    "reanalise": "ponto_reanalise_no_caminho",
                    "incerto": "acesso_desconhecido",
                }.get(state, "ancestral_e_arquivo"),
            )
            stopped = True

        related = sources.get(target_key)
        if related is not None and related != operation_id:
            flag(operation_id, "movimento_encadeado", related=related)
        elif target_key != source_key:
            if disk:
                state = "ausente" if stopped or missing else probe(target_absolute)
            else:
                state = "diretorio" if target_key in existing else "ausente"
            if state in KINDS:
                flag(operation_id, "destino_existente")
            elif state == "reanalise":
                flag(operation_id, "ponto_reanalise_no_caminho")
            elif state == "incerto":
                flag(operation_id, "acesso_desconhecido")
        results[operation_id] = (token, dependencies)

    evaluated = []
    for row in operations:
        operation_id = row["id"]
        token, dependencies = results[operation_id]
        conflicts = sorted(
            (reason, severity, related)
            for (reason, severity), related in reasons[operation_id].items()
        )
        state = (
            "bloqueada"
            if any(severity == "bloqueio" for _, severity, _ in conflicts)
            else "liberada"
        )
        fingerprint = sha256(
            json.dumps(
                [
                    row["source"],
                    row["target"],
                    plan["revision"],
                    destination_root,
                    token,
                    conflicts,
                ],
                ensure_ascii=False,
            ).encode()
        ).hexdigest()
        evaluated.append(
            (operation_id, token, dependencies, state, fingerprint, conflicts)
        )
    return evaluated


def _revalidate(db, plan_id):
    """Recalcula conflitos e impressões digitais dentro da transação atual."""
    plan = _plan(db, plan_id)
    if plan["source_kind"] == "varredura" and plan["policy_version"] != POLICY_VERSION:
        raise ValueError(
            "A política de exclusões deste plano não está mais disponível."
        )
    operations = db.execute(
        """
        SELECT o.id, o.source, o.kind, o.target, i.size, i.modified_at, i.attributes,
               i.fingerprint
        FROM operations AS o
        JOIN plans AS p ON p.id = o.plan_id
        JOIN items AS i ON i.run_id = p.inventory_id AND i.path = o.source
        WHERE o.plan_id = ? ORDER BY o.id
        """,
        (plan_id,),
    ).fetchall()
    evaluated = _evaluate(db, plan, operations)
    db.executemany(
        """
        UPDATE operations SET source_token = ?, dependencies = ?, state = ?, fingerprint = ?
        WHERE id = ?
        """,
        (
            (
                token,
                json.dumps(dependencies, ensure_ascii=False),
                state,
                fingerprint,
                op,
            )
            for op, token, dependencies, state, fingerprint, _ in evaluated
        ),
    )
    db.execute("DELETE FROM conflicts WHERE plan_id = ?", (plan_id,))
    db.executemany(
        """
        INSERT INTO conflicts (plan_id, operation_id, reason, severity, related_operation_id)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            (plan_id, op, reason, severity, related)
            for op, *_, conflicts in evaluated
            for reason, severity, related in conflicts
        ),
    )
    digest = sha256(plan["destination_root"].encode())
    for op, _, _, _, fingerprint, _ in evaluated:
        digest.update(f"{op}:{fingerprint}\n".encode())
    fingerprint = digest.hexdigest()
    db.execute(
        """
        UPDATE plans SET fingerprint = ?,
            plan_revision = plan_revision + (fingerprint <> ?),
            verified_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
        WHERE id = ?
        """,
        (fingerprint, fingerprint, plan_id),
    )
    # As exclusões têm revisão e aprovação próprias e não alteram a impressão
    # digital das movimentações. Import local: deletions depende deste módulo.
    from . import deletions

    deletions.evaluate(db, _plan(db, plan_id))
    return fingerprint


def revalidate(db, plan_id):
    with transaction(db):
        _revalidate(db, plan_id)
    return plan_summary(db, plan_id)


def _summary(db, plan_id):
    plan = _plan(db, plan_id)
    totals = db.execute(
        f"""
        SELECT count(*) AS total,
               coalesce(sum(state = 'liberada'), 0) AS liberadas,
               coalesce(sum(state = 'bloqueada'), 0) AS bloqueadas,
               coalesce(sum(bytes), 0) AS bytes,
               coalesce(sum(kind = 'arquivo' AND bytes IS NULL), 0) AS unknown,
               coalesce(sum(decision = 'pendente'), 0) AS pendente,
               coalesce(sum(decision = 'aprovada'), 0) AS aprovada,
               coalesce(sum(decision = 'rejeitada'), 0) AS rejeitada,
               coalesce(sum(decision = 'revalidacao_pendente'), 0) AS revalidacao
        FROM ({DECISIONS})
        """,
        (plan_id,),
    ).fetchone()
    conflicts = {"bloqueio": {}, "risco": {}}
    for row in db.execute(
        """
        SELECT severity, reason, count(DISTINCT operation_id) AS total FROM conflicts
        WHERE plan_id = ? GROUP BY severity, reason ORDER BY reason
        """,
        (plan_id,),
    ):
        conflicts[row["severity"]][row["reason"]] = row["total"]
    later_reviews = db.execute(
        """
        SELECT count(*) FROM suggestion_reviews
        WHERE classification_id = ? AND id > ? AND action <> 'propor_regra'
        """,
        (plan["classification_id"], plan["review_mark"]),
    ).fetchone()[0]
    directories = db.execute(
        """
        SELECT count(DISTINCT value) FROM operations, json_each(operations.dependencies)
        WHERE plan_id = ?
        """,
        (plan_id,),
    ).fetchone()[0]
    return {
        "plano_id": plan_id,
        "classificacao_id": plan["classification_id"],
        "inventario_id": plan["inventory_id"],
        "fonte": plan["source_kind"],
        "verificacao": plan["verification"],
        "revisao_regras": plan["revision"],
        "revisao_plano": plan["fingerprint"][:TOKEN_LENGTH],
        "numero_revisao": plan["plan_revision"],
        "verificado_em_utc": plan["verified_at"],
        "raiz_origem": plan["source_root"],
        "raiz_destino": plan["destination_root"],
        "escopo": json.loads(plan["scope"]),
        "operacoes": {
            "total": totals["total"],
            "liberadas": totals["liberadas"],
            "bloqueadas": totals["bloqueadas"],
        },
        "decisoes": {
            "pendente": totals["pendente"],
            "aprovada": totals["aprovada"],
            "rejeitada": totals["rejeitada"],
            "revalidacao_pendente": totals["revalidacao"],
        },
        "bytes_conhecidos": totals["bytes"],
        "arquivos_sem_tamanho": totals["unknown"],
        "diretorios_virtuais": directories,
        "sem_alteracao": plan["unchanged"],
        "revisoes_posteriores": later_reviews,
        "bloqueios": conflicts["bloqueio"],
        "riscos": conflicts["risco"],
        "aviso": NOTICE,
    }


def plan_summary(db, plan_id):
    with transaction(db, write=False):
        return _summary(db, plan_id)


def operation_rows(db, plan_id, *, after=0, limit=500, situation=None):
    """Página de operações em ordem de ID, com conflitos e evidências."""
    if situation is not None and situation not in SITUATIONS:
        raise ValueError("Situação de operação inválida.")
    column = "state" if situation in ("liberada", "bloqueada") else "decision"
    where = f"AND d.{column} = ?" if situation else ""
    rows = db.execute(
        f"""
        SELECT d.id, d.source, d.kind, d.target, d.proposed_target, d.bytes, d.state,
               d.decision, d.dependencies, s.client_id, c.code AS client_code,
               s.employee_id, s.year, s.competence, s.score,
               s.state AS suggestion_state, s.evidence, {EFFECTIVE_COLUMNS}
        FROM ({DECISIONS}) AS d
        JOIN suggestions AS s ON s.classification_id = d.classification_id AND s.path = d.source
        {EFFECTIVE_JOINS}
        LEFT JOIN clients AS c ON c.revision = s.revision AND c.id = s.client_id
        WHERE d.id > ? {where}
        ORDER BY d.id LIMIT ?
        """,
        (plan_id, after, *([situation] if situation else []), limit),
    ).fetchall()
    conflicts = defaultdict(lambda: {"bloqueio": [], "risco": []})
    if rows:
        for row in db.execute(
            """
            SELECT operation_id, reason, severity, related_operation_id FROM conflicts
            WHERE plan_id = ? AND operation_id BETWEEN ? AND ?
            ORDER BY operation_id, reason
            """,
            (plan_id, rows[0]["id"], rows[-1]["id"]),
        ):
            entry = {"motivo": row["reason"]}
            if row["related_operation_id"] is not None:
                entry["operacao_relacionada"] = row["related_operation_id"]
            conflicts[row["operation_id"]][row["severity"]].append(entry)
    return [
        {
            "operacao": row["id"],
            "origem": row["source"],
            "destino": row["target"],
            "destino_proposto": row["proposed_target"],
            "ajustado": row["target"] != row["proposed_target"],
            "tipo": row["kind"],
            "bytes": row["bytes"],
            "situacao": row["state"],
            "decisao": row["decision"],
            "bloqueios": conflicts[row["id"]]["bloqueio"],
            "riscos": conflicts[row["id"]]["risco"],
            "dependencias": json.loads(row["dependencies"]),
            "categoria": row["eff_category"],
            "cliente": row["client_id"],
            "codigo_cliente": row["client_code"],
            "funcionario": row["employee_id"],
            "departamento": row["eff_department"],
            "exercicio": row["year"],
            "competencia": row["competence"],
            "confianca": row["score"],
            "estado_sugestao": row["suggestion_state"],
            "revisao_proposta": row["review_state"],
            "evidencias": json.loads(row["evidence"]),
        }
        for row in rows
    ]


def plan_page(db, plan_id, *, after=0, limit=50, situation=None):
    if not 1 <= limit <= 500:
        raise ValueError("Use um limite de 1 a 500 operações por página.")
    with transaction(db, write=False):
        summary = _summary(db, plan_id)
        rows = operation_rows(
            db, plan_id, after=after, limit=limit + 1, situation=situation
        )
    return {
        **summary,
        "itens": rows[:limit],
        "proximo_cursor": rows[limit - 1]["operacao"] if len(rows) > limit else None,
    }


def _selection(db, plan_id, operation_ids):
    rows = db.execute(DECISIONS + " ORDER BY o.id", (plan_id,)).fetchall()
    if operation_ids is None:
        return rows
    wanted = set(operation_ids)
    selected = [row for row in rows if row["id"] in wanted]
    if len(selected) != len(wanted):
        raise ValueError("A seleção contém operações que não pertencem ao plano.")
    return selected


def _preview(plan_id, token, selected, eligible):
    blocked = [row for row in selected if row["state"] == "bloqueada"]
    return {
        "plano_id": plan_id,
        "revisao_plano": token,
        "selecionadas": len(selected),
        "elegiveis": len(eligible),
        "bytes_elegiveis": sum(row["bytes"] or 0 for row in eligible),
        "arquivos_sem_tamanho": sum(
            1 for row in eligible if row["kind"] == "arquivo" and row["bytes"] is None
        ),
        "impedidas": len(blocked),
        "operacoes_impedidas": [row["id"] for row in blocked[:50]],
        "ja_aprovadas": sum(1 for row in selected if row["decision"] == "aprovada"),
        "aviso": NOTICE,
    }


def _record(db, plan_id, rows, action, plan_fingerprint, operator, target=None):
    db.executemany(
        """
        INSERT INTO reviews (plan_id, operation_id, action, operation_fingerprint,
                             plan_fingerprint, target, operator)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            (
                plan_id,
                row["id"],
                action,
                row["fingerprint"],
                plan_fingerprint,
                target,
                operator,
            )
            for row in rows
        ),
    )


def approve(db, plan_id, operation_ids=None, *, confirm=None, operator):
    """Aprova operações liberadas da revisão atual. Sem ``confirm``, só mostra a prévia."""
    with transaction(db):
        fingerprint = _revalidate(db, plan_id)
        token = fingerprint[:TOKEN_LENGTH]
        selected = _selection(db, plan_id, operation_ids)
        eligible = [
            row
            for row in selected
            if row["state"] == "liberada" and row["decision"] != "aprovada"
        ]
        preview = _preview(plan_id, token, selected, eligible)
        if confirm is None:
            return {**preview, "confirmacao_necessaria": True}
        if confirm != token:
            raise ValueError(
                "A revisão do plano mudou ou o código de confirmação não confere. "
                "Consulte a nova prévia antes de aprovar."
            )
        if operation_ids is not None and preview["impedidas"]:
            raise ValueError(
                f"{preview['impedidas']} operação(ões) selecionada(s) estão bloqueadas."
            )
        _record(db, plan_id, eligible, "aprovar", fingerprint, operator)
    return {**preview, "aprovadas_agora": len(eligible)}


def reject(db, plan_id, operation_ids=None, *, operator):
    with transaction(db):
        fingerprint = _plan(db, plan_id)["fingerprint"]
        selected = [
            row
            for row in _selection(db, plan_id, operation_ids)
            if row["decision"] != "rejeitada"
        ]
        _record(db, plan_id, selected, "rejeitar", fingerprint, operator)
    return {"plano_id": plan_id, "rejeitadas_agora": len(selected), "aviso": NOTICE}


def adjust(db, plan_id, operation_id, destination, *, operator):
    if not destination or not destination.strip():
        raise ValueError("Informe o novo destino relativo à raiz de destino.")
    target = destination if destination[:1] in "\\/" else destination.replace("\\", "/")
    if is_protected(target):
        raise ValueError("O destino informado está na política de exclusões.")
    with transaction(db):
        plan = _plan(db, plan_id)
        row = db.execute(
            "SELECT * FROM operations WHERE id = ? AND plan_id = ?",
            (operation_id, plan_id),
        ).fetchone()
        if row is None:
            raise ValueError("A operação não pertence ao plano.")
        db.execute(
            "UPDATE operations SET target = ? WHERE id = ?", (target, operation_id)
        )
        _record(db, plan_id, [row], "ajustar", plan["fingerprint"], operator, target)
        _revalidate(db, plan_id)
    return plan_page(db, plan_id, after=operation_id - 1, limit=1)


def catalog_directory(db):
    return Path(db.execute("PRAGMA database_list").fetchone()[2]).parent
