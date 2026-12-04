-- Conferência de transferência (SPEC §8.8, EXE-06). Somente leitura: compara
-- duas varreduras encerradas, entre duas pastas escolhidas pelo operador ou
-- depois de um lote. Os caminhos dos itens são relativos à raiz da varredura
-- correspondente.
CREATE TABLE transfer_checks (
    id INTEGER PRIMARY KEY,
    mode TEXT NOT NULL CHECK (mode IN ('pastas', 'lote')),
    source_run_id INTEGER NOT NULL REFERENCES scan_runs(id),
    destination_run_id INTEGER NOT NULL REFERENCES scan_runs(id),
    execution_id TEXT REFERENCES executions(id),
    complete INTEGER NOT NULL CHECK (complete IN (0, 1)),
    reading TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    CHECK ((mode = 'lote') = (execution_id IS NOT NULL)),
    CHECK (mode = 'lote' OR source_run_id <> destination_run_id)
);

CREATE INDEX transfer_checks_by_execution ON transfer_checks (execution_id, id);

CREATE TABLE transfer_check_items (
    check_id INTEGER NOT NULL REFERENCES transfer_checks(id),
    position INTEGER NOT NULL,
    kind TEXT NOT NULL,
    result TEXT NOT NULL CHECK (result IN (
        'presente_igual', 'presente_diferente', 'ausente_no_destino',
        'so_no_destino', 'ficou_para_tras', 'origem_ainda_presente', 'na_lixeira',
        'nao_conferido'
    )),
    reason TEXT,
    source TEXT,
    destination TEXT,
    bytes INTEGER,
    sha256 TEXT,
    source_fingerprint TEXT,
    destination_fingerprint TEXT,
    operation_id INTEGER REFERENCES operations(id),
    deletion_id INTEGER REFERENCES deletions(id),
    journal_id TEXT REFERENCES journal(id),
    PRIMARY KEY (check_id, position),
    CHECK (source IS NOT NULL OR destination IS NOT NULL)
);

CREATE INDEX transfer_items_by_result ON transfer_check_items (check_id, result, position);
CREATE INDEX transfer_items_by_source ON transfer_check_items (check_id, source);

-- O SHA-256 vale para a impressão digital do arquivo, que inclui a identidade
-- no volume, as datas e o tamanho. Uma nova varredura do mesmo arquivo, sem
-- alteração, reaproveita o hash já calculado.
CREATE INDEX hashes_by_fingerprint ON file_hashes (fingerprint, algorithm)
