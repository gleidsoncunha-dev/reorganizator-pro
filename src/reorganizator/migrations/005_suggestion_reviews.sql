CREATE TABLE suggestion_reviews (
    id INTEGER PRIMARY KEY,
    classification_id INTEGER NOT NULL,
    path TEXT NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('aceitar', 'rejeitar', 'corrigir', 'propor_regra')),
    category TEXT,
    department TEXT,
    target TEXT,
    note TEXT,
    operator TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    FOREIGN KEY (classification_id, path) REFERENCES suggestions(classification_id, path)
);

CREATE INDEX suggestion_reviews_by_item ON suggestion_reviews (classification_id, path, action, id);

ALTER TABLE plans ADD COLUMN review_mark INTEGER NOT NULL DEFAULT 0;
