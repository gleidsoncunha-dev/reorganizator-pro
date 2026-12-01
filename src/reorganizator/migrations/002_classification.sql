ALTER TABLE items ADD COLUMN fingerprint TEXT;

CREATE INDEX items_by_size ON items (run_id, size, path) WHERE kind = 'arquivo' AND fingerprint IS NOT NULL;

CREATE TABLE rule_revisions (
    checksum TEXT PRIMARY KEY,
    snapshot TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE categories (
    revision TEXT NOT NULL REFERENCES rule_revisions(checksum),
    id TEXT NOT NULL,
    department TEXT NOT NULL,
    PRIMARY KEY (revision, id)
);

CREATE TABLE clients (
    revision TEXT NOT NULL REFERENCES rule_revisions(checksum),
    id TEXT NOT NULL,
    code TEXT NOT NULL,
    profile TEXT NOT NULL,
    name TEXT NOT NULL,
    status TEXT NOT NULL,
    PRIMARY KEY (revision, id)
);

CREATE TABLE employees (
    revision TEXT NOT NULL,
    id TEXT NOT NULL,
    client_id TEXT NOT NULL,
    registration TEXT NOT NULL,
    name TEXT NOT NULL,
    PRIMARY KEY (revision, id),
    UNIQUE (revision, id, client_id),
    FOREIGN KEY (revision, client_id) REFERENCES clients(revision, id)
);

CREATE TABLE client_bindings (
    id INTEGER PRIMARY KEY,
    revision TEXT NOT NULL,
    inventory_id INTEGER NOT NULL REFERENCES scan_runs(id),
    prefix TEXT NOT NULL,
    client_id TEXT NOT NULL,
    employee_id TEXT,
    evidence TEXT NOT NULL,
    FOREIGN KEY (revision, client_id) REFERENCES clients(revision, id),
    FOREIGN KEY (revision, employee_id, client_id) REFERENCES employees(revision, id, client_id)
);

CREATE INDEX bindings_by_inventory ON client_bindings (revision, inventory_id, prefix);

CREATE TABLE classification_runs (
    id INTEGER PRIMARY KEY,
    inventory_id INTEGER NOT NULL REFERENCES scan_runs(id),
    revision TEXT NOT NULL REFERENCES rule_revisions(checksum),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (inventory_id, revision),
    UNIQUE (id, inventory_id, revision)
);

CREATE TABLE suggestions (
    classification_id INTEGER NOT NULL,
    inventory_id INTEGER NOT NULL,
    revision TEXT NOT NULL,
    path TEXT NOT NULL,
    category TEXT,
    client_id TEXT,
    employee_id TEXT,
    department TEXT,
    year INTEGER,
    competence TEXT,
    document_date TEXT,
    installment TEXT,
    markers TEXT NOT NULL,
    evidence TEXT NOT NULL,
    score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 100),
    state TEXT NOT NULL CHECK (state IN ('alta', 'conferencia', 'manual')),
    target TEXT,
    PRIMARY KEY (classification_id, path),
    FOREIGN KEY (classification_id, inventory_id, revision) REFERENCES classification_runs(id, inventory_id, revision),
    FOREIGN KEY (inventory_id, path) REFERENCES items(run_id, path),
    FOREIGN KEY (revision, category) REFERENCES categories(revision, id),
    FOREIGN KEY (revision, client_id) REFERENCES clients(revision, id),
    FOREIGN KEY (revision, employee_id, client_id) REFERENCES employees(revision, id, client_id)
);

CREATE INDEX suggestions_by_review ON suggestions (classification_id, state, path);
CREATE INDEX suggestions_by_context ON suggestions (classification_id, client_id, department, year, competence, path);

CREATE TABLE file_hashes (
    inventory_id INTEGER NOT NULL,
    path TEXT NOT NULL,
    algorithm TEXT NOT NULL CHECK (algorithm = 'sha256'),
    digest TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    checked_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    PRIMARY KEY (inventory_id, path, algorithm),
    FOREIGN KEY (inventory_id, path) REFERENCES items(run_id, path)
);

CREATE INDEX hashes_by_digest ON file_hashes (inventory_id, algorithm, digest);
