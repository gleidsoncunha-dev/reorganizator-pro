CREATE TABLE scan_runs (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('mapa_txt', 'varredura')),
    status TEXT NOT NULL CHECK (status IN ('em_andamento', 'completo', 'parcial')),
    root_identity TEXT,
    policy_version INTEGER NOT NULL,
    started_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    finished_at TEXT
);

CREATE UNIQUE INDEX one_pending_scan ON scan_runs (kind) WHERE status = 'em_andamento';

CREATE TABLE scan_queue (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES scan_runs(id),
    path TEXT NOT NULL,
    identity TEXT NOT NULL,
    UNIQUE (run_id, path)
);

CREATE TABLE items (
    run_id INTEGER NOT NULL REFERENCES scan_runs(id),
    path TEXT NOT NULL,
    parent TEXT NOT NULL,
    name TEXT NOT NULL,
    depth INTEGER NOT NULL,
    kind TEXT NOT NULL,
    size INTEGER,
    created_at TEXT,
    modified_at TEXT,
    attributes INTEGER,
    availability TEXT NOT NULL,
    empty INTEGER CHECK (empty IN (0, 1)),
    PRIMARY KEY (run_id, path)
);

CREATE TABLE scan_counts (
    run_id INTEGER NOT NULL REFERENCES scan_runs(id),
    category TEXT NOT NULL CHECK (category IN ('exclusoes', 'erros')),
    reason TEXT NOT NULL,
    total INTEGER NOT NULL,
    PRIMARY KEY (run_id, category, reason)
);
