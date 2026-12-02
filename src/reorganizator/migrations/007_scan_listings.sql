CREATE TABLE scan_listings (
    run_id INTEGER NOT NULL REFERENCES scan_runs(id),
    path TEXT NOT NULL,
    PRIMARY KEY (run_id, path)
) WITHOUT ROWID;
