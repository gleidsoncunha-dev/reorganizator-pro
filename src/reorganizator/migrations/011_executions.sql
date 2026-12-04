-- Lotes de execução de um plano aprovado (SPEC §8.3). O código é o da prévia
-- aceita pelo operador. Um lote interrompido continua em_andamento até ser
-- retomado ou cancelado. O manifesto fica fora das raízes, na pasta do catálogo.
CREATE TABLE executions (
    id TEXT PRIMARY KEY,
    plan_id INTEGER NOT NULL REFERENCES plans(id),
    plan_fingerprint TEXT NOT NULL,
    confirmation TEXT NOT NULL,
    source_root_id INTEGER NOT NULL REFERENCES roots(id),
    destination_root_id INTEGER NOT NULL REFERENCES roots(id),
    synchronized INTEGER NOT NULL CHECK (synchronized IN (0, 1)),
    manifest TEXT NOT NULL,
    operator TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'em_andamento'
        CHECK (state IN ('em_andamento', 'pausada', 'concluida', 'cancelada')),
    started_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    paused_at TEXT,
    finished_at TEXT
);

CREATE INDEX executions_by_plan ON executions (plan_id, started_at);
CREATE INDEX executions_by_state ON executions (state);

-- Registro durável de cada escrita: intenção antes, conferência depois.
-- Generaliza o migration_journal do laboratório para os seis tipos da SPEC §6.
-- Caminhos absolutos, para que o journal sozinho permita reconstruir o estado.
CREATE TABLE journal (
    seq INTEGER PRIMARY KEY,
    id TEXT NOT NULL UNIQUE,
    execution_id TEXT NOT NULL REFERENCES executions(id),
    position INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN (
        'criar_pasta', 'mover_arquivo', 'mover_pasta', 'transferir_arquivo',
        'excluir_arquivo', 'excluir_pasta_vazia'
    )),
    action TEXT NOT NULL CHECK (action IN ('executar', 'reverter')),
    reverses TEXT REFERENCES journal(id),
    operation_id INTEGER REFERENCES operations(id),
    approval_id INTEGER REFERENCES reviews(id),
    source TEXT,
    destination TEXT NOT NULL,
    source_parent_identity TEXT,
    destination_parent_identity TEXT NOT NULL,
    source_fingerprint TEXT,
    destination_fingerprint TEXT,
    operator TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'pendente' CHECK (state IN (
        'pendente', 'confirmada', 'recuperada', 'ja_existia', 'nao_executada',
        'intervencao'
    )),
    error_code TEXT,
    started_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    checked_at TEXT,
    CHECK ((action = 'reverter') = (reverses IS NOT NULL))
);

CREATE INDEX journal_by_execution ON journal (execution_id, position, seq);
CREATE INDEX journal_by_operation ON journal (operation_id, action, seq);
CREATE INDEX journal_by_reversal ON journal (reverses, seq);
CREATE INDEX journal_by_state ON journal (state, seq);

-- Itens do lote na ordem fixa da SPEC §8.3. Pastas a criar não têm linha em
-- operations: vêm das dependências das operações aprovadas do lote.
CREATE TABLE execution_items (
    execution_id TEXT NOT NULL REFERENCES executions(id),
    position INTEGER NOT NULL,
    kind TEXT NOT NULL,
    operation_id INTEGER REFERENCES operations(id),
    approval_id INTEGER REFERENCES reviews(id),
    operation_fingerprint TEXT,
    source TEXT,
    destination TEXT NOT NULL,
    source_fingerprint TEXT,
    bytes INTEGER,
    dependencies TEXT NOT NULL DEFAULT '[]',
    state TEXT NOT NULL DEFAULT 'pendente' CHECK (state IN (
        'pendente', 'concluida', 'ja_existia', 'bloqueada', 'falhou', 'cancelada'
    )),
    reason TEXT,
    journal_id TEXT REFERENCES journal(id),
    PRIMARY KEY (execution_id, position)
);

CREATE INDEX execution_items_by_state ON execution_items (execution_id, state, position);
CREATE INDEX execution_items_by_operation ON execution_items (operation_id, state);

-- Conferência da nuvem, feita pelo operador, quando uma das raízes é espelhada.
CREATE TABLE execution_sync_checks (
    id INTEGER PRIMARY KEY,
    execution_id TEXT NOT NULL REFERENCES executions(id),
    through_seq INTEGER NOT NULL REFERENCES journal(seq),
    result TEXT NOT NULL CHECK (result IN ('confirmada', 'divergente')),
    operator TEXT NOT NULL,
    checked_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX execution_sync_by_seq ON execution_sync_checks (execution_id, through_seq, id)
