CREATE TABLE plans (
    id INTEGER PRIMARY KEY,
    classification_id INTEGER NOT NULL REFERENCES classification_runs(id),
    inventory_id INTEGER NOT NULL REFERENCES scan_runs(id),
    revision TEXT NOT NULL REFERENCES rule_revisions(checksum),
    source_root TEXT NOT NULL,
    destination_root TEXT NOT NULL,
    scope TEXT NOT NULL,
    verification TEXT NOT NULL CHECK (verification IN ('disco', 'somente_catalogo')),
    fingerprint TEXT NOT NULL,
    plan_revision INTEGER NOT NULL DEFAULT 1,
    unchanged INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    verified_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    FOREIGN KEY (classification_id, inventory_id, revision)
        REFERENCES classification_runs(id, inventory_id, revision)
);

CREATE TABLE operations (
    id INTEGER PRIMARY KEY,
    plan_id INTEGER NOT NULL REFERENCES plans(id),
    classification_id INTEGER NOT NULL,
    source TEXT NOT NULL,
    kind TEXT NOT NULL,
    proposed_target TEXT NOT NULL,
    target TEXT NOT NULL,
    bytes INTEGER,
    source_token TEXT,
    dependencies TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('liberada', 'bloqueada')),
    fingerprint TEXT NOT NULL,
    UNIQUE (plan_id, source),
    UNIQUE (id, plan_id),
    FOREIGN KEY (classification_id, source) REFERENCES suggestions(classification_id, path)
);

CREATE INDEX operations_by_state ON operations (plan_id, state, id);

CREATE TABLE conflicts (
    plan_id INTEGER NOT NULL,
    operation_id INTEGER NOT NULL,
    reason TEXT NOT NULL,
    severity TEXT NOT NULL CHECK (severity IN ('bloqueio', 'risco')),
    related_operation_id INTEGER,
    FOREIGN KEY (operation_id, plan_id) REFERENCES operations(id, plan_id)
);

CREATE INDEX conflicts_by_operation ON conflicts (operation_id, severity, reason);
CREATE INDEX conflicts_by_plan ON conflicts (plan_id, severity, reason);

CREATE TABLE reviews (
    id INTEGER PRIMARY KEY,
    plan_id INTEGER NOT NULL,
    operation_id INTEGER NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('aprovar', 'rejeitar', 'ajustar')),
    operation_fingerprint TEXT NOT NULL,
    plan_fingerprint TEXT NOT NULL,
    target TEXT,
    operator TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    FOREIGN KEY (operation_id, plan_id) REFERENCES operations(id, plan_id)
);

CREATE INDEX reviews_by_operation ON reviews (operation_id, id);
