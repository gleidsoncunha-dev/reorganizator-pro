"""Mede páginas, pausa e retomada (UI-01) com arquivos fictícios em NTFS."""

import argparse
import json
import os
import platform
import sqlite3
import time
from pathlib import Path
from statistics import quantiles

import PySide6
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from reorganizator import __version__, browse
from reorganizator.catalog import open_catalog
from reorganizator.ui import jobs
from reorganizator.ui.tasks import Catalog
from reorganizator.windows import (
    create_private_directory,
    current_user_sid,
    directory_handle,
    local_ntfs,
    local_path,
)

PAGE_LIMIT_MS = 500
PAUSE_LIMIT_MS = 1000
FOLDERS = 300
FILES_PER_FOLDER = 999
REPETITIONS = 30
PAYLOAD = b"Documento ficticio\n"


def make_tree(root, folders, files_per_folder):
    if not root.is_absolute():
        raise ValueError("Escolha um caminho absoluto em NTFS local, fora do Git.")
    root = local_path(root)
    if (
        not local_ntfs(root)
        or root.name.casefold() == ".git"
        or any((path / ".git").exists() for path in root.parents)
    ):
        raise ValueError("Escolha um caminho absoluto em NTFS local, fora do Git.")
    with directory_handle(root.parent, require_local=True):
        create_private_directory(root, current_user_sid(), exist_ok=False)
        with directory_handle(root, require_local=True):
            source = root / "origem"
            source.mkdir()
            for index in range(folders):
                directory = source / f"Lote-{index:04}"
                directory.mkdir()
                for number in range(files_per_folder):
                    with (directory / f"Documento-{number:04}.txt").open("xb") as item:
                        item.write(PAYLOAD)
    return source


def wait_for(condition, errors, timeout_s, *, interval_ms=10):
    deadline = time.perf_counter() + timeout_s
    while not condition():
        if errors:
            raise RuntimeError(errors[0])
        if time.perf_counter() >= deadline:
            raise TimeoutError("A condição de homologação excedeu o prazo.")
        loop = QEventLoop()
        QTimer.singleShot(interval_ms, loop.quit)
        loop.exec()
    if errors:
        raise RuntimeError(errors[0])


def measure_pages(catalog, run_id, repetitions, errors):
    queries = {
        "arvore_pastas": (browse.tree_children, (run_id, "")),
        "arvore_arquivos": (browse.tree_children, (run_id, "Lote-0000")),
        "tabela_busca": (browse.search_items, (run_id, "Documento")),
    }
    samples = {name: [] for name in queries}
    for _ in range(repetitions):
        for name, (query, args) in queries.items():
            answers = []
            started = time.perf_counter()

            def record(page, answers=answers, started=started):
                answers.append((page, (time.perf_counter() - started) * 1000))

            catalog.read(query, *args, on_result=record, on_error=errors.append)
            wait_for(
                lambda answers=answers: bool(answers),
                errors,
                timeout_s=10,
                interval_ms=1,
            )
            page, elapsed = answers[0]
            if not catalog.busy or not page["itens"]:
                raise RuntimeError("Amostra sem resultado ou fora da varredura ativa.")
            samples[name].append(elapsed)
    return {
        name: {
            "amostras": len(values),
            "p95": quantiles(values, n=20, method="inclusive")[-1],
            "maximo": max(values),
        }
        for name, values in samples.items()
    }


def run_scan(directory, source, folders, files_per_folder, repetitions):
    expected = folders * (1 + files_per_folder)
    catalog = Catalog(directory)
    ready, errors, progress, paused, completed = [], [], [], [], []
    catalog.ready.connect(lambda: ready.append(True))
    catalog.failed.connect(errors.append)
    catalog.start()
    try:
        wait_for(lambda: bool(ready), errors, timeout_s=20)
        started = time.perf_counter()
        catalog.run(
            jobs.scan,
            source,
            stop_event=catalog.stop_event,
            on_result=paused.append,
            on_error=errors.append,
            on_progress=progress.append,
        )
        wait_for(
            lambda: paused or (progress and progress[-1]["itens"] >= expected * 0.9),
            errors,
            timeout_s=1200,
        )
        if paused:
            raise RuntimeError("A varredura terminou antes das medições.")
        milestone = progress[-1]
        run_id = milestone["inventario_id"]
        pages = measure_pages(catalog, run_id, repetitions, errors)

        stop_requested = time.perf_counter()
        catalog.request_stop()
        wait_for(lambda: bool(paused), errors, timeout_s=20)
        pause_ms = (time.perf_counter() - stop_requested) * 1000
        before_resume = paused[0]
        if not (
            before_resume["pausada"]
            and before_resume["diretorios_pendentes"] > 0
            and before_resume["total_itens"] < expected
        ):
            raise RuntimeError("A varredura não ficou disponível para retomada.")

        catalog.run(
            jobs.resume,
            stop_event=catalog.stop_event,
            on_result=completed.append,
            on_error=errors.append,
            on_progress=lambda _: None,
        )
        wait_for(lambda: bool(completed), errors, timeout_s=1200)
        scan_seconds = time.perf_counter() - started
    finally:
        if not catalog.close():
            raise RuntimeError("As conexões do catálogo não encerraram.")

    report = completed[0]
    if (
        report["inventario_id"] != run_id
        or report["estado"] != "completo"
        or report["diretorios_pendentes"]
        or report["erros"]
        or report["total_itens"] != expected
        or report["itens"]
        != {"arquivo": folders * files_per_folder, "diretorio": folders}
        or report["bytes_conhecidos"] != folders * files_per_folder * len(PAYLOAD)
    ):
        raise RuntimeError("Contagens ou estado divergentes depois da retomada.")
    with open_catalog(directory) as connection:
        if (
            connection.execute("PRAGMA quick_check").fetchone()[0] != "ok"
            or connection.execute("PRAGMA foreign_key_check").fetchone() is not None
        ):
            raise RuntimeError("Falha na verificação de integridade do catálogo.")
    return {
        "itens": expected,
        "arquivos": report["itens"]["arquivo"],
        "pastas": folders,
        "itens_no_inicio_da_medicao": milestone["itens"],
        "itens_confirmados_na_pausa": before_resume["total_itens"],
        "pastas_pendentes_na_pausa": before_resume["diretorios_pendentes"],
        "varredura_e_retomada_s": round(scan_seconds, 2),
        "pausa_ms": round(pause_ms, 2),
        "paginas_ms": pages,
        "metas_ok": pause_ms <= PAUSE_LIMIT_MS
        and all(values["p95"] <= PAGE_LIMIT_MS for values in pages.values()),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pasta", required=True, type=Path, help="Pasta nova em NTFS.")
    args = parser.parse_args()

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication([])
    started = time.perf_counter()
    source = make_tree(args.pasta, FOLDERS, FILES_PER_FOLDER)
    preparation = round(time.perf_counter() - started, 2)
    result = run_scan(
        args.pasta / "catalogo",
        source,
        FOLDERS,
        FILES_PER_FOLDER,
        REPETITIONS,
    )
    print(
        json.dumps(
            {
                "versao": __version__,
                "python": platform.python_version(),
                "sqlite": sqlite3.sqlite_version,
                "pyside": PySide6.__version__,
                "qt_plataforma": app.platformName(),
                "preparacao_s": preparation,
                **result,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if result["metas_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
