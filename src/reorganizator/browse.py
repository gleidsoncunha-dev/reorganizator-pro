"""Consultas paginadas somente leitura usadas pela interface.

O módulo não depende de Qt nem acessa a origem: lê apenas o catálogo local.
Cada função abre uma transação de leitura para devolver uma fotografia
consistente, inclusive durante uma varredura em outra conexão.
"""

import json

from .catalog import transaction
from .classification.review import (
    EFFECTIVE_COLUMNS,
    EFFECTIVE_JOINS,
    REVIEW_FILTERS,
    REVIEW_STATES,
    review_totals,
)
from .inventory import POLICY_VERSION
from .planning import simulation
from .reports import _read_report

PAGE_LIMIT = 500
STATES = ("alta", "conferencia", "manual")


def _limit(limit):
    if not 1 <= limit <= PAGE_LIMIT:
        raise ValueError(f"Use um limite de 1 a {PAGE_LIMIT} itens por página.")
    return limit


def _like(text):
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def catalog_overview(db):
    """Inventários, classificações e planos disponíveis, do mais recente ao mais antigo."""
    with transaction(db, write=False):
        inventories = [
            dict(row)
            for row in db.execute(
                """
                SELECT id, source, kind, status, started_at, finished_at,
                       root_identity, root_volume, policy_version,
                       (SELECT count(*) FROM scan_queue WHERE run_id = scan_runs.id)
                           AS pending
                FROM scan_runs ORDER BY id DESC
                """
            )
        ]
        classifications = [
            dict(row)
            for row in db.execute(
                """
                SELECT id, inventory_id, revision, created_at
                FROM classification_runs ORDER BY id DESC
                """
            )
        ]
        plans = [
            dict(row)
            for row in db.execute(
                """
                SELECT id, classification_id, inventory_id, destination_root, verification,
                       plan_revision, created_at, verified_at
                FROM plans ORDER BY id DESC
                """
            )
        ]
    return {
        "inventarios": inventories,
        "classificacoes": classifications,
        "planos": plans,
        "politica_versao": POLICY_VERSION,
    }


def _check_scope(db, inventory_id, classification_id, plan_id):
    if classification_id is not None:
        row = db.execute(
            "SELECT inventory_id FROM classification_runs WHERE id = ?",
            (classification_id,),
        ).fetchone()
        if row is None or row["inventory_id"] != inventory_id:
            raise ValueError("A classificação não pertence ao inventário escolhido.")
    if plan_id is not None:
        row = db.execute(
            "SELECT classification_id FROM plans WHERE id = ?", (plan_id,)
        ).fetchone()
        if row is None or row["classification_id"] != classification_id:
            raise ValueError("O plano não pertence à classificação escolhida.")


def recent_files(db, inventories):
    """Contagens restritas às três origens recentes, na conexão de agregados."""
    with transaction(db, write=False):
        return {
            run_id: db.execute(
                "SELECT count(*) FROM items WHERE run_id = ? AND kind = 'arquivo'",
                (run_id,),
            ).fetchone()[0]
            for run_id in inventories[:3]
        }


def dashboard(db, inventory_id, classification_id=None, plan_id=None):
    """Totais do painel. Campos indisponíveis no modo mapa ficam como ``None``."""
    with transaction(db, write=False):
        _check_scope(db, inventory_id, classification_id, plan_id)
        report = _read_report(db, inventory_id)
        depth = db.execute(
            "SELECT max(depth) FROM items WHERE run_id = ?", (inventory_id,)
        ).fetchone()[0]
        result = {
            "inventario": report,
            "profundidade_maxima": depth or 0,
            "classificacao": None,
            "plano": None,
        }
        if classification_id is not None:
            states = dict.fromkeys(STATES, 0)
            totals = {"total": 0, "categorized": 0, "with_target": 0, "with_client": 0}
            # Uma única leitura do índice da classificação para todos os totais.
            for row in db.execute(
                """
                SELECT state, count(*) AS total, count(category) AS categorized,
                       count(target) AS with_target, count(client_id) AS with_client
                FROM suggestions WHERE classification_id = ? GROUP BY state
                """,
                (classification_id,),
            ):
                states[row["state"]] = row["total"]
                for key in totals:
                    totals[key] += row[key]
            reviews = review_totals(db, classification_id)
            decided = sum(reviews[key] for key in ("aceita", "corrigida", "rejeitada"))
            result["classificacao"] = {
                "classificacao_id": classification_id,
                "estados": states,
                "total": totals["total"],
                "com_categoria": totals["categorized"],
                "com_destino": totals["with_target"],
                "com_cliente": totals["with_client"],
                "pendentes_revisao": states["conferencia"] + states["manual"],
                "sem_decisao": totals["total"] - decided,
                "revisoes": reviews,
            }
        if plan_id is not None:
            result["plano"] = simulation._summary(db, plan_id)
    return result


def tree_children(
    db, inventory_id, parent="", *, classification_id=None, after="", limit=PAGE_LIMIT
):
    """Filhos diretos de uma pasta do inventário, em páginas ordenadas por nome."""
    _limit(limit)
    with transaction(db, write=False):
        rows = db.execute(
            f"""
            SELECT i.path, i.name, i.kind, i.size, i.modified_at, i.availability, i.empty,
                   s.state, s.score, {EFFECTIVE_COLUMNS}
            FROM items AS i
            LEFT JOIN suggestions AS s
              ON s.classification_id = ? AND s.path = i.path
            {EFFECTIVE_JOINS}
            WHERE i.run_id = ? AND i.parent = ? AND i.name > ?
            ORDER BY i.name LIMIT ?
            """,
            (classification_id, inventory_id, parent, after, limit + 1),
        ).fetchall()
    items = [
        {
            "caminho": row["path"],
            "nome": row["name"],
            "tipo": row["kind"],
            "bytes": row["size"],
            "modificado_utc": row["modified_at"],
            "disponibilidade": row["availability"],
            "pasta_vazia": None if row["empty"] is None else bool(row["empty"]),
            "tem_filhos": row["kind"] == "diretorio" and row["empty"] != 1,
            "estado": row["state"],
            "destino": row["eff_target"],
            "categoria": row["eff_category"],
            "confianca": row["score"],
            "revisao": row["review_state"] if row["state"] else None,
        }
        for row in rows[:limit]
    ]
    return {
        "itens": items,
        "proximo_cursor": items[-1]["nome"] if len(rows) > limit else None,
    }


def _decision(db, operation):
    review = db.execute(
        """
        SELECT action, operation_fingerprint FROM reviews
        WHERE operation_id = ? AND action IN ('aprovar', 'rejeitar')
        ORDER BY id DESC LIMIT 1
        """,
        (operation["id"],),
    ).fetchone()
    if review is None:
        return "pendente"
    if review["operation_fingerprint"] != operation["fingerprint"]:
        return "revalidacao_pendente"
    return "aprovada" if review["action"] == "aprovar" else "rejeitada"


def proposed_children(
    db,
    *,
    plan_id=None,
    classification_id=None,
    prefix="",
    after=None,
    limit=PAGE_LIMIT,
):
    """Filhos de uma pasta da árvore proposta, derivada dos destinos.

    Percorre o índice de destinos por saltos: cada filho custa uma busca no
    índice, sem ler todos os descendentes. ``after`` é o cursor devolvido na
    página anterior.
    """
    _limit(limit)
    if (plan_id is None) == (classification_id is None):
        raise ValueError("Informe um plano ou uma classificação.")
    if plan_id is not None:
        table, key, scope = "operations", "plan_id", plan_id
        columns = "id, source, target, state, fingerprint, kind"
    else:
        table, key, scope = "suggestions", "classification_id", classification_id
        columns = "path AS source, target, state, score, category"
    base = prefix + "/" if prefix else ""
    upper = prefix + "0" if prefix else None
    upper_sql = "AND target < ?" if upper is not None else ""
    upper_args = (upper,) if upper is not None else ()
    bound, inclusive = (base, True) if after is None else (after[0], after[1])

    def first(bound, inclusive):
        operator = ">=" if inclusive else ">"
        return db.execute(
            f"""
            SELECT target FROM {table}
            WHERE {key} = ? AND target IS NOT NULL AND target {operator} ? {upper_sql}
            ORDER BY target LIMIT 1
            """,
            (scope, bound, *upper_args),
        ).fetchone()

    entries = []
    with transaction(db, write=False):
        while len(entries) < limit:
            row = first(bound, inclusive)
            if row is None:
                bound = None
                break
            target = row["target"]
            rest = target[len(base) :]
            if "/" in rest:
                name = rest[: rest.index("/")]
                entries.append({"nome": name, "caminho": base + name, "pasta": True})
                bound, inclusive = base + name + "0", True
                continue
            bound, inclusive = target, False
            if not rest:
                continue
            leaves = db.execute(
                f"SELECT {columns} FROM {table} WHERE {key} = ? AND target = ? ORDER BY 1",
                (scope, target),
            ).fetchall()
            for leaf in leaves:
                item = {"origem": leaf["source"], "estado": leaf["state"]}
                if plan_id is not None:
                    item.update(
                        operacao=leaf["id"],
                        tipo=leaf["kind"],
                        decisao=_decision(db, leaf),
                    )
                else:
                    item.update(confianca=leaf["score"], categoria=leaf["category"])
                entries.append(
                    {"nome": rest, "caminho": target, "pasta": False, **item}
                )
        more = bound is not None and first(bound, inclusive) is not None
    return {
        "itens": entries,
        "proximo_cursor": [bound, inclusive] if more else None,
    }


def search_items(db, inventory_id, text, *, after="", limit=PAGE_LIMIT):
    """Busca por nome de arquivo ou pasta, sem diferenciar caixa em ASCII."""
    _limit(limit)
    text = (text or "").strip()
    if not text:
        raise ValueError("Informe parte do nome para buscar.")
    with transaction(db, write=False):
        rows = db.execute(
            r"""
            SELECT path, name, kind, size FROM items
            WHERE run_id = ? AND path > ? AND name LIKE ? ESCAPE '\'
            ORDER BY path LIMIT ?
            """,
            (inventory_id, after, _like(text), limit + 1),
        ).fetchall()
    items = [
        {
            "caminho": row["path"],
            "nome": row["name"],
            "tipo": row["kind"],
            "bytes": row["size"],
        }
        for row in rows[:limit]
    ]
    return {
        "itens": items,
        "proximo_cursor": items[-1]["caminho"] if len(rows) > limit else None,
    }


def filter_options(db, classification_id):
    """Valores existentes para os filtros de cliente, departamento e período.

    As propostas de uma classificação não mudam depois de criadas, então a
    interface guarda este resultado por classificação.
    """
    with transaction(db, write=False):
        clients = [
            {"id": row["client_id"], "codigo": row["code"]}
            for row in db.execute(
                """
                SELECT DISTINCT s.client_id, c.code
                FROM suggestions AS s
                JOIN clients AS c ON c.revision = s.revision AND c.id = s.client_id
                WHERE s.classification_id = ? ORDER BY c.code, s.client_id
                """,
                (classification_id,),
            )
        ]

        def distinct(column):
            return [
                row[0]
                for row in db.execute(
                    f"""
                    SELECT DISTINCT {column} FROM suggestions
                    WHERE classification_id = ? AND {column} IS NOT NULL ORDER BY 1
                    """,
                    (classification_id,),
                )
            ]

        return {
            "clientes": clients,
            "departamentos": distinct("department"),
            "exercicios": distinct("year"),
            "competencias": distinct("competence"),
            "categorias": distinct("category"),
        }


def suggestions(
    db,
    classification_id,
    *,
    state=None,
    client=None,
    department=None,
    year=None,
    competence=None,
    category=None,
    text=None,
    review=None,
    after="",
    limit=PAGE_LIMIT,
):
    """Propostas efetivas filtradas, paginadas pelo caminho de origem.

    Os filtros de categoria e departamento usam a proposta das regras, que tem
    índice. A coluna de revisão e os valores efetivos mostram as correções.
    """
    _limit(limit)
    if state is not None and state not in STATES:
        raise ValueError("Estado de proposta inválido.")
    if review is not None and review not in REVIEW_STATES:
        raise ValueError("Estado de revisão inválido.")
    filters = []
    values = [classification_id, after]
    for column, value in (
        ("s.state", state),
        ("s.client_id", client),
        ("s.department", department),
        ("s.year", year),
        ("s.competence", competence),
        ("s.category", category),
    ):
        if value is not None:
            filters.append(f"AND {column} = ?")
            values.append(value)
    if text and text.strip():
        filters.append(r"AND s.path LIKE ? ESCAPE '\'")
        values.append(_like(text.strip()))
    if review is not None:
        filters.append(f"AND {REVIEW_FILTERS[review]}")
    with transaction(db, write=False):
        rows = db.execute(
            f"""
            SELECT s.path, i.kind, i.availability, s.category, s.client_id, c.code,
                   s.employee_id, s.department, s.year, s.competence, s.document_date,
                   s.installment, s.markers, s.evidence, s.score, s.state, s.target,
                   {EFFECTIVE_COLUMNS}
            FROM suggestions AS s
            JOIN items AS i ON i.run_id = s.inventory_id AND i.path = s.path
            {EFFECTIVE_JOINS}
            LEFT JOIN clients AS c ON c.revision = s.revision AND c.id = s.client_id
            WHERE s.classification_id = ? AND s.path > ? {" ".join(filters)}
            ORDER BY s.path LIMIT ?
            """,
            (*values, limit + 1),
        ).fetchall()
    items = [
        {
            "origem": row["path"],
            "tipo": row["kind"],
            "disponibilidade": row["availability"],
            "categoria": row["eff_category"],
            "categoria_regra": row["category"],
            "cliente": row["client_id"],
            "codigo_cliente": row["code"],
            "funcionario": row["employee_id"],
            "departamento": row["eff_department"],
            "exercicio": row["year"],
            "competencia": row["competence"],
            "data_documento": row["document_date"],
            "parcela": row["installment"],
            "marcadores": json.loads(row["markers"]),
            "evidencias": json.loads(row["evidence"]),
            "confianca": row["score"],
            "estado": row["state"],
            "destino": row["eff_target"],
            "destino_regra": row["target"],
            "revisao": row["review_state"],
        }
        for row in rows[:limit]
    ]
    return {
        "itens": items,
        "proximo_cursor": items[-1]["origem"] if len(rows) > limit else None,
    }


def categories(db, classification_id):
    """Categorias da revisão de regras usada pela classificação."""
    with transaction(db, write=False):
        return [
            {"id": row["id"], "departamento": row["department"]}
            for row in db.execute(
                """
                SELECT c.id, c.department FROM categories AS c
                JOIN classification_runs AS cr ON cr.revision = c.revision
                WHERE cr.id = ? ORDER BY c.id
                """,
                (classification_id,),
            )
        ]


def operations(db, plan_id, *, situation=None, after=0, limit=PAGE_LIMIT):
    """Página de operações do plano, sem recalcular o resumo."""
    _limit(limit)
    with transaction(db, write=False):
        simulation._plan(db, plan_id)
        rows = simulation.operation_rows(
            db, plan_id, after=after, limit=limit + 1, situation=situation
        )
    return {
        "itens": rows[:limit],
        "proximo_cursor": rows[limit - 1]["operacao"] if len(rows) > limit else None,
    }


def operation_history(db, plan_id, operation_id):
    """Revisões registradas para a operação, da mais recente à mais antiga."""
    with transaction(db, write=False):
        current = db.execute(
            "SELECT fingerprint FROM operations WHERE id = ? AND plan_id = ?",
            (operation_id, plan_id),
        ).fetchone()
        if current is None:
            raise ValueError("A operação não pertence ao plano.")
        rows = db.execute(
            """
            SELECT action, target, operator, created_at, operation_fingerprint
            FROM reviews WHERE operation_id = ? ORDER BY id DESC
            """,
            (operation_id,),
        ).fetchall()
    return [
        {
            "acao": row["action"],
            "destino": row["target"],
            "operador": row["operator"],
            "registrado_utc": row["created_at"],
            "vale_para_estado_atual": row["operation_fingerprint"]
            == current["fingerprint"],
        }
        for row in rows
    ]


def operation_activity(db, plan_id, operation_id):
    reviews = operation_history(db, plan_id, operation_id)
    migrations = db.execute(
        """
        SELECT action, state, operator, error_code, coalesce(checked_at, started_at) AS time
        FROM migration_journal
        WHERE plan_id = ? AND operation_id = ?
        ORDER BY seq DESC LIMIT 50
        """,
        (plan_id, operation_id),
    )
    return {"revisoes": reviews, "migracao": [dict(row) for row in migrations]}


def describe_revision(revision, baseline=None):
    """Resumo de uma revisão de regras e diferenças em relação à base."""
    checksum, _ = revision.snapshot()
    naming = revision.nomenclatura
    categories = {item.id: item for item in revision.taxonomia.categorias}
    summary = {
        "revisao": checksum,
        "categorias": len(categories),
        "aliases": len(revision.aliases.aliases),
        "clientes": len(revision.cadastro.clientes),
        "funcionarios": len(revision.cadastro.funcionarios),
        "vinculos": len(revision.cadastro.vinculos),
        "limites": {
            "arquivo": naming.arquivo,
            "pasta": naming.pasta,
            "alta": naming.alta,
            "conferencia": naming.conferencia,
        },
        "alteracoes": None,
    }
    if baseline is not None:
        previous = {item.id: item for item in baseline.taxonomia.categorias}
        old_naming = baseline.nomenclatura
        summary["alteracoes"] = {
            "mesma_revisao": baseline.snapshot()[0] == checksum,
            "categorias_incluidas": sorted(set(categories) - set(previous)),
            "categorias_removidas": sorted(set(previous) - set(categories)),
            "categorias_alteradas": sorted(
                key
                for key in set(categories) & set(previous)
                if categories[key] != previous[key]
            ),
            "aliases_alterados": revision.aliases != baseline.aliases,
            "limites_alterados": sorted(
                name
                for name in ("arquivo", "pasta", "alta", "conferencia")
                if getattr(naming, name) != getattr(old_naming, name)
            ),
            "marcadores_ou_residuos_alterados": (
                naming.marcadores != old_naming.marcadores
                or naming.residuos != old_naming.residuos
            ),
        }
    return summary
