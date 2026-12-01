"""Mede as consultas paginadas da interface em uma massa fictícia (UI-01).

Gera um mapa ``TREE /A`` fictício, importa e classifica em um catálogo novo
dentro da pasta indicada e mede o p95 das páginas usadas pela interface.
Nenhuma pasta real é lida: o mapa é texto gerado pelo próprio script.

Uso:
    python scripts/medir_interface.py --pasta C:\\Temp\\medicao-ui --clientes 2480
"""

import argparse
import json
import threading
import time
from pathlib import Path
from statistics import quantiles

from reorganizator import browse
from reorganizator.catalog import open_catalog
from reorganizator.classification.config import load_revision
from reorganizator.classification.service import classify_inventory
from reorganizator.inventory import import_map

DEPARTMENTS = ("FISCAL", "CONTABIL", "PESSOAL")
YEARS = (2023, 2024, 2025)


def _tree(clients):
    """Estrutura fictícia: cliente / departamento / exercício / competência."""
    return [
        (
            f"{number:05d} - EMPRESA FICTICIA {number:05d}",
            [
                (
                    department,
                    [
                        (
                            str(year),
                            [(f"{month:02d}-{year}", []) for month in range(1, 13)],
                        )
                        for year in YEARS
                    ],
                )
                for department in DEPARTMENTS
            ],
        )
        for number in range(1, clients + 1)
    ]


def _lines(children, prefix=""):
    for position, (name, grandchildren) in enumerate(children):
        last = position == len(children) - 1
        yield f"{prefix}{'\\---' if last else '+---'}{name}"
        yield from _lines(grandchildren, prefix + ("    " if last else "|   "))


def _write_map(path, clients):
    root = [("01 - CLIENTES", _tree(clients))]
    with path.open("w", encoding="utf-8") as output:
        output.write(
            "Listagem de caminhos de pasta\nNúmero de série do volume: 0000-0000\n"
        )
        output.write("Z:\\\n")
        for line in _lines(root):
            output.write(line + "\n")


def _p95(fn, repeat):
    samples = []
    for _ in range(repeat):
        started = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - started) * 1000)
    return round(quantiles(samples, n=20)[-1], 1), round(max(samples), 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pasta", type=Path, required=True)
    parser.add_argument("--clientes", type=int, default=2480)
    parser.add_argument("--repeticoes", type=int, default=30)
    args = parser.parse_args()
    args.pasta.mkdir(parents=False, exist_ok=False)
    map_path = args.pasta / "mapa-ficticio.txt"
    _write_map(map_path, args.clientes)

    result = {}
    with open_catalog(args.pasta / "catalogo") as db:
        started = time.perf_counter()
        run_id = import_map(db, map_path)
        result["importacao_s"] = round(time.perf_counter() - started, 2)
        result["itens"] = db.execute(
            "SELECT count(*) FROM items WHERE run_id = ?", (run_id,)
        ).fetchone()[0]
        started = time.perf_counter()
        classification = classify_inventory(db, run_id, load_revision())
        result["classificacao_s"] = round(time.perf_counter() - started, 2)
        classification_id = classification["classificacao_id"]
        deep = "01 - CLIENTES/01240 - EMPRESA FICTICIA 01240/FISCAL/2024"
        top = browse.proposed_children(db, classification_id=classification_id)
        first_folder = next((item for item in top["itens"] if item["pasta"]), None)
        checks = {
            "arvore_raiz": lambda: browse.tree_children(db, run_id, "", limit=200),
            "arvore_clientes_pagina": lambda: browse.tree_children(
                db, run_id, "01 - CLIENTES", after="01200", limit=200
            ),
            "arvore_profunda": lambda: browse.tree_children(
                db, run_id, deep, limit=200
            ),
            "proposta_raiz": lambda: browse.proposed_children(
                db, classification_id=classification_id, limit=200
            ),
            "proposta_nivel_1": lambda: browse.proposed_children(
                db,
                classification_id=classification_id,
                prefix=first_folder["caminho"] if first_folder else "",
                limit=200,
            ),
            "propostas_pagina": lambda: browse.suggestions(
                db, classification_id, after="01 - CLIENTES/01200", limit=200
            ),
            "propostas_manual": lambda: browse.suggestions(
                db, classification_id, state="manual", limit=200
            ),
            "propostas_texto": lambda: browse.suggestions(
                db, classification_id, text="01240", limit=200
            ),
            "busca_nome": lambda: browse.search_items(db, run_id, "07-2024", limit=200),
            "painel": lambda: browse.dashboard(db, run_id, classification_id),
            "opcoes_de_filtro": lambda: browse.filter_options(db, classification_id),
        }
        result["consultas_ms_p95_max"] = {
            name: _p95(check, args.repeticoes) for name, check in checks.items()
        }
        # Páginas na conexão de leitura enquanto outra conexão soma os agregados,
        # como fazem as threads de leitura e de agregados da interface.
        stop = threading.Event()

        def aggregates():
            with open_catalog(args.pasta / "catalogo") as other:
                while not stop.is_set():
                    browse.dashboard(other, run_id, classification_id)
                    browse.filter_options(other, classification_id)

        worker = threading.Thread(target=aggregates)
        worker.start()
        time.sleep(0.5)
        try:
            result["paginas_com_agregados_em_paralelo_ms_p95_max"] = {
                name: _p95(checks[name], args.repeticoes)
                for name in (
                    "arvore_clientes_pagina",
                    "proposta_raiz",
                    "propostas_pagina",
                )
            }
        finally:
            stop.set()
            worker.join()
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
