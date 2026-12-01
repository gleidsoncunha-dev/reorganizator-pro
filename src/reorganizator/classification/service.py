import json

from ..catalog import transaction
from .engine import Classifier

_INSERT_SUGGESTION = """
    INSERT INTO suggestions (
      classification_id, inventory_id, revision, path, category, client_id, employee_id,
      department, year, competence, document_date, installment, markers, evidence,
      score, state, target
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""


def _store_revision(db, revision, checksum, snapshot):
    new = db.execute(
        "INSERT OR IGNORE INTO rule_revisions (checksum, snapshot) VALUES (?, ?)",
        (checksum, snapshot),
    ).rowcount
    if not new:
        return
    db.executemany(
        "INSERT INTO categories (revision, id, department) VALUES (?, ?, ?)",
        (
            (checksum, item.id, item.departamento)
            for item in revision.taxonomia.categorias
        ),
    )
    db.executemany(
        "INSERT INTO clients (revision, id, code, profile, name, status) VALUES (?, ?, ?, ?, ?, ?)",
        (
            (checksum, item.id, item.codigo, item.tipo, item.nome, item.status)
            for item in revision.cadastro.clientes
        ),
    )
    db.executemany(
        "INSERT INTO employees (revision, id, client_id, registration, name) VALUES (?, ?, ?, ?, ?)",
        (
            (checksum, item.id, item.cliente, item.matricula, item.nome)
            for item in revision.cadastro.funcionarios
        ),
    )
    db.executemany(
        """
        INSERT INTO client_bindings (revision, inventory_id, prefix, client_id, employee_id, evidence)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            (
                checksum,
                item.inventario,
                item.prefixo,
                item.cliente,
                item.funcionario,
                item.evidencia,
            )
            for item in revision.cadastro.vinculos
        ),
    )


def _suggestions(db, classification_id, inventory_id, checksum, classifier):
    for item in db.execute(
        "SELECT * FROM items WHERE run_id = ? ORDER BY path", (inventory_id,)
    ):
        (
            category,
            client,
            employee,
            department,
            period,
            markers,
            evidence,
            score,
            state,
            target,
        ) = classifier.classify(item)
        yield (
            classification_id,
            inventory_id,
            checksum,
            item["path"],
            category,
            client,
            employee,
            department,
            period.year,
            period.competence,
            period.document_date,
            period.installment,
            json.dumps(markers, ensure_ascii=False),
            json.dumps(evidence, ensure_ascii=False),
            score,
            state,
            target,
        )


def classify_inventory(db, inventory_id, revision):
    checksum, snapshot = revision.snapshot()
    with transaction(db):
        inventory = db.execute(
            "SELECT status FROM scan_runs WHERE id = ?",
            (inventory_id,),
        ).fetchone()
        if inventory is None or inventory["status"] == "em_andamento":
            raise ValueError(
                "Escolha um inventário existente cuja leitura já terminou."
            )
        ids = {binding.inventario for binding in revision.cadastro.vinculos}
        if ids - {row[0] for row in db.execute("SELECT id FROM scan_runs")}:
            raise ValueError("O cadastro contém vínculo com um inventário inexistente.")
        _store_revision(db, revision, checksum, snapshot)
        created = db.execute(
            "INSERT OR IGNORE INTO classification_runs (inventory_id, revision) VALUES (?, ?)",
            (inventory_id, checksum),
        ).rowcount
        classification_id = db.execute(
            "SELECT id FROM classification_runs WHERE inventory_id = ? AND revision = ?",
            (inventory_id, checksum),
        ).fetchone()[0]
        if created:
            classifier = Classifier(revision, inventory_id)
            db.executemany(
                _INSERT_SUGGESTION,
                _suggestions(db, classification_id, inventory_id, checksum, classifier),
            )
        totals = {"alta": 0, "conferencia": 0, "manual": 0}
        totals.update(
            db.execute(
                "SELECT state, count(*) FROM suggestions WHERE classification_id = ? GROUP BY state",
                (classification_id,),
            ).fetchall()
        )
    return {
        "classificacao_id": classification_id,
        "inventario_id": inventory_id,
        "estado_inventario": inventory["status"],
        "revisao": checksum,
        "sugestoes": totals,
    }


def classification_run(db, classification_id):
    row = db.execute(
        """
        SELECT cr.id, cr.inventory_id, cr.revision, rules.snapshot, inv.source, inv.kind,
               inv.root_identity, inv.policy_version, inv.status
        FROM classification_runs AS cr
        JOIN scan_runs AS inv ON inv.id = cr.inventory_id
        JOIN rule_revisions AS rules ON rules.checksum = cr.revision
        WHERE cr.id = ?
        """,
        (classification_id,),
    ).fetchone()
    if row is None:
        raise ValueError("ID de classificação inexistente.")
    return row


def suggestions_page(db, classification_id, *, after="", limit=50, state=None):
    if not 1 <= limit <= 500:
        raise ValueError("Use um limite de 1 a 500 sugestões por página.")
    run = classification_run(db, classification_id)
    state_filter = "AND s.state = ?" if state else ""
    values = [classification_id, after, *([state] if state else []), limit + 1]
    rows = db.execute(
        f"""
        SELECT s.path AS origem, i.kind AS tipo, i.availability AS disponibilidade,
               s.category AS categoria, s.client_id AS cliente, c.code AS codigo_cliente,
               s.employee_id AS funcionario, s.department AS departamento, s.year AS exercicio,
               s.competence AS competencia, s.document_date AS data_documento, s.installment AS parcela,
               s.markers AS marcadores, s.evidence AS evidencias, s.score AS confianca,
               s.state AS estado, s.target AS destino
        FROM suggestions AS s
        JOIN items AS i ON i.run_id = s.inventory_id AND i.path = s.path
        LEFT JOIN clients AS c ON c.revision = s.revision AND c.id = s.client_id
        WHERE s.classification_id = ? AND s.path > ? {state_filter} ORDER BY s.path LIMIT ?
        """,
        values,
    ).fetchall()
    items = []
    for row in rows[:limit]:
        item = dict(row)
        for column in ("marcadores", "evidencias"):
            item[column] = json.loads(item[column])
        items.append(item)
    return {
        "classificacao_id": classification_id,
        "revisao": run["revision"],
        "itens": items,
        "proximo_cursor": items[-1]["origem"] if len(rows) > limit else None,
    }
