"""Janela principal: contexto de trabalho, tarefas e páginas."""

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractScrollArea,
    QApplication,
    QComboBox,
    QHBoxLayout,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .. import __version__, browse
from ..reconciliation import COMPARISON_LABELS, compare_scans, comparison_bases
from . import jobs, text
from .dialogs import Dialogs
from .execution_pages import ExecutionPage, TransferCheckPage
from .icons import ASSETS, icon
from .navigation import ContextSelector, Navigation
from .overview import label, origin
from .pages import (
    ClassificationPage,
    DashboardPage,
    ExplorerPage,
    OperationsPage,
    SettingsPage,
)
from .tasks import Catalog

LATEST = "mais_recente"

NOTICE = (
    "Inventário, classificação, simulação e conferência são somente leitura. Só a "
    "aba Execução escreve no disco: em raízes autorizadas, com o plano aprovado, "
    "a prévia e o código de confirmação do lote. Nada é apagado em definitivo."
)


@dataclass(frozen=True)
class Context:
    inventory: int | None = None
    classification: int | None = None
    plan: int | None = None


class MainWindow(QMainWindow):
    def __init__(self, directory, dialogs=None):
        super().__init__()
        self.setWindowTitle(f"Reorganizator Pro | Versão {__version__}")
        self.setWindowIcon(QIcon(str(ASSETS / "logo.svg")))
        self.dialogs = dialogs or Dialogs(self)
        self.catalog = None
        self.directory = None
        self.overview = None
        self.context = Context()
        self.rules = None
        self.register = None
        self.duplicate_totals = {}
        self._prefer = {}
        self._scanning = False
        self._announced_scan = None
        self._closing = False
        self._focus_return = None

        self.dashboard = DashboardPage(self)
        self.explorer = ExplorerPage(self)
        self.classification_page = ClassificationPage(self)
        self.operations = OperationsPage(self)
        self.execution = ExecutionPage(self)
        self.checks = TransferCheckPage(self)
        self.settings = SettingsPage(self)
        self.tabs = Navigation(
            (
                (self.dashboard, "Visão geral", "home", 1),
                (self.dashboard.details, "Inventário", "scan", 8),
                (self.explorer, "Explorador", "folder", 2),
                (self.classification_page, "Classificação", "tag", 3),
                (self.dashboard.duplicate_page, "Duplicidades", "copy", 9),
                (self.operations, "Simulação", "plan", 4),
                (self.execution, "Execução", "play", 5),
                (self.checks, "Conferência", "check", 6),
                (self.settings, "Configurações", "gear", 7),
            )
        )
        central = QWidget()
        central.setObjectName("workspace")
        shell = QHBoxLayout(central)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        shell.addWidget(self.tabs.sidebar)
        layout = QVBoxLayout()
        layout.setContentsMargins(16, 17, 16, 8)
        layout.setSpacing(8)
        shell.addLayout(layout, 1)
        top = QHBoxLayout()
        top.setContentsMargins(10, 0, 10, 0)
        self.heading = label("", "heading")
        self.heading.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        top.addWidget(self.heading, 1)
        self.simulate_button = QPushButton("Simular plano")
        self.simulate_button.setObjectName("primary")
        self.simulate_button.setIcon(icon("play", "#ffffff"))
        self.simulate_button.clicked.connect(self.simulate)
        for button in (
            self.dashboard.import_button,
            self.dashboard.scan_button,
            self.simulate_button,
        ):
            top.addWidget(button)
        layout.addLayout(top)

        bar = QHBoxLayout()
        bar.setContentsMargins(10, 0, 10, 0)
        self.inventory_combo = ContextSelector()
        self.classification_combo = ContextSelector()
        self.plan_combo = ContextSelector()
        for shortcut, name, combo in (
            ("Alt+I", "Inventário", self.inventory_combo),
            ("Alt+L", "Classificação", self.classification_combo),
            ("Alt+P", "Plano", self.plan_combo),
        ):
            combo.setObjectName("context")
            combo.setAccessibleName(name)
            combo.currentTextChanged.connect(combo.setToolTip)
            combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            combo.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            QShortcut(QKeySequence(shortcut), self).activated.connect(combo.setFocus)
            bar.addWidget(combo, 4 if combo is self.inventory_combo else 3)
        self.inventory_combo.currentIndexChanged.connect(self._inventory_changed)
        self.classification_combo.currentIndexChanged.connect(
            self._classification_changed
        )
        self.plan_combo.currentIndexChanged.connect(self._plan_changed)
        refresh = QPushButton("Atualizar (F5)")
        refresh.setObjectName("link")
        refresh.clicked.connect(self.refresh)
        bar.addWidget(refresh)
        layout.addLayout(bar)
        self.scan_bar = QWidget()
        scan_layout = QHBoxLayout(self.scan_bar)
        scan_layout.setContentsMargins(10, 0, 10, 0)
        scan_layout.addWidget(self.dashboard.progress, 1)
        scan_layout.addWidget(self.dashboard.pause_button)
        scan_layout.addWidget(self.dashboard.resume_button)
        layout.addWidget(self.scan_bar)
        self.notice = label(NOTICE, "notice")
        self.notice.setWordWrap(True)
        layout.addWidget(self.notice)
        layout.addWidget(self.tabs, 1)
        self.setCentralWidget(central)
        # O Qt também marca o viewport como focado quando uma área rolável,
        # tabela ou caixa de texto recebe o foco. Sem nome, o leitor de tela
        # anunciaria apenas "grupo".
        for area in self.findChildren(QAbstractScrollArea):
            if area.accessibleName() and not area.viewport().accessibleName():
                area.viewport().setAccessibleName(area.accessibleName())

        self.mode = label("Somente leitura", "mode")
        self.mode.setToolTip(NOTICE)
        self.statusBar().addWidget(self.mode)
        self.status_label = label("Abrindo o catálogo…", "status")
        self.status_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.status_label.setContentsMargins(12, 0, 0, 0)
        self.statusBar().addPermanentWidget(label("Catálogo local", "subtle"))
        self.tabs.currentChanged.connect(self._page_changed)
        self._page_changed(0)
        self.status_label.setAccessibleName("Situação")
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setMaximumWidth(160)
        self.progress.setVisible(False)
        self.progress.setAccessibleName("Tarefa em andamento")
        self.statusBar().addWidget(self.status_label, 1)
        self.statusBar().addPermanentWidget(self.progress)

        for number in range(self.tabs.count()):
            shortcut = QShortcut(QKeySequence(f"Ctrl+{number + 1}"), self)
            shortcut.activated.connect(
                lambda number=number: self.tabs.setCurrentIndex(number)
            )
        QShortcut(QKeySequence(Qt.Key_F5), self).activated.connect(self.refresh)
        available = self.screen().availableGeometry()
        self.resize(
            min(1280, available.width() * 9 // 10),
            min(860, available.height() * 9 // 10),
        )
        self.open_catalog(directory)

    def _page_changed(self, index):
        self.heading.setText(self.tabs.tabText(index))
        page = self.tabs.currentWidget().widget()
        inventory = page in (self.dashboard, self.dashboard.details)
        self.dashboard.scan_button.setVisible(inventory)
        self.dashboard.import_button.setVisible(inventory)
        self.simulate_button.setVisible(
            page in (self.classification_page, self.operations)
        )
        execution = page is self.execution
        self.notice.setVisible(execution)
        self.mode.setText("Execução controlada" if execution else "Somente leitura")

    # Catálogo e contexto
    def open_catalog(self, directory):
        catalog = Catalog(directory, self)
        catalog.ready.connect(self._ready)
        catalog.failed.connect(self._catalog_failed)
        catalog.busy_changed.connect(self._busy_changed)
        self.catalog = catalog
        self.directory = directory
        self.overview = None
        self.duplicate_totals = {}
        self.context = Context()
        for page in (
            self.explorer,
            self.classification_page,
            self.operations,
            self.execution,
            self.checks,
        ):
            page.set_catalog(catalog)
        self.settings.set_catalog_path(directory)
        self.dashboard.home.recent.update_rows([])
        self.dashboard.set_context(self.context)
        self.dashboard.show_progress("")
        for combo in (self.inventory_combo, self.classification_combo, self.plan_combo):
            self._fill(combo, [], None, "—")
        self._update_actions()
        self.status("Abrindo o catálogo…")
        catalog.start()

    def choose_catalog(self):
        if self.catalog is not None and self.catalog.busy:
            self.dialogs.error("Catálogo", "Aguarde a tarefa em andamento.")
            return
        path = self.dialogs.open_directory("Pasta do catálogo")
        if path is None:
            return
        if self.catalog is not None:
            self.catalog.close()
            self.catalog.deleteLater()
        self.open_catalog(path)

    def _ready(self):
        self.status("Catálogo aberto.")
        self.refresh()

    def _catalog_failed(self, message):
        self.status("Catálogo indisponível.")
        self.dialogs.error("Catálogo", message)

    def refresh(self):
        if self.catalog is None:
            return
        self.catalog.read(
            browse.catalog_overview, on_result=self._overview, on_error=self.show_error
        )
        self.settings.load_roots()

    def _overview(self, overview):
        previous = self.context if self.overview is not None else Context(*[LATEST] * 3)
        self.overview = overview
        self.dashboard.home.recent.update_rows(overview["inventarios"])
        inventory = self._prefer.pop("inventory", previous.inventory)
        classification = self._prefer.pop("classification", previous.classification)
        plan = self._prefer.pop("plan", previous.plan)
        self._fill(
            self.inventory_combo,
            [
                (
                    (
                        f"#{row['id']} · {origin(row)} · {text.label(row['kind'])} · "
                        f"{text.label(row['status'])} · {row['source']}"
                    ),
                    row["id"],
                )
                for row in overview["inventarios"]
            ],
            inventory,
            "Nenhum inventário",
        )
        self._fill_classifications(classification)
        self._fill_plans(plan)
        self._apply_context(force=True)

    def _fill(self, combo, entries, selected, empty):
        combo.blockSignals(True)
        combo.clear()
        if not entries:
            combo.addItem(empty, None)
        else:
            if combo is not self.inventory_combo:
                combo.addItem(empty, None)
            for name, value in entries:
                combo.addItem(name, value)
            first = 0 if combo is self.inventory_combo else 1
            if selected is None:
                position = 0
            elif selected == LATEST:
                position = first
            else:
                position = combo.findData(selected)
                position = first if position < 0 else position
            combo.setCurrentIndex(position)
        combo.setEnabled(bool(entries))
        combo.blockSignals(False)
        combo.setToolTip(combo.currentText())

    def _fill_classifications(self, selected):
        inventory = self.inventory_combo.currentData()
        entries = [
            (
                (
                    f"Classificação #{row['id']} · revisão {row['revision'][:8]} · "
                    f"{text.local_time(row['created_at'])}"
                ),
                row["id"],
            )
            for row in (self.overview or {}).get("classificacoes", [])
            if row["inventory_id"] == inventory
        ]
        self._fill(self.classification_combo, entries, selected, "Sem classificação")

    def _fill_plans(self, selected):
        classification = self.classification_combo.currentData()
        entries = [
            (
                (
                    f"Plano #{row['id']} · revisão {row['plan_revision']} · "
                    f"{text.label(row['verification'])} · {text.local_time(row['created_at'])}"
                ),
                row["id"],
            )
            for row in (self.overview or {}).get("planos", [])
            if row["classification_id"] == classification
        ]
        self._fill(self.plan_combo, entries, selected, "Sem plano")

    def _inventory_changed(self):
        self._fill_classifications(LATEST)
        self._fill_plans(LATEST)
        self._apply_context()

    def _classification_changed(self):
        self._fill_plans(LATEST)
        self._apply_context()

    def _plan_changed(self):
        self._apply_context()

    def _apply_context(self, force=False):
        context = Context(
            self.inventory_combo.currentData(),
            self.classification_combo.currentData(),
            self.plan_combo.currentData(),
        )
        changed = context != self.context
        self.context = context
        self._update_actions()
        if changed or force:
            # Uma atualização completa (F5 ou fim de tarefa) recarrega todas as
            # páginas, porque o catálogo pode ter recebido dados novos.
            for page in (
                self.dashboard,
                self.explorer,
                self.classification_page,
                self.operations,
                self.execution,
                self.checks,
            ):
                page.set_context(context)

    @property
    def scan_pending(self):
        return any(
            row["kind"] == "varredura" and row["status"] == "em_andamento"
            for row in (self.overview or {}).get("inventarios", [])
        )

    def _update_actions(self):
        busy = self.catalog is None or self.catalog.busy or self.overview is None
        self.dashboard.update_actions(
            busy, self.context, self.scan_pending, self._scanning
        )
        self.simulate_button.setEnabled(self.dashboard.simulate_button.isEnabled())
        self.scan_bar.setVisible(self._scanning or self.scan_pending)
        self.dashboard.pause_button.setVisible(self._scanning)
        self.dashboard.resume_button.setVisible(
            not self._scanning and self.scan_pending
        )
        self.operations.update_actions(busy, self.context)
        self.execution.update_actions(busy, self.context)
        self.checks.update_actions(busy, self.context)
        self.classification_page.update_actions(busy, self.context)
        self.settings.update_actions(self.catalog is not None and self.catalog.busy)
        self._return_focus()

    def _return_focus(self):
        """Devolve o foco ao controle que iniciou a tarefa.

        Durante a tarefa o controle fica desativado e o Qt leva o foco adiante.
        No fim, o leitor de tela deve retomar do mesmo ponto. Se o usuário foi
        para outro controle enquanto esperava, o foco fica onde ele escolheu.
        """
        if self._focus_return is None or self.catalog is None or self.catalog.busy:
            return
        if QApplication.activeModalWidget() is not None:
            return
        origin, fallback = self._focus_return
        try:
            current = QApplication.focusWidget()
            if current is origin or current not in (fallback, None):
                self._focus_return = None
            elif origin.isVisible() and origin.isEnabled():
                self._focus_return = None
                origin.setFocus(Qt.FocusReason.OtherFocusReason)
        except RuntimeError:
            # O controle de origem foi destruído durante a tarefa.
            self._focus_return = None

    def scan_comparison_bases(self):
        return comparison_bases(
            (self.overview or {}).get("inventarios", []), self.context.inventory
        )

    def _busy_changed(self, busy):
        self.progress.setVisible(busy)
        if not busy:
            self._scanning = False
        self._update_actions()

    # Mensagens
    def status(self, message):
        self.status_label.setText(message)
        self.status_label.setToolTip(message)

    def show_error(self, message):
        self.status(message)
        if not self._closing:
            self.dialogs.error("Reorganizator Pro", message)

    # Tarefas
    def run_task(
        self, description, fn, *args, on_result=None, on_progress=None, **kwargs
    ):
        if self.catalog is None or self.catalog.busy:
            self.dialogs.error(
                "Tarefa em andamento", "Aguarde a tarefa atual terminar."
            )
            return False

        def finished(result):
            self.status(f"{description}: concluído.")
            if on_result is not None:
                on_result(result)
            self._return_focus()

        def failed(message):
            self.status(f"{description}: não concluído.")
            self.show_error(message)
            self.refresh()
            self._return_focus()

        origin = QApplication.focusWidget()
        self._focus_return = None
        self.status(f"{description}…")
        self.catalog.run(
            fn,
            *args,
            on_result=finished,
            on_error=failed,
            on_progress=on_progress,
            **kwargs,
        )
        if origin is not None:
            self._focus_return = (origin, QApplication.focusWidget())
        return True

    def _after(self, key, field):
        def handle(result):
            self._prefer[key] = result[field]
            if key == "plan":
                self.tabs.open_page(self.operations)
            self.refresh()

        return handle

    def import_map(self):
        path = self.dialogs.open_file("Mapa gerado com TREE /A", "Texto (*.txt)")
        if path is None:
            return
        self.run_task(
            "Importando o mapa",
            jobs.import_txt,
            path,
            on_result=self._after("inventory", "inventario_id"),
        )

    def scan(self):
        path = self.dialogs.open_directory("Origem autorizada para a varredura")
        if path is None:
            return
        self.catalog.read(
            jobs.detect_root,
            path,
            on_result=lambda detection: self._confirm_scan(path, detection),
            on_error=self.show_error,
        )

    def _confirm_scan(self, path, detection):
        profile = text.label(detection["perfil"])
        reason = text.PROFILE_REASONS.get(detection["motivo"], detection["motivo"])
        lines = [f"Varrer somente metadados de:\n{path}", "", f"Perfil: {profile}"]
        lines.append(f"Detecção: {reason}")
        if detection["conta_drive"]:
            lines.append(f"Conta do Drive: {detection['conta_drive']}")
        if detection["contem_sincronizada"]:
            lines.append("A pasta contém uma pasta sincronizada pelo Drive.")
        if detection["indicio_sincronizacao"]:
            lines.append(
                "Há pastas temporárias do Drive acima dela. Confirme em "
                "Configurações se ela é sincronizada."
            )
        lines.append("")
        lines.append(
            "A varredura não abre o conteúdo dos arquivos e não altera a origem. "
            "É possível pausar e retomar. A execução de planos depende de "
            "autorização própria da raiz, em Configurações."
        )
        if not self.dialogs.confirm("Confirmar origem", "\n".join(lines), "Varrer"):
            return
        self._start_scan("Varrendo a origem", jobs.scan, path)

    def resume_scan(self):
        self._start_scan("Retomando a varredura", jobs.resume)

    def compare_inventory(self):
        recent = self.context.inventory
        choices = [
            (
                (
                    f"{row['id']} · {text.label(row['status'])} · "
                    f"{text.local_time(row['finished_at'])}"
                ),
                row["id"],
            )
            for row in self.scan_comparison_bases()
        ]
        if not choices:
            return
        base = self.dialogs.choose_comparison_base(choices)
        if base is not None:
            self.run_task(
                "Comparação de varreduras",
                compare_scans,
                base,
                recent,
                on_result=self._show_scan_comparison,
            )

    def _show_scan_comparison(self, report):
        lines = [
            (
                f"Varredura base {report['varredura_base_id']} "
                f"({text.label(report['estado_base'])})"
            ),
            (
                f"Varredura recente {report['varredura_recente_id']} "
                f"({text.label(report['estado_recente'])})"
            ),
            "",
        ]
        lines.extend(
            f"{label}: {text.integer(report['itens'][key])}"
            for key, label in COMPARISON_LABELS.items()
        )
        lines.append("")
        lines.append(
            "Uma ausência só é confirmada quando a pasta pai foi lida por completo. "
            "A comparação usa os metadados registrados."
        )
        self.dialogs.info("Comparação de varreduras", "\n".join(lines))

    def _start_scan(self, description, fn, *args):
        started = self.run_task(
            description,
            fn,
            *args,
            stop_event=self.catalog.stop_event,
            on_result=self._scan_finished,
            on_progress=self._scan_progress,
        )
        if started:
            self._scanning = True
            self._update_actions()
            self.dashboard.show_progress("Varredura iniciada.")
            self.refresh()

    def _scan_progress(self, value):
        if value["inventario_id"] != self._announced_scan:
            # A primeira atualização revela o inventário criado pela tarefa.
            self._announced_scan = value["inventario_id"]
            self._prefer["inventory"] = value["inventario_id"]
            self.refresh()
        self.dashboard.show_progress(
            f"Inventário {value['inventario_id']}: {text.integer(value['itens'])} itens "
            f"registrados · {text.integer(value['pastas_pendentes'])} pasta(s) na fila"
        )
        if self.context.inventory == value["inventario_id"]:
            self.dashboard.reload()

    def _scan_finished(self, report):
        if report["pausada"]:
            message = (
                f"Varredura pausada com {text.integer(report['total_itens'])} itens. "
                "A pasta em leitura volta para a fila. Use Retomar para continuar."
            )
        else:
            message = (
                f"Varredura {text.label(report['estado']).lower()} com "
                f"{text.integer(report['total_itens'])} itens."
            )
        self.dashboard.show_progress(message)
        self.status(message)
        self._prefer["inventory"] = report["inventario_id"]
        self.refresh()

    def pause(self):
        if self.catalog is not None and self._scanning:
            self.catalog.request_stop()
            self.status("Pausando após a entrada em leitura…")

    def classify(self):
        if self.context.inventory is None:
            return
        self.run_task(
            "Classificando o inventário",
            jobs.classify,
            self.context.inventory,
            rules=self.rules,
            register=self.register,
            on_result=self._after("classification", "classificacao_id"),
        )

    def simulate(self):
        if self.context.classification is None:
            return
        options = self.dialogs.simulation_options()
        if options is None:
            return
        self.run_task(
            "Simulando o plano",
            jobs.simulate,
            self.context.classification,
            **options,
            on_result=self._after("plan", "plano_id"),
        )

    def duplicates(self, page=1):
        self._duplicates(calculate=False, page=page)

    def calculate_hash(self):
        limits = self.dialogs.hash_limits()
        if limits is None:
            return
        byte_limit, file_limit = limits
        self._duplicates(calculate=True, byte_limit=byte_limit, file_limit=file_limit)

    def _duplicates(self, **kwargs):
        classification = self.context.classification
        if classification is None:
            return

        def done(result):
            self.duplicate_totals[classification] = result
            reading = result["leitura"]
            self.status(
                "Indícios de duplicidade atualizados. Hash: "
                f"{reading['calculados']} calculado(s), {reading['revalidados']} "
                f"revalidado(s), {reading['fora_do_limite']} fora do limite."
            )
            self.dashboard.reload()

        self.run_task(
            "Consultando duplicidades",
            jobs.duplicates,
            classification,
            on_result=done,
            **kwargs,
        )

    # Encerramento
    def closeEvent(self, event):
        busy = self.catalog is not None and self.catalog.busy
        if busy and not self.dialogs.confirm(
            "Encerrar",
            "Há uma tarefa em andamento. Encerrar pausa a varredura ou o lote depois "
            "da operação em curso, e eles podem ser retomados depois. Outras tarefas "
            "terminam antes do fechamento.",
            "Encerrar",
        ):
            event.ignore()
            return
        self._closing = True
        if self.catalog is not None:
            self.catalog.close()
        event.accept()
