import csv
import json

from .catalog import transaction


def inventory_report(db, run_id):
    with transaction(db, write=False):
        return _read_report(db, run_id)


def _read_report(db, run_id):
    rows = db.execute(
        """
        SELECT kind, status, policy_version, started_at, finished_at,
               (SELECT count(*) FROM scan_queue WHERE run_id = scan_runs.id) AS pending
        FROM scan_runs WHERE id = ?
        """,
        (run_id,),
    ).fetchone()
    if rows is None:
        raise ValueError("ID de inventário inexistente.")
    totals = db.execute(
        """
        SELECT kind, count(*) AS total, sum(size) AS bytes,
               count(*) - count(size) AS unknown_size, sum(empty) AS empty
        FROM items WHERE run_id = ? GROUP BY kind ORDER BY kind
        """,
        (run_id,),
    ).fetchall()
    counts = {"exclusoes": {}, "erros": {}}
    for row in db.execute(
        "SELECT category, reason, total FROM scan_counts WHERE run_id = ? ORDER BY reason",
        (run_id,),
    ):
        counts[row["category"]][row["reason"]] = row["total"]
    is_map = rows["kind"] == "mapa_txt"
    return {
        "inventario_id": run_id,
        "fonte": rows["kind"],
        "estado": rows["status"],
        "politica_versao": rows["policy_version"],
        "inicio_utc": rows["started_at"],
        "fim_utc": rows["finished_at"],
        "diretorios_pendentes": rows["pending"],
        "total_itens": sum(row["total"] for row in totals),
        "itens": {row["kind"]: row["total"] for row in totals},
        "bytes_conhecidos": None
        if is_map
        else sum(row["bytes"] or 0 for row in totals),
        "itens_sem_tamanho": None
        if is_map
        else sum(row["unknown_size"] for row in totals if row["kind"] != "diretorio"),
        "pastas_vazias_confirmadas": None
        if is_map
        else sum(row["empty"] or 0 for row in totals),
        **counts,
    }


def write_report(report, output, format_name):
    if format_name == "json":
        json.dump(report, output, ensure_ascii=False, indent=2)
        output.write("\n")
        return
    if format_name != "csv":
        raise ValueError("Formato de relatório inválido.")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("secao", "campo", "valor"))
    for field, value in report.items():
        if isinstance(value, dict):
            writer.writerows((field, name, amount) for name, amount in value.items())
        else:
            writer.writerow(
                ("inventario", field, "indefinido" if value is None else value)
            )
