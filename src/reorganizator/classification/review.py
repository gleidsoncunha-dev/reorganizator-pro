"""Revisão de propostas: aceitar, rejeitar, corrigir e propor revisão de regra.

As propostas geradas pelas regras não mudam. Cada decisão do analista é
registrada por acréscimo em ``suggestion_reviews``, com operador e horário. A
proposta efetiva usa a última correção. O estado da revisão é a última decisão
entre aceitar, rejeitar e corrigir. Uma proposta de revisão de regra é uma
anotação para o administrador e não altera a proposta.
"""

from ..catalog import transaction
from ..planning.paths import is_protected, target_problems
from .service import classification_run

ACTIONS = ("aceitar", "rejeitar", "corrigir", "propor_regra")
REVIEW_STATES = ("pendente", "aceita", "rejeitada", "corrigida")
MAX_BATCH = 1000
MAX_NOTE = 500
KEEP = object()

# Junções sobre ``suggestions AS s``. As subconsultas usam o índice por item.
EFFECTIVE_JOINS = """
    LEFT JOIN suggestion_reviews AS fix ON fix.id = (
        SELECT max(id) FROM suggestion_reviews
        WHERE classification_id = s.classification_id AND path = s.path
          AND action = 'corrigir'
    )
    LEFT JOIN suggestion_reviews AS dec ON dec.id = (
        SELECT max(id) FROM suggestion_reviews
        WHERE classification_id = s.classification_id AND path = s.path
          AND action IN ('aceitar', 'rejeitar', 'corrigir')
    )
"""
EFFECTIVE_COLUMNS = """
    CASE WHEN fix.id IS NULL THEN s.category ELSE fix.category END AS eff_category,
    CASE WHEN fix.id IS NULL THEN s.department ELSE fix.department END AS eff_department,
    CASE WHEN fix.id IS NULL THEN s.target ELSE fix.target END AS eff_target,
    CASE dec.action
        WHEN 'aceitar' THEN 'aceita'
        WHEN 'rejeitar' THEN 'rejeitada'
        WHEN 'corrigir' THEN 'corrigida'
        ELSE 'pendente'
    END AS review_state
"""
REVIEW_FILTERS = {
    "pendente": "dec.id IS NULL",
    "aceita": "dec.action = 'aceitar'",
    "rejeitada": "dec.action = 'rejeitar'",
    "corrigida": "dec.action = 'corrigir'",
}


def normalize_target(destination):
    """Destino relativo com ``/``, validado pelas mesmas regras da simulação."""
    if destination is None or not destination.strip():
        raise ValueError("Informe o destino relativo à raiz de destino.")
    target = destination.strip()
    if target[:1] not in "\\/":
        target = target.replace("\\", "/")
    problems = target_problems(target)
    if problems:
        raise ValueError("Destino inválido: " + ", ".join(problems) + ".")
    if is_protected(target):
        raise ValueError("O destino informado está na política de exclusões.")
    return target


def _current(db, classification_id, paths):
    marks = ", ".join("?" for _ in paths)
    rows = db.execute(
        f"""
        SELECT s.path, s.revision, {EFFECTIVE_COLUMNS}
        FROM suggestions AS s {EFFECTIVE_JOINS}
        WHERE s.classification_id = ? AND s.path IN ({marks})
        """,
        (classification_id, *paths),
    ).fetchall()
    if len(rows) != len(paths):
        raise ValueError("A seleção contém itens que não pertencem à classificação.")
    return {row["path"]: row for row in rows}


def review(
    db,
    classification_id,
    paths,
    action,
    *,
    operator,
    category=KEEP,
    target=KEEP,
    note=None,
):
    """Registra uma decisão sobre propostas. Não altera arquivos nem regras."""
    if action not in ACTIONS:
        raise ValueError("Ação de revisão inválida.")
    paths = list(dict.fromkeys(paths or ()))
    if not paths:
        raise ValueError("Selecione ao menos uma proposta.")
    if len(paths) > MAX_BATCH:
        raise ValueError(f"Revise até {MAX_BATCH} propostas por vez.")
    if action in ("corrigir", "propor_regra") and len(paths) != 1:
        raise ValueError(
            "Correções e propostas de regra valem para uma proposta por vez."
        )
    if action == "propor_regra":
        note = (note or "").strip()
        if not note or len(note) > MAX_NOTE:
            raise ValueError(
                f"Descreva a revisão de regra em até {MAX_NOTE} caracteres."
            )
    elif note is not None:
        raise ValueError("A observação vale somente para propostas de regra.")
    if action != "corrigir" and (category is not KEEP or target is not KEEP):
        raise ValueError("Categoria e destino só mudam em uma correção.")

    with transaction(db):
        classification_run(db, classification_id)
        current = _current(db, classification_id, paths)
        rows = []
        if action == "corrigir":
            row = current[paths[0]]
            new_category = row["eff_category"] if category is KEEP else category
            new_target = (
                row["eff_target"] if target is KEEP else normalize_target(target)
            )
            department = row["eff_department"]
            if category is not KEEP:
                found = db.execute(
                    "SELECT department FROM categories WHERE revision = ? AND id = ?",
                    (row["revision"], category),
                ).fetchone()
                if found is None:
                    raise ValueError("Categoria inexistente na revisão de regras.")
                department = found["department"]
            if (new_category, new_target) == (row["eff_category"], row["eff_target"]):
                raise ValueError("A correção não altera a categoria nem o destino.")
            rows.append((paths[0], new_category, department, new_target, None))
        elif action == "propor_regra":
            rows.append((paths[0], None, None, None, note))
        else:
            wanted = "aceita" if action == "aceitar" else "rejeitada"
            rows.extend(
                (path, None, None, None, None)
                for path in paths
                if current[path]["review_state"] != wanted
            )
        db.executemany(
            """
            INSERT INTO suggestion_reviews (classification_id, path, action, category,
                                            department, target, note, operator)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                (classification_id, path, action, cat, dep, tgt, txt, operator)
                for path, cat, dep, tgt, txt in rows
            ),
        )
    return {
        "classificacao_id": classification_id,
        "acao": action,
        "selecionadas": len(paths),
        "registradas": len(rows),
        "aviso": "Revisão registrada no catálogo. Nenhum arquivo foi alterado. "
        "Simule novamente para levar as decisões ao plano.",
    }


def history(db, classification_id, path):
    """Revisões da proposta, da mais recente à mais antiga."""
    with transaction(db, write=False):
        rows = db.execute(
            """
            SELECT action, category, target, note, operator, created_at
            FROM suggestion_reviews
            WHERE classification_id = ? AND path = ? ORDER BY id DESC
            """,
            (classification_id, path),
        ).fetchall()
    return [
        {
            "acao": row["action"],
            "categoria": row["category"],
            "destino": row["target"],
            "observacao": row["note"],
            "operador": row["operator"],
            "registrado_utc": row["created_at"],
        }
        for row in rows
    ]


def review_totals(db, classification_id):
    """Propostas por estado de revisão e propostas de regra registradas."""
    totals = dict.fromkeys(REVIEW_STATES[1:], 0)
    for action, total in db.execute(
        """
        SELECT r.action, count(*) FROM suggestion_reviews AS r
        WHERE r.id IN (
            SELECT max(id) FROM suggestion_reviews
            WHERE classification_id = ? AND action IN ('aceitar', 'rejeitar', 'corrigir')
            GROUP BY path
        )
        GROUP BY r.action
        """,
        (classification_id,),
    ):
        totals[
            {"aceitar": "aceita", "rejeitar": "rejeitada", "corrigir": "corrigida"}[
                action
            ]
        ] = total
    totals["propostas_de_regra"] = db.execute(
        """
        SELECT count(*) FROM suggestion_reviews
        WHERE classification_id = ? AND action = 'propor_regra'
        """,
        (classification_id,),
    ).fetchone()[0]
    return totals


def review_mark(db, classification_id):
    """Última revisão que altera propostas, usada para marcar o plano."""
    return db.execute(
        """
        SELECT coalesce(max(id), 0) FROM suggestion_reviews
        WHERE classification_id = ? AND action <> 'propor_regra'
        """,
        (classification_id,),
    ).fetchone()[0]
