-- Exclusões do plano (SPEC §6 e §8.5). Ficam fora de operations porque não vêm
-- de sugestões de classificação e têm aprovação própria. O caminho é relativo à
-- raiz de origem do plano. Uma sugestão das regras só vira exclusão depois da
-- aprovação do operador.
CREATE TABLE deletions (
    id INTEGER PRIMARY KEY,
    plan_id INTEGER NOT NULL REFERENCES plans(id),
    path TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('excluir_arquivo', 'excluir_pasta_vazia')),
    reason TEXT NOT NULL CHECK (reason IN (
        'copia_exata', 'residuo', 'origem_ja_transferida', 'pasta_vazia',
        'decisao_operador'
    )),
    origin TEXT NOT NULL CHECK (origin IN ('sugestao', 'operador')),
    note TEXT,
    kept TEXT,
    evidence TEXT NOT NULL DEFAULT '{}',
    bytes INTEGER,
    source_token TEXT,
    state TEXT NOT NULL DEFAULT 'bloqueada' CHECK (state IN ('liberada', 'bloqueada')),
    fingerprint TEXT NOT NULL DEFAULT '',
    operator TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    CHECK ((reason = 'decisao_operador') = (note IS NOT NULL)),
    CHECK ((reason = 'copia_exata') = (kept IS NOT NULL)),
    UNIQUE (plan_id, path),
    UNIQUE (id, plan_id)
);

CREATE INDEX deletions_by_state ON deletions (plan_id, state, id);

CREATE TABLE deletion_conflicts (
    plan_id INTEGER NOT NULL,
    deletion_id INTEGER NOT NULL,
    reason TEXT NOT NULL,
    severity TEXT NOT NULL CHECK (severity IN ('bloqueio', 'risco')),
    related TEXT,
    FOREIGN KEY (deletion_id, plan_id) REFERENCES deletions(id, plan_id)
);

CREATE INDEX deletion_conflicts_by_deletion ON deletion_conflicts (deletion_id, severity, reason);
CREATE INDEX deletion_conflicts_by_plan ON deletion_conflicts (plan_id, severity, reason);

-- Aprovação separada das movimentações. Vale só para a impressão digital atual
-- da exclusão. Qualquer mudança exige nova revisão.
CREATE TABLE deletion_reviews (
    id INTEGER PRIMARY KEY,
    plan_id INTEGER NOT NULL,
    deletion_id INTEGER NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('aprovar', 'rejeitar')),
    deletion_fingerprint TEXT NOT NULL,
    revision TEXT NOT NULL,
    operator TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    FOREIGN KEY (deletion_id, plan_id) REFERENCES deletions(id, plan_id)
);

CREATE INDEX deletion_reviews_by_deletion ON deletion_reviews (deletion_id, id);

ALTER TABLE plans ADD COLUMN deletion_fingerprint TEXT NOT NULL DEFAULT '';

ALTER TABLE execution_items ADD COLUMN deletion_id INTEGER REFERENCES deletions(id);

ALTER TABLE execution_items ADD COLUMN deletion_approval_id INTEGER
    REFERENCES deletion_reviews(id);

-- Na exclusão, destination é a pasta da Lixeira do usuário no volume e
-- destination_parent_identity guarda a identidade da raiz do volume, onde a
-- Lixeira fica, porque a pasta da Lixeira pode ainda não existir antes do
-- primeiro envio. recycle_entry é a entrada $R criada pelo Windows.
ALTER TABLE journal ADD COLUMN deletion_id INTEGER REFERENCES deletions(id);

ALTER TABLE journal ADD COLUMN deletion_approval_id INTEGER
    REFERENCES deletion_reviews(id);

ALTER TABLE journal ADD COLUMN recycle_entry TEXT;

CREATE INDEX journal_by_deletion ON journal (deletion_id, action, seq)
