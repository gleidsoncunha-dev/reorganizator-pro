-- Raízes escolhidas pelo operador, com o perfil do volume detectado na última
-- conferência. A chave do caminho segue a comparação sem caixa do Windows.
CREATE TABLE roots (
    id INTEGER PRIMARY KEY,
    path TEXT NOT NULL,
    path_key TEXT NOT NULL UNIQUE,
    identity TEXT NOT NULL,
    volume TEXT,
    profile TEXT NOT NULL CHECK (
        profile IN ('ntfs_local', 'drive_espelho', 'drive_streaming', 'somente_leitura')
    ),
    profile_reason TEXT NOT NULL,
    drive_account TEXT,
    drive_root TEXT,
    contains_sync INTEGER NOT NULL DEFAULT 0 CHECK (contains_sync IN (0, 1)),
    sync_hint INTEGER NOT NULL DEFAULT 0 CHECK (sync_hint IN (0, 1)),
    declared_sync INTEGER CHECK (declared_sync IN (0, 1)),
    registered_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    checked_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

-- Autorização de execução por acréscimo. A autorização guarda o perfil, a conta,
-- a identidade e o volume vistos no momento. Qualquer diferença posterior a invalida.
CREATE TABLE root_authorizations (
    id INTEGER PRIMARY KEY,
    root_id INTEGER NOT NULL REFERENCES roots(id),
    action TEXT NOT NULL CHECK (action IN ('autorizar', 'revogar', 'declarar_sincronizacao')),
    profile TEXT NOT NULL,
    drive_account TEXT,
    identity TEXT NOT NULL,
    volume TEXT,
    recovery TEXT CHECK (recovery IN ('backup_independente', 'lixeira_drive', 'outro')),
    note TEXT,
    synchronized INTEGER CHECK (synchronized IN (0, 1)),
    operator TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX root_authorizations_by_root ON root_authorizations (root_id, id);

ALTER TABLE scan_runs ADD COLUMN root_id INTEGER REFERENCES roots(id);

ALTER TABLE scan_runs ADD COLUMN root_profile TEXT;
