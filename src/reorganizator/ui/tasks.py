"""Conexões do catálogo em threads próprias.

Cada conexão SQLite pertence à thread que a abriu. A interface usa três: uma
de leitura para páginas e árvores, outra para agregados mais demorados (painel
e opções de filtro) e uma de trabalho, que executa uma tarefa de cada vez
(varredura, classificação, simulação, revisão e exportação). Assim as páginas
continuam respondendo enquanto a varredura grava em lotes ou um total é somado.
"""

import itertools
import queue
import sqlite3
import threading

from PySide6.QtCore import QObject, QThread, Signal

from ..catalog import open_catalog

GENERIC_FAILURE = "Falha no acesso à origem ou ao catálogo local protegido."


def friendly_error(error):
    """Mensagem curta, sem caminhos nem detalhes internos do sistema."""
    if isinstance(error, ValueError):
        return str(error)
    if isinstance(error, FileExistsError):
        return "O arquivo de saída já existe e não foi substituído."
    if (
        isinstance(error, OSError)
        and error.errno is None
        and getattr(error, "winerror", None) is None
        and len(error.args) == 1
        and isinstance(error.args[0], str)
    ):
        # Mensagens próprias da aplicação, como pasta fora de repositórios Git.
        return error.args[0]
    if isinstance(error, (OSError, sqlite3.Error, KeyError)):
        return GENERIC_FAILURE
    return "Falha inesperada. A operação foi interrompida sem alterar a origem."


class CatalogThread(QThread):
    """Executa funções ``fn(db, ...)`` em sequência sobre uma conexão própria."""

    opened = Signal()
    open_failed = Signal(str)
    job_finished = Signal(int, object)
    job_failed = Signal(int, str)
    job_progress = Signal(int, object)

    def __init__(self, directory, name, parent=None):
        super().__init__(parent)
        self.setObjectName(name)
        self.directory = directory
        self._jobs = queue.Queue()

    def submit(self, job_id, fn, args, kwargs, with_progress):
        self._jobs.put((job_id, fn, args, kwargs, with_progress))

    def stop(self):
        self._jobs.put(None)

    def run(self):
        try:
            with open_catalog(self.directory) as db:
                self.opened.emit()
                while (job := self._jobs.get()) is not None:
                    self._execute(db, *job)
        except Exception as error:  # noqa: BLE001 - convertida em mensagem segura
            self.open_failed.emit(friendly_error(error))

    def _execute(self, db, job_id, fn, args, kwargs, with_progress):
        if with_progress:
            kwargs = {
                **kwargs,
                "report": lambda value: self.job_progress.emit(job_id, value),
            }
        try:
            result = fn(db, *args, **kwargs)
        except Exception as error:  # noqa: BLE001 - convertida em mensagem segura
            if db.in_transaction:
                db.execute("ROLLBACK")
            self.job_failed.emit(job_id, friendly_error(error))
        else:
            self.job_finished.emit(job_id, result)


class Catalog(QObject):
    """Ponto único de acesso ao catálogo pela interface."""

    ready = Signal()
    failed = Signal(str)
    busy_changed = Signal(bool)

    def __init__(self, directory, parent=None):
        super().__init__(parent)
        self.directory = directory
        self._ids = itertools.count(1)
        self._callbacks = {}
        self._pending_open = 3
        self._busy_job = None
        self.stop_event = threading.Event()
        self.reader = CatalogThread(directory, "leitura", self)
        self.aggregates = CatalogThread(directory, "agregados", self)
        self.writer = CatalogThread(directory, "trabalho", self)
        self.threads = (self.reader, self.aggregates, self.writer)
        for thread in self.threads:
            thread.opened.connect(self._opened)
            thread.open_failed.connect(self.failed)
            thread.job_finished.connect(self._finished)
            thread.job_failed.connect(self._failed)
            thread.job_progress.connect(self._progress)

    def start(self):
        # O trabalhador aplica as migrações antes de a leitura começar.
        self.writer.start()

    @property
    def busy(self):
        return self._busy_job is not None

    def _opened(self):
        self._pending_open -= 1
        if self._pending_open == 2:
            self.reader.start()
            self.aggregates.start()
        elif self._pending_open == 0:
            self.ready.emit()

    def read(self, fn, *args, on_result, on_error=None, heavy=False, **kwargs):
        """Consulta somente leitura. ``heavy`` usa a conexão de agregados."""
        job_id = next(self._ids)
        self._callbacks[job_id] = (on_result, on_error, None)
        thread = self.aggregates if heavy else self.reader
        thread.submit(job_id, fn, args, kwargs, False)
        return job_id

    def run(self, fn, *args, on_result, on_error=None, on_progress=None, **kwargs):
        """Tarefa de trabalho. Só uma por vez, para serializar as gravações."""
        if self.busy:
            raise RuntimeError("Já existe uma tarefa em andamento.")
        job_id = next(self._ids)
        self._busy_job = job_id
        self.stop_event.clear()
        self._callbacks[job_id] = (on_result, on_error, on_progress)
        self.writer.submit(job_id, fn, args, kwargs, on_progress is not None)
        self.busy_changed.emit(True)
        return job_id

    def request_stop(self):
        self.stop_event.set()

    def _release(self, job_id):
        callbacks = self._callbacks.pop(job_id, (None, None, None))
        if job_id == self._busy_job:
            self._busy_job = None
            self.busy_changed.emit(False)
        return callbacks

    def _finished(self, job_id, result):
        on_result, _, _ = self._release(job_id)
        if on_result is not None:
            on_result(result)

    def _failed(self, job_id, message):
        _, on_error, _ = self._release(job_id)
        if on_error is not None:
            on_error(message)

    def _progress(self, job_id, value):
        callbacks = self._callbacks.get(job_id)
        if callbacks and callbacks[2] is not None:
            callbacks[2](value)

    def close(self, timeout_ms=30000):
        """Pede a parada da tarefa atual e encerra as duas conexões."""
        self.stop_event.set()
        for thread in self.threads:
            if thread.isRunning():
                thread.stop()
        finished = True
        for thread in self.threads:
            if thread.isRunning():
                finished = thread.wait(timeout_ms) and finished
        return finished
