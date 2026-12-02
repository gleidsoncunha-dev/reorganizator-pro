ALTER TABLE scan_runs ADD COLUMN volume_profile TEXT NOT NULL DEFAULT 'padrao'
    CHECK (volume_profile IN ('padrao', 'laboratorio_drive'));

ALTER TABLE migration_lab ADD COLUMN volume_profile TEXT NOT NULL DEFAULT 'ntfs_local'
    CHECK (volume_profile IN ('ntfs_local', 'google_drive'));

ALTER TABLE migration_lab ADD COLUMN area_root TEXT;

ALTER TABLE migration_lab ADD COLUMN area_identity TEXT;

CREATE TABLE migration_sync_checks (
    id INTEGER PRIMARY KEY,
    lab_id TEXT NOT NULL REFERENCES migration_lab(id),
    through_seq INTEGER NOT NULL REFERENCES migration_journal(seq),
    result TEXT NOT NULL CHECK (result IN ('confirmada', 'divergente')),
    operator TEXT NOT NULL,
    checked_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX migration_sync_by_seq ON migration_sync_checks (through_seq, id);
