"""Execução e conferência pela interface (etapa 9, incremento 7).

Árvores fictícias em ``tmp_path``. As exclusões usam a Lixeira real do usuário,
e o fixture ``bin_entries`` de ``test_deletions`` apaga ao final as entradas
criadas, conferindo antes que o índice aponta para ``tmp_path``.
"""

import threading

import pytest
from test_deletions import _prepare as _prepare_with_deletions
from test_deletions import bin_entries  # noqa: F401 - fixture automático
from test_execution import _prepare, _tree, no_drive_client  # noqa: F401
from test_interface import StubDialogs, _idle, _window

from reorganizator.catalog import open_catalog
from reorganizator.ui import jobs


class ExecutionDialogs(StubDialogs):
    def __init__(self, **answers):
        super().__init__(**answers)
        self.choices = []
        self.directories = list(answers.pop("directories", ()))

    def note(self, title, prompt):
        return self.answers.get("note")

    def choose(self, title, prompt, choices, accept="OK"):
        self.choices.append([value for _, value in choices])
        return self.answers.get("choice")

    def open_directory(self, title):
        return self.directories.pop(0) if self.directories else None


def _batches(qtbot, page, count, state=None):
    qtbot.waitUntil(
        lambda: (
            len(page.batches) == count
            and (state is None or page.batches[-1]["estado"] == state)
        ),
        timeout=20000,
    )
    return page.batches[-1]


def test_interface_approves_deletions_executes_checks_and_reverses(qtbot, tmp_path):
    with open_catalog(tmp_path / "catalogo") as db:
        source, plan_id = _prepare_with_deletions(db, tmp_path)
    before = _tree(source)
    dialogs = ExecutionDialogs()
    window = _window(qtbot, tmp_path, dialogs)
    qtbot.waitUntil(lambda: window.context.plan == plan_id, timeout=10000)
    page = window.execution
    assert (
        "Só a aba Execução escreve"
        in window.findChild(type(window.status_label), "notice").text()
    )

    # Exclusões: sugestão e aprovação separada, com a lista e o volume.
    page.suggest()
    _idle(qtbot, window)
    model = page.deletions
    qtbot.waitUntil(
        lambda: model.complete and not model.loading and model.rowCount() > 0,
        timeout=10000,
    )
    assert "rascunho.tmp" in "\n".join(row["caminho"] for row in model.rows())
    page.approve_all_deletions()
    qtbot.waitUntil(lambda: bool(dialogs.confirmations), timeout=10000)
    assert "Para a Lixeira" in dialogs.confirmations[-1]
    _idle(qtbot, window)
    qtbot.waitUntil(
        lambda: (
            model.complete
            and not model.loading
            and any(row["decisao"] == "aprovada" for row in model.rows())
        ),
        timeout=10000,
    )
    assert _tree(source) == before

    # Prévia com código e execução do lote.
    page.run_button.click()
    qtbot.waitUntil(lambda: len(dialogs.confirmations) >= 2, timeout=10000)
    message = dialogs.confirmations[-1]
    assert "Código de confirmação do lote" in message
    assert "Mover arquivo" in message and "Para a Lixeira" in message
    _idle(qtbot, window)
    batch = _batches(qtbot, page, 1, "concluida")
    assert not dialogs.errors, dialogs.errors
    assert batch["itens"]["concluida"] > 0
    assert not (source / "00041 - ALFA" / "FISCAL" / "rascunho.tmp").exists()
    assert _tree(source) != before
    page.table.selectRow(0)
    qtbot.waitUntil(lambda: "Journal:" in page.details.toPlainText(), timeout=10000)
    assert page.batch_buttons["reverter"].isEnabled()
    assert page.batch_buttons["conferir"].isEnabled()
    assert not page.batch_buttons["retomar"].isEnabled()
    assert not page.batch_buttons["sincronizacao"].isEnabled()

    # Conferência do lote: aparece na aba Conferência.
    page.batch_buttons["conferir"].click()
    _idle(qtbot, window)
    qtbot.waitUntil(lambda: len(window.checks.checks) == 1, timeout=20000)
    assert "Conferência" in dialogs.infos[-1]
    checks = window.checks
    qtbot.waitUntil(lambda: checks.selected_check() is not None, timeout=10000)
    assert checks.checks[0]["modo"] == "lote"
    assert checks.checks[0]["problemas"] == 0, dialogs.infos[-1]

    # Reversão com prévia e código: a árvore volta ao estado anterior.
    page.table.selectRow(0)
    page.batch_buttons["reverter"].click()
    qtbot.waitUntil(
        lambda: "Código de confirmação da reversão" in dialogs.confirmations[-1],
        timeout=10000,
    )
    assert "Restaurar da Lixeira" in dialogs.confirmations[-1]
    _idle(qtbot, window)
    qtbot.waitUntil(
        lambda: page.batches and page.batches[0]["revertidas"] > 0, timeout=20000
    )
    assert not dialogs.errors, dialogs.errors
    assert _tree(source) == before


@pytest.mark.parametrize("action", ["pausar", "cancelar"])
def test_interface_pauses_or_cancels_between_operations(
    qtbot, tmp_path, monkeypatch, action
):
    with open_catalog(tmp_path / "catalogo") as db:
        source, plan_id, _ = _prepare(db, tmp_path)
    before = _tree(source)

    # Segura o lote antes do segundo item, para o clique acontecer durante ele.
    reached, gate = threading.Event(), threading.Event()
    original = jobs._control

    def gated(stop_event, cancel_event, report):
        inner = original(stop_event, cancel_event, report)
        calls = []

        def control():
            calls.append(None)
            if len(calls) == 2:
                reached.set()
                gate.wait(20)
            return inner()

        return control

    monkeypatch.setattr(jobs, "_control", gated)
    dialogs = ExecutionDialogs()
    window = _window(qtbot, tmp_path, dialogs)
    qtbot.waitUntil(lambda: window.context.plan == plan_id, timeout=10000)
    page = window.execution
    assert not page.pause_button.isEnabled()

    page.run_button.click()
    qtbot.waitUntil(reached.is_set, timeout=20000)
    assert page.running
    assert page.pause_button.isEnabled() and page.stop_button.isEnabled()
    assert not page.run_button.isEnabled()
    (page.pause_button if action == "pausar" else page.stop_button).click()
    gate.set()
    _idle(qtbot, window)
    state = "pausada" if action == "pausar" else "cancelada"
    batch = _batches(qtbot, page, 1, state)
    assert not page.pause_button.isEnabled()
    # Só o primeiro item (a pasta mais rasa) foi executado.
    assert batch["itens"]["concluida"] == 1
    assert dialogs.errors == []

    page.table.selectRow(0)
    if action == "cancelar":
        assert batch["itens"]["cancelada"] > 0
        assert not page.batch_buttons["retomar"].isEnabled()
        assert page.batch_buttons["reverter"].isEnabled()
        page.batch_buttons["reverter"].click()
        _idle(qtbot, window)
        qtbot.waitUntil(lambda: page.batches[0]["revertidas"] == 1, timeout=20000)
        assert _tree(source) == before
        return

    assert page.batch_buttons["retomar"].isEnabled()
    assert page.batch_buttons["cancelar"].isEnabled()
    page.batch_buttons["retomar"].click()
    _idle(qtbot, window)
    batch = _batches(qtbot, page, 1, "concluida")
    assert batch["itens"]["pendente"] == 0
    assert batch["itens"]["concluida"] == sum(batch["por_tipo"].values())
    assert _tree(source) != before


def test_interface_checks_two_folders_filters_and_exports(qtbot, tmp_path):
    source = tmp_path / "origem"
    destination = tmp_path / "copia"
    for folder in (source, destination):
        (folder / "docs").mkdir(parents=True)
    (source / "docs" / "igual.txt").write_bytes(b"mesmo conteudo")
    (destination / "docs" / "igual.txt").write_bytes(b"mesmo conteudo")
    (source / "docs" / "diferente.txt").write_bytes(b"versao A")
    (destination / "docs" / "diferente.txt").write_bytes(b"versao B longa")
    (source / "faltou.txt").write_bytes(b"so na origem")
    (destination / "extra.txt").write_bytes(b"so no destino")
    before = (_tree(source), _tree(destination))

    dialogs = ExecutionDialogs(directories=[source, destination], export=("csv", None))
    window = _window(qtbot, tmp_path, dialogs)
    page = window.checks
    assert not page.export_button.isEnabled()
    page.folders_button.click()
    _idle(qtbot, window)
    qtbot.waitUntil(lambda: page.selected_check() is not None, timeout=20000)
    assert not dialogs.errors, dialogs.errors
    assert "Presente igual: 1" in dialogs.infos[-1]
    assert "Ausente no destino: 1" in dialogs.infos[-1]
    assert page.checks[0]["problemas"] == 2

    model = page.items
    qtbot.waitUntil(lambda: model.complete and model.rowCount() == 4, timeout=10000)
    page.result.setCurrentIndex(page.result.findData("so_no_destino"))
    qtbot.waitUntil(
        lambda: model.complete and not model.loading and model.rowCount() == 1,
        timeout=10000,
    )
    assert model.row(0)["destino"] == "extra.txt"

    assert page.export_button.isEnabled()
    page.export_button.click()
    _idle(qtbot, window)
    qtbot.waitUntil(lambda: "CSV" in dialogs.infos[-1], timeout=10000)
    exported = list((tmp_path / "catalogo" / "exportacoes").glob("conferencia-*.csv"))
    assert len(exported) == 1
    assert (_tree(source), _tree(destination)) == before
