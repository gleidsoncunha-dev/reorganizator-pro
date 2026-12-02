CREATE TABLE migration_lab (
    id TEXT PRIMARY KEY,
    directory_identity TEXT NOT NULL,
    source_identity TEXT NOT NULL,
    destination_identity TEXT NOT NULL,
    lock_identity TEXT NOT NULL,
    plan_id INTEGER NOT NULL REFERENCES plans(id)
);

CREATE TABLE migration_fixture_files (
    operation_id INTEGER PRIMARY KEY REFERENCES operations(id),
    digest TEXT NOT NULL
);

CREATE TABLE migration_journal (
    seq INTEGER PRIMARY KEY,
    id TEXT NOT NULL UNIQUE,
    plan_id INTEGER NOT NULL,
    operation_id INTEGER NOT NULL,
    approval_id INTEGER NOT NULL REFERENCES reviews(id),
    action TEXT NOT NULL CHECK (action IN ('executar', 'reverter')),
    reverses TEXT REFERENCES migration_journal(id),
    source TEXT NOT NULL,
    destination TEXT NOT NULL,
    source_parent_identity TEXT NOT NULL,
    destination_parent_identity TEXT NOT NULL,
    source_fingerprint TEXT NOT NULL,
    digest TEXT NOT NULL,
    operator TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'pendente'
        CHECK (state IN ('pendente', 'confirmada', 'recuperada', 'nao_executada', 'intervencao')),
    destination_fingerprint TEXT,
    error_code TEXT,
    started_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    checked_at TEXT,
    FOREIGN KEY (operation_id, plan_id) REFERENCES operations(id, plan_id),
    CHECK ((action = 'reverter') = (reverses IS NOT NULL))
);

CREATE INDEX migration_by_operation ON migration_journal (operation_id, action, seq);
CREATE INDEX migration_by_reversal ON migration_journal (reverses, seq);
CREATE INDEX migration_by_state ON migration_journal (state, seq);
