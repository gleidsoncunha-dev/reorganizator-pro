"""Comparação de observações persistidas, com cobertura por diretório."""

from .catalog import transaction
from .planning.paths import windows_key

COMPARISON_LABELS = {
    "novos_confirmados": "Novos caminhos confirmados",
    "sem_observacao_na_base": "Só vistos na recente, sem confirmação na base",
    "ausencias_confirmadas": "Ausências confirmadas",
    "ausencias_indeterminadas": "Ausências indeterminadas",
    "metadados_alterados": "Metadados alterados",
    "metadados_sem_diferencas": "Metadados sem diferenças",
}

_COMPARE = """
    SELECT state, count(*) AS total
    FROM (
        SELECT CASE
            WHEN recent.path IS NULL AND listing.path IS NULL
                THEN 'ausencias_indeterminadas'
            WHEN recent.path IS NULL THEN 'ausencias_confirmadas'
            WHEN base.kind IS NOT recent.kind OR base.size IS NOT recent.size
              OR base.created_at IS NOT recent.created_at
              OR base.modified_at IS NOT recent.modified_at
              OR base.attributes IS NOT recent.attributes
              OR base.availability IS NOT recent.availability
              OR (base.empty IS NOT NULL AND recent.empty IS NOT NULL
                  AND base.empty != recent.empty)
              OR (base.fingerprint IS NOT NULL AND recent.fingerprint IS NOT NULL
                  AND base.fingerprint != recent.fingerprint)
                THEN 'metadados_alterados'
            ELSE 'metadados_sem_diferencas'
        END AS state
        FROM items AS base
        LEFT JOIN items AS recent ON recent.run_id = :recent AND recent.path = base.path
        LEFT JOIN scan_listings AS listing
            ON listing.run_id = :recent AND listing.path = base.parent
            AND recent.path IS NULL
        WHERE base.run_id = :base
        UNION ALL
        SELECT CASE WHEN listing.path IS NULL THEN 'sem_observacao_na_base'
                    ELSE 'novos_confirmados' END
        FROM items AS recent
        LEFT JOIN items AS base ON base.run_id = :base AND base.path = recent.path
        LEFT JOIN scan_listings AS listing
            ON listing.run_id = :base AND listing.path = recent.parent
        WHERE recent.run_id = :recent AND base.path IS NULL
    )
    GROUP BY state
"""


def _scope(run):
    # No Drive para computador, o índice da pasta muda a cada reinício do
    # cliente. Ali o escopo é a conta, pelo rótulo do volume, e o caminho.
    # Nos demais volumes vale a identidade da pasta raiz.
    volume = run["root_volume"]
    identity = ("conta", volume) if volume else ("pasta", run["root_identity"])
    return windows_key(run["source"]), identity, run["policy_version"]


def _finished_scan(run):
    return (
        run["kind"] == "varredura"
        and run["status"] in ("completo", "parcial")
        and bool(run["root_identity"])
    )


def comparison_bases(runs, recent_id):
    recent = next((run for run in runs if run["id"] == recent_id), None)
    if recent is None or not _finished_scan(recent):
        return []
    scope = _scope(recent)
    return [
        base
        for base in runs
        if base["id"] < recent_id and _finished_scan(base) and _scope(base) == scope
    ]


def compare_scans(db, base_id, recent_id):
    with transaction(db, write=False):
        runs = db.execute(
            "SELECT * FROM scan_runs WHERE id IN (?, ?) ORDER BY id",
            (base_id, recent_id),
        ).fetchall()
        if not comparison_bases(runs, recent_id):
            raise ValueError(
                "Escolha duas varreduras encerradas da mesma origem e política, "
                "com a base anterior à recente."
            )
        base, recent = runs
        counts = dict.fromkeys(COMPARISON_LABELS, 0)
        counts.update(
            db.execute(_COMPARE, {"base": base_id, "recent": recent_id}).fetchall()
        )
        return {
            "varredura_base_id": base["id"],
            "estado_base": base["status"],
            "varredura_recente_id": recent["id"],
            "estado_recente": recent["status"],
            "itens": counts,
        }
