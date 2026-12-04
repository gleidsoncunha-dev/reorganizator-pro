import time
from statistics import quantiles

import pytest
from test_classification import _register
from test_simulation import _snapshot

from reorganizator import browse, inventory
from reorganizator.catalog import open_catalog
from reorganizator.classification.config import load_revision
from reorganizator.classification.service import classify_inventory
from reorganizator.inventory import resume_scan, start_scan
from reorganizator.planning import simulation
from reorganizator.reports import inventory_report

_FILES = {
    "00041 - ALFA/FISCAL/01-2026 - DAS - PAGO.PDF": b"aaaa",
    "00041 - ALFA/FISCAL/02-2026 - DAS.pdf": b"bb",
    "00041 - ALFA/FISCAL/03-2026 - DAS.pdf": b"c",
    "00042 - BETA/FISCAL/04-2026 - DAS.pdf": b"dddd",
    "00042 - BETA/Notas 100%_ok.txt": b"x",
}


def _tree(root, entries):
    for path, body in entries.items():
        item = root / path
        item.parent.mkdir(parents=True, exist_ok=True)
        item.write_bytes(body)


def _prepared(tmp_path):
    source = tmp_path / "origem"
    source.mkdir()
    _tree(source, _FILES)
    with open_catalog(tmp_path / "catalogo") as db:
        run_id = start_scan(db, source)
        resume_scan(db, run_id)
        revision = load_revision(register_path=_register(tmp_path, run_id))
        classification_id = classify_inventory(db, run_id, revision)["classificacao_id"]
        plan_id = simulation.create_plan(db, classification_id)["plano_id"]
    return source, run_id, classification_id, plan_id


def _all_children(fetch, **kwargs):
    items, cursor = [], None
    while True:
        page = fetch(**kwargs, **({} if cursor is None else {"after": cursor}))
        items.extend(page["itens"])
        cursor = page["proximo_cursor"]
        if cursor is None:
            return items


def test_browse_pages_trees_filters_and_history(tmp_path):
    _, run_id, classification_id, plan_id = _prepared(tmp_path)
    with open_catalog(tmp_path / "catalogo") as db:
        overview = browse.catalog_overview(db)
        assert [row["id"] for row in overview["planos"]] == [plan_id]

        # Árvore atual em páginas de um item, ordenada por nome.
        roots = _all_children(
            lambda **kw: browse.tree_children(db, run_id, "", limit=1, **kw)
        )
        assert [item["nome"] for item in roots] == ["00041 - ALFA", "00042 - BETA"]
        assert all(item["tem_filhos"] for item in roots)
        fiscal = browse.tree_children(
            db, run_id, "00041 - ALFA/FISCAL", classification_id=classification_id
        )["itens"]
        assert len(fiscal) == 3
        assert fiscal[0]["destino"].endswith("2026-01 - DAS - PAGO.PDF")

        # Árvore proposta pelo plano: busca por saltos no índice de destinos.
        top = browse.proposed_children(db, plan_id=plan_id)
        assert [(item["nome"], item["pasta"]) for item in top["itens"]] == [
            ("01 - CLIENTES", True)
        ]
        leaves = []
        pending = [top["itens"][0]["caminho"]]
        while pending:
            prefix = pending.pop()
            for item in _all_children(
                lambda prefix=prefix, **kw: browse.proposed_children(
                    db, plan_id=plan_id, prefix=prefix, limit=1, **kw
                )
            ):
                if item["pasta"]:
                    pending.append(item["caminho"])
                else:
                    leaves.append(item)
        operations = browse.operations(db, plan_id)["itens"]
        assert sorted(leaf["operacao"] for leaf in leaves) == sorted(
            row["operacao"] for row in operations
        )
        assert {leaf["decisao"] for leaf in leaves} == {"pendente"}
        by_classification = browse.proposed_children(
            db, classification_id=classification_id
        )
        assert by_classification["itens"][0]["nome"] == "01 - CLIENTES"

        # Destinos iguais aparecem como duas folhas, sem esconder a colisão.
        first, second = operations[0], operations[1]
        simulation.adjust(
            db, plan_id, second["operacao"], first["destino"], operator="teste"
        )
        parent, _, name = first["destino"].rpartition("/")
        same = [
            item
            for item in browse.proposed_children(db, plan_id=plan_id, prefix=parent)[
                "itens"
            ]
            if item["nome"] == name
        ]
        assert sorted(item["operacao"] for item in same) == sorted(
            (first["operacao"], second["operacao"])
        )
        history = browse.operation_history(db, plan_id, second["operacao"])
        assert [entry["acao"] for entry in history] == ["ajustar"]
        assert history[0]["operador"] == "teste"

        # Busca trata % e _ como texto.
        found = browse.search_items(db, run_id, "100%_")["itens"]
        assert [item["nome"] for item in found] == ["Notas 100%_ok.txt"]
        assert browse.search_items(db, run_id, "%")["itens"] == found

        options = browse.filter_options(db, classification_id)
        assert [client["codigo"] for client in options["clientes"]] == [
            "00041",
            "00042",
        ]
        beta = browse.suggestions(db, classification_id, client="beta")["itens"]
        assert beta and {item["codigo_cliente"] for item in beta} == {"00042"}
        texts = browse.suggestions(db, classification_id, text="PAGO")["itens"]
        assert [item["origem"] for item in texts] == [
            "00041 - ALFA/FISCAL/01-2026 - DAS - PAGO.PDF"
        ]
        page = browse.suggestions(db, classification_id, limit=2)
        assert len(page["itens"]) == 2 and page["proximo_cursor"]

        board = browse.dashboard(db, run_id, classification_id, plan_id)
        assert board["profundidade_maxima"] == 3
        assert board["plano"]["operacoes"]["total"] == len(operations)
        with pytest.raises(ValueError):
            browse.dashboard(db, run_id + 1, classification_id)
        with pytest.raises(ValueError):
            browse.tree_children(db, run_id, "", limit=501)


def test_rules_summary_shows_changes_before_activation(tmp_path):
    from reorganizator.ui import jobs

    summary = jobs.rules_summary(None)
    assert summary["alteracoes"]["mesma_revisao"] is True
    register = tmp_path / "cadastro.yaml"
    register.write_text(
        "clientes:\n  - {id: alfa, codigo: '00041', tipo: PJ, nome: ALFA, status: ativo}\n",
        encoding="utf-8",
    )
    changed = jobs.rules_summary(None, register=register)
    assert changed["clientes"] == 1
    assert changed["alteracoes"]["mesma_revisao"] is False
    register.write_text("clientes: [", encoding="utf-8")
    with pytest.raises(ValueError, match="YAML inválido"):
        jobs.rules_summary(None, register=register)


def test_scan_pause_rolls_back_the_open_folder_and_resumes(tmp_path):
    source = tmp_path / "origem"
    source.mkdir()
    _tree(
        source, {f"pasta {n}/arquivo {m}.txt": b"x" for n in range(3) for m in range(4)}
    )
    calls = 0

    def stop_on_fifth_check():
        nonlocal calls
        calls += 1
        return calls == 5

    with open_catalog(tmp_path / "catalogo") as db:
        run_id = start_scan(db, source)
        assert resume_scan(db, run_id, should_stop=stop_on_fifth_check) == "pausada"
        report = inventory_report(db, run_id)
        assert report["estado"] == "em_andamento"
        # A raiz terminou; a primeira subpasta foi revertida e voltou para a fila.
        assert report["itens"] == {"diretorio": 3}
        assert report["diretorios_pendentes"] == 3
        assert resume_scan(db, run_id, should_stop=lambda: True) == "pausada"
        assert resume_scan(db, run_id) is None
        report = inventory_report(db, run_id)
    assert report["estado"] == "completo"
    assert report["itens"] == {"arquivo": 12, "diretorio": 3}


class StubDialogs:
    def __init__(self, **answers):
        self.answers = answers
        self.errors = []
        self.infos = []
        self.confirmations = []

    def error(self, title, message):
        self.errors.append(message)

    def info(self, title, message):
        self.infos.append(message)

    def confirm(self, title, message, accept="Confirmar"):
        self.confirmations.append(message)
        return self.answers.get("confirm", True)

    def open_file(self, title, pattern):
        return self.answers.get("file")

    def open_directory(self, title):
        return self.answers.get("directory")

    def save_file(self, title, pattern, suggestion=""):
        return None

    def text(self, title, prompt, default=""):
        return self.answers.get("text")

    def simulation_options(self):
        return {
            "states": ("alta", "conferencia"),
            "kinds": ("arquivo",),
            "destination": None,
        }

    def hash_limits(self):
        return 1024 * 1024, 10

    def export_options(self):
        return self.answers.get("export", ("csv", None))


def _window(qtbot, tmp_path, dialogs):
    from reorganizator.ui import style
    from reorganizator.ui.window import MainWindow

    style.apply(qtbot_app())
    window = MainWindow(tmp_path / "catalogo", dialogs=dialogs)
    qtbot.addWidget(window)
    qtbot.waitUntil(lambda: window.overview is not None, timeout=20000)
    return window


def qtbot_app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance()


def _idle(qtbot, window, timeout=30000):
    qtbot.waitUntil(lambda: not window.catalog.busy, timeout=timeout)
    # Aguarda a leitura do resumo disparada ao fim da tarefa.
    qtbot.wait(50)
    qtbot.waitUntil(lambda: window.overview is not None, timeout=timeout)


def test_dashboard_compares_two_scans_of_the_selected_source(qtbot, tmp_path):
    class ComparisonDialogs(StubDialogs):
        def choose_comparison_base(self, choices):
            self.choices = choices
            return choices[0][1]

    root = tmp_path / "origem"
    other_root = tmp_path / "outra-origem"
    root.mkdir()
    other_root.mkdir()
    (root / "antigo.txt").write_bytes(b"antigo")
    with open_catalog(tmp_path / "catalogo") as db:
        base = start_scan(db, root)
        resume_scan(db, base)
        unrelated = start_scan(db, other_root)
        resume_scan(db, unrelated)

    (root / "antigo.txt").unlink()
    (root / "novo.txt").write_bytes(b"novo")
    dialogs = ComparisonDialogs(directory=root)
    window = _window(qtbot, tmp_path, dialogs)
    button = window.dashboard.compare_button
    assert not button.isEnabled()
    window.scan()
    _idle(qtbot, window)
    qtbot.waitUntil(button.isEnabled, timeout=10000)
    button.click()
    qtbot.waitUntil(lambda: bool(dialogs.infos), timeout=10000)
    assert [run_id for _, run_id in dialogs.choices] == [base]
    assert "Novos caminhos confirmados: 1" in dialogs.infos[-1]
    assert "Ausências confirmadas: 1" in dialogs.infos[-1]
    assert not dialogs.errors


def test_interface_runs_the_complete_flow_until_export(qtbot, tmp_path):
    source = tmp_path / "origem"
    source.mkdir()
    _tree(source, _FILES)
    before = _snapshot(source)
    dialogs = StubDialogs(directory=source)
    window = _window(qtbot, tmp_path, dialogs)
    assert (
        "somente leitura"
        in window.findChild(type(window.status_label), "notice").text()
    )

    window.scan()
    _idle(qtbot, window)
    qtbot.waitUntil(lambda: window.context.inventory is not None, timeout=10000)
    assert not dialogs.errors
    qtbot.waitUntil(
        lambda: window.dashboard.inventory.values["arquivos"].text() == "5",
        timeout=10000,
    )

    # A árvore atual carrega sob demanda.
    model = window.explorer.current_model
    qtbot.waitUntil(lambda: model.rowCount() == 2, timeout=10000)

    register = _register(tmp_path, window.context.inventory)
    window.register = register
    window.classify()
    _idle(qtbot, window)
    qtbot.waitUntil(lambda: window.context.classification is not None, timeout=10000)
    table = window.classification_page.model
    qtbot.waitUntil(lambda: table.rowCount() > 0 and not table.loading, timeout=10000)
    window.classification_page.combos["client"].setCurrentIndex(
        window.classification_page.combos["client"].findData("beta")
    )
    window.classification_page.apply()
    qtbot.waitUntil(lambda: table.complete and not table.loading, timeout=10000)
    assert {row["codigo_cliente"] for row in table.rows()} == {"00042"}

    window.simulate()
    _idle(qtbot, window)
    qtbot.waitUntil(lambda: window.context.plan is not None, timeout=10000)
    proposed = window.explorer.proposed_model
    qtbot.waitUntil(lambda: proposed.rowCount() == 1, timeout=10000)
    assert proposed.node(proposed.index(0, 0)).data["nome"] == "01 - CLIENTES"

    operations = window.operations.model
    qtbot.waitUntil(
        lambda: operations.rowCount() > 0 and operations.complete, timeout=10000
    )
    total = operations.rowCount()

    # Aprovar todas passa pela prévia e pela confirmação com o código do plano.
    window.operations.approve_all()
    _idle(qtbot, window)
    qtbot.waitUntil(lambda: len(dialogs.confirmations) >= 2, timeout=10000)
    assert "Revisão do plano" in dialogs.confirmations[-1]
    _idle(qtbot, window)
    qtbot.waitUntil(
        lambda: (
            operations.complete
            and operations.rowCount() == total
            and {row["decisao"] for row in operations.rows()} == {"aprovada"}
        ),
        timeout=10000,
    )

    # Ajuste e rejeição pela seleção da tabela.
    view = window.operations.view
    view.selectRow(0)
    dialogs.answers["text"] = "REVISAO/ajustado.pdf"
    window.operations.adjust()
    _idle(qtbot, window)
    qtbot.waitUntil(
        lambda: (
            operations.complete
            and operations.rowCount() == total
            and operations.row(0)["ajustado"]
        ),
        timeout=10000,
    )
    assert operations.row(0)["decisao"] == "revalidacao_pendente"

    window.operations.export()
    _idle(qtbot, window)
    qtbot.waitUntil(lambda: bool(dialogs.infos), timeout=10000)
    assert not dialogs.errors, dialogs.errors
    exported = list((tmp_path / "catalogo" / "exportacoes").glob("plano-*.csv"))
    assert len(exported) == 1
    assert _snapshot(source) == before
    assert not (source / "01 - CLIENTES").exists()
    assert not (source / "REVISAO").exists()


def test_reads_answer_during_scan_and_pause_is_prompt(qtbot, tmp_path, monkeypatch):
    """UI-01 em massa fictícia reduzida: leitura paginada durante a varredura."""
    source = tmp_path / "origem"
    source.mkdir()
    _tree(source, {f"p{n:03}/a{m}.txt": b"x" for n in range(60) for m in range(20)})
    original = inventory._entry_kind

    def slow_entry_kind(*args):
        time.sleep(0.002)  # Simula a latência do provedor por entrada.
        return original(*args)

    monkeypatch.setattr(inventory, "_entry_kind", slow_entry_kind)
    dialogs = StubDialogs(directory=source)
    window = _window(qtbot, tmp_path, dialogs)
    window.scan()
    qtbot.waitUntil(lambda: window.context.inventory is not None, timeout=10000)
    run_id = window.context.inventory

    latencies = []
    while window.catalog.busy and len(latencies) < 40:
        started = time.perf_counter()
        answers = []
        window.catalog.read(browse.tree_children, run_id, "", on_result=answers.append)
        qtbot.waitUntil(lambda answers=answers: bool(answers), timeout=5000)
        latencies.append(time.perf_counter() - started)
        qtbot.wait(20)
    assert window.catalog.busy, "A varredura terminou antes das medições."
    assert len(latencies) >= 10
    assert quantiles(latencies, n=20)[-1] < 0.5

    requested = time.perf_counter()
    window.pause()
    qtbot.waitUntil(lambda: not window.catalog.busy, timeout=5000)
    assert time.perf_counter() - requested < 1.0
    assert not dialogs.errors
    qtbot.waitUntil(lambda: window.dashboard.resume_button.isEnabled(), timeout=5000)
    report = window.dashboard.data["inventario"]
    assert report["estado"] == "em_andamento"


def _gated_task(gate):
    def task(_db):
        if not gate.wait(10):
            raise TimeoutError("A tarefa de teste não foi liberada.")
        return "ok"

    return task


@pytest.mark.parametrize("user_moves_focus", (False, True))
def test_focus_returns_to_the_action_after_its_task(qtbot, tmp_path, user_moves_focus):
    import threading

    _prepared(tmp_path)
    window = _window(qtbot, tmp_path, StubDialogs())
    window.show()
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow, timeout=5000)
    origin = window.dashboard.import_button
    origin.setFocus()
    qtbot.waitUntil(origin.hasFocus, timeout=1000)

    gate = threading.Event()
    results = []
    assert window.run_task(
        "Tarefa de teste", _gated_task(gate), on_result=results.append
    )
    # A ação fica desativada durante a tarefa e o Qt leva o foco adiante.
    assert not origin.isEnabled()
    assert not origin.hasFocus()
    moved_to = None
    if user_moves_focus:
        moved_to = next(
            widget
            for widget in (window.tabs.tabBar(), window.inventory_combo)
            if not widget.hasFocus()
        )
        moved_to.setFocus()
        qtbot.waitUntil(moved_to.hasFocus, timeout=1000)
    gate.set()
    _idle(qtbot, window)
    qtbot.waitUntil(lambda: results == ["ok"], timeout=5000)

    if user_moves_focus:
        assert moved_to.hasFocus()
    else:
        qtbot.waitUntil(origin.hasFocus, timeout=2000)
    assert window._focus_return is None


def test_keyboard_reaches_all_pages_and_focuses_the_context_selectors(qtbot, tmp_path):
    from PySide6.QtCore import Qt

    _prepared(tmp_path)
    window = _window(qtbot, tmp_path, StubDialogs())
    window.show()
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow, timeout=5000)

    from PySide6.QtWidgets import QAbstractScrollArea

    named = [
        area
        for area in window.findChildren(QAbstractScrollArea)
        if area.accessibleName()
    ]
    assert len(named) >= 5
    assert all(
        area.viewport().accessibleName() == area.accessibleName() for area in named
    )

    selectors = (
        (Qt.Key.Key_I, window.inventory_combo, "Inventário"),
        (Qt.Key.Key_L, window.classification_combo, "Classificação"),
        (Qt.Key.Key_P, window.plan_combo, "Plano"),
    )
    for index in (1, 2, 3, 4, 0):
        key = Qt.Key(int(Qt.Key.Key_1) + index)
        qtbot.keyClick(window, key, modifier=Qt.KeyboardModifier.ControlModifier)
        qtbot.waitUntil(
            lambda index=index: window.tabs.currentIndex() == index, timeout=3000
        )
        area = window.tabs.currentWidget()
        name = f"Conteúdo de {window.tabs.tabText(index)}"
        assert area.accessibleName() == name
        assert area.viewport().accessibleName() == name
        for key, selector, label in selectors:
            assert selector.isEnabled()
            window.tabs.tabBar().setFocus()
            qtbot.keyClick(window, key, modifier=Qt.KeyboardModifier.AltModifier)
            qtbot.waitUntil(selector.hasFocus, timeout=1000)
            assert selector.accessibleName() == label
            assert selector.toolTip() == selector.currentText()

    window.plan_combo.setCurrentIndex(0)
    assert window.plan_combo.toolTip() == window.plan_combo.currentText()


def test_window_fits_high_dpi_workspace_and_scrolls_dashboard_by_keyboard(
    qtbot, tmp_path
):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QScrollArea

    window = _window(qtbot, tmp_path, StubDialogs())
    window.show()
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow, timeout=5000)
    # Área lógica aproximada de uma tela Full HD a 200%, após a moldura.
    window.resize(940, 490)
    assert (window.width(), window.height()) == (940, 490)

    for index in range(window.tabs.count()):
        window.tabs.setCurrentIndex(index)
        area = window.tabs.currentWidget()
        assert isinstance(area, QScrollArea) and area.widget() is not None

    window.tabs.setCurrentIndex(0)
    area = window.tabs.currentWidget()
    bar = area.verticalScrollBar()
    qtbot.waitUntil(lambda: bar.maximum() > 0, timeout=2000)
    window.tabs.tabBar().setFocus()
    normal = area.grab().toImage()
    area.setFocus()
    assert area.hasFocus() and area.grab().toImage() != normal
    qtbot.keyClick(area, Qt.Key.Key_PageDown)
    qtbot.waitUntil(lambda: bar.value() > 0, timeout=2000)


def test_settings_register_authorize_and_revoke_a_root(qtbot, tmp_path, monkeypatch):
    from reorganizator import roots

    monkeypatch.setattr(roots, "drive_mirrors", lambda config_directory=None: [])

    class RootDialogs(StubDialogs):
        def recovery(self, root):
            self.recovery_root = root
            return "outro", "Cópia em disco externo"

        def synchronization(self, path):
            return None

    source = tmp_path / "origem"
    source.mkdir()
    (source / "nota.txt").write_bytes(b"x")
    dialogs = RootDialogs(directory=source)
    window = _window(qtbot, tmp_path, dialogs)
    page = window.settings

    window.scan()
    qtbot.waitUntil(lambda: bool(dialogs.confirmations), timeout=10000)
    assert "Perfil: NTFS local" in dialogs.confirmations[0]
    _idle(qtbot, window)
    qtbot.waitUntil(lambda: len(page.root_rows) == 1, timeout=10000)
    assert page.root_rows[0]["execucao"] == "nao_autorizada"

    page.roots.selectRow(0)
    assert page.root_buttons["autorizar"].isEnabled()
    assert not page.root_buttons["revogar"].isEnabled()
    page.root_buttons["autorizar"].click()
    qtbot.waitUntil(
        lambda: page.root_rows and page.root_rows[0]["execucao"] == "autorizada",
        timeout=10000,
    )
    assert dialogs.recovery_root["caminho"] == str(source)
    assert "Cópia em disco externo" in page.root_details.text()
    assert not page.root_buttons["autorizar"].isEnabled()

    page.root_buttons["revogar"].click()
    qtbot.waitUntil(lambda: page.root_rows[0]["execucao"] == "revogada", timeout=10000)
    assert not dialogs.errors
    assert sorted(path.name for path in source.iterdir()) == ["nota.txt"]
