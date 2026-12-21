"""Páginas da janela principal."""

from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QComboBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTableView,
    QTableWidget,
    QTableWidgetItem,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from .. import browse
from ..classification.review import history as review_history
from ..inventory import (
    _PROTECTED_EXTENSIONS,
    _PROTECTED_LABELS,
    _PROTECTED_NAMES,
    _PROTECTED_WORDS,
    POLICY_VERSION,
)
from ..planning.simulation import plan_summary
from . import jobs, style, text
from .icons import icon
from .models import Column, LazyTreeModel, PagedTableModel
from .overview import Overview

ROOT_COLUMNS = (
    ("Pasta", "caminho"),
    ("Perfil", "perfil"),
    ("Conta do Drive", "conta_drive"),
    ("Execução", "execucao"),
    ("Impedimentos", "impedimentos"),
)


def _button(label, slot, *, primary=False, name=None):
    button = QPushButton(label)
    button.clicked.connect(slot)
    if primary:
        button.setObjectName("primary")
    if name:
        button.setAccessibleName(name)
    return button


def _details():
    widget = QPlainTextEdit()
    widget.setReadOnly(True)
    widget.setAccessibleName("Detalhes do item selecionado")
    lines = widget.fontMetrics().lineSpacing()
    widget.setMinimumHeight(5 * lines)
    widget.setMaximumHeight(11 * lines)
    return widget


def _table(model, *, multi=False):
    view = QTableView()
    view.setModel(model)
    view.setAlternatingRowColors(True)
    view.setSelectionBehavior(QAbstractItemView.SelectRows)
    view.setSelectionMode(
        QAbstractItemView.ExtendedSelection
        if multi
        else QAbstractItemView.SingleSelection
    )
    view.setWordWrap(False)
    view.verticalHeader().setVisible(False)
    header = view.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.Interactive)
    header.setStretchLastSection(False)
    _widths(view, model.columns, header)
    view.setTabKeyNavigation(False)
    return view


def _tree(model, name):
    view = QTreeView()
    view.setModel(model)
    view.setAlternatingRowColors(True)
    view.setUniformRowHeights(True)
    view.setAccessibleName(name)
    view.header().setStretchLastSection(True)
    view.header().setSectionResizeMode(QHeaderView.Interactive)
    _widths(view, model.columns, view.header())
    return view


def _widths(view, columns, header):
    """Larguras iniciais proporcionais à fonte, para acompanhar a escala do Windows."""
    unit = view.fontMetrics().height()
    for position, column in enumerate(columns):
        if column.width:
            header.resizeSection(position, column.width * unit)


class Metrics(QFormLayout):
    """Pares rótulo e valor. Valores ausentes aparecem como indisponíveis."""

    def __init__(self, fields):
        super().__init__()
        self.setLabelAlignment(Qt.AlignLeft)
        self.values = {}
        for key, name in fields:
            value = QLabel(text.UNKNOWN)
            value.setObjectName("metric")
            value.setTextInteractionFlags(Qt.TextSelectableByMouse)
            value.setWordWrap(True)
            caption = QLabel(name)
            caption.setBuddy(value)
            self.addRow(caption, value)
            self.values[key] = value

    def set(self, key, value):
        self.values[key].setText(value)
        self.values[key].setAccessibleName(value)

    def clear(self, placeholder=text.UNKNOWN):
        for key in self.values:
            self.set(key, placeholder)


# ---------------------------------------------------------------------------
# Painel


class DashboardPage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.main = window
        self.data = None
        layout = QVBoxLayout(self)

        self.details = QWidget()
        self.duplicate_page = QWidget()
        self.import_button = _button("Importar mapa TXT", window.import_map)
        self.scan_button = _button("Nova varredura", window.scan, primary=True)
        self.pause_button = _button("Pausar varredura", window.pause)
        self.resume_button = _button("Retomar varredura", window.resume_scan)
        self.compare_button = _button("Co&mparar varreduras", window.compare_inventory)
        self.compare_button.setToolTip(
            "Selecione uma varredura encerrada com uma anterior da mesma origem."
        )
        self.classify_button = _button("&Classificar inventário", window.classify)
        self.simulate_button = _button("&Simular plano…", window.simulate)
        self.duplicates_button = _button(
            "Consultar &duplicidades", lambda: window.duplicates()
        )
        self.hash_button = _button("Calcular &hash…", window.calculate_hash)
        self.scan_button.setIcon(icon("plus", "#ffffff"))
        self.import_button.setIcon(icon("upload"))
        self.home = Overview(self)
        layout.setSpacing(18)
        layout.addWidget(self.home)
        layout.addWidget(self.home.counts)
        layout.addWidget(self.home.recent)
        layout.addStretch()
        detail = QVBoxLayout(self.details)
        actions = QHBoxLayout()
        actions.addWidget(self.classify_button)
        actions.addWidget(self.simulate_button)
        actions.addWidget(
            _button("Explorar pastas", lambda: window.tabs.open_page(window.explorer))
        )
        actions.addStretch()
        detail.addLayout(actions)
        metrics = QGridLayout()
        detail.addLayout(metrics)
        detail.addStretch()
        duplicates = QVBoxLayout(self.duplicate_page)
        note = QLabel(
            "Consulte os indícios por nome, versão e pasta. Para confirmar conteúdo idêntico, escolha Calcular hash e defina os limites de leitura."
        )
        note.setWordWrap(True)
        duplicates.addWidget(note)
        bar = QHBoxLayout()
        self.duplicates_button.setObjectName("primary")
        bar.addWidget(self.duplicates_button)
        bar.addWidget(self.hash_button)
        bar.addStretch()
        duplicates.addLayout(bar)
        self.inventory = Metrics(
            (
                ("fonte", "Fonte"),
                ("estado", "Estado"),
                ("arquivos", "Arquivos"),
                ("pastas", "Pastas"),
                ("outros", "Outros itens"),
                ("bytes", "Bytes conhecidos"),
                ("sem_tamanho", "Itens sem tamanho"),
                ("profundidade", "Profundidade máxima"),
                ("vazias", "Pastas vazias confirmadas"),
                ("exclusoes", "Exclusões"),
                ("erros", "Erros"),
                ("pendentes", "Pastas na fila"),
            )
        )
        self.classification = Metrics(
            (
                ("alta", "Alta"),
                ("conferencia", "Conferência"),
                ("manual", "Manual"),
                ("com_destino", "Com destino"),
                ("com_cliente", "Com cliente"),
                ("pendentes", "Sem decisão"),
                ("aceita", "Aceitas pelo analista"),
                ("corrigida", "Corrigidas pelo analista"),
                ("rejeitada", "Rejeitadas pelo analista"),
                ("propostas_de_regra", "Propostas de regra"),
            )
        )
        self.duplicates = Metrics(
            tuple(
                (key, text.label(key))
                for key in (
                    "exata",
                    "homonimos_divergentes",
                    "nomes_semelhantes",
                    "versoes",
                    "pastas_possiveis",
                    "residuos",
                )
            )
        )
        self.plan = Metrics(
            (
                ("total", "Operações"),
                ("liberadas", "Liberadas"),
                ("bloqueadas", "Bloqueadas"),
                ("aprovada", "Aprovadas"),
                ("rejeitada", "Rejeitadas"),
                ("pendente", "Pendentes"),
                ("revalidacao_pendente", "Revalidação pendente"),
                ("bytes", "Bytes conhecidos"),
                ("sem_tamanho", "Arquivos sem tamanho"),
                ("diretorios", "Diretórios virtuais"),
                ("bloqueios", "Conflitos (bloqueio)"),
                ("riscos", "Riscos"),
            )
        )
        for position, (title, form) in enumerate(
            (
                ("Inventário", self.inventory),
                ("Classificação", self.classification),
                ("Plano simulado", self.plan),
            )
        ):
            box = QGroupBox(title)
            box.setLayout(form)
            metrics.addWidget(box, position // 2, position % 2)
        box = QGroupBox("Resultados da análise")
        box.setLayout(self.duplicates)
        duplicates.addWidget(box)
        self.groups = QPlainTextEdit()
        self.groups.setReadOnly(True)
        self.groups.setAccessibleName("Grupos de duplicidades e caminhos")
        self.groups.setMinimumHeight(150)
        duplicates.addWidget(self.groups, 1)
        paging = QHBoxLayout()
        self.previous = _button("Anterior", lambda: window.duplicates(self.number - 1))
        self.next = _button("Próxima", lambda: window.duplicates(self.number + 1))
        self.position = QLabel()
        for widget in (self.previous, self.position, self.next):
            paging.addWidget(widget)
        paging.addStretch()
        duplicates.addLayout(paging)
        self.number = self.last = 1
        self.progress = QLabel()
        self.progress.setObjectName("subtle")
        self.progress.setWordWrap(True)
        self.progress.hide()
        self.progress.setAccessibleName("Progresso da varredura")

    def _groups(self, result):
        self.number = result["pagina"] if result else 1
        self.last = max(1, (max(result["totais"].values()) + 9) // 10) if result else 1
        self.position.setText(f"Página {self.number} de {self.last}")
        self.previous.setEnabled(self.duplicates_button.isEnabled() and self.number > 1)
        self.next.setEnabled(
            self.duplicates_button.isEnabled() and self.number < self.last
        )
        if not result:
            self.groups.setPlainText(
                "Consulte os indícios da classificação selecionada."
                if self.main.context.classification
                else "Classifique um inventário para consultar duplicidades."
            )
            return
        lines = []
        for kind, groups in result["grupos"].items():
            for index, group in enumerate(groups, (self.number - 1) * 10 + 1):
                lines.append(f"{text.label(kind)} · Grupo {index}")
                if group.get("entre_clientes"):
                    lines.append("Atenção: arquivos vinculados a clientes diferentes.")
                lines.extend(
                    f"  {item['origem']}  ·  {text.size(item['bytes'])}"
                    for item in group["itens"]
                )
                lines.append("")
        self.groups.setPlainText("\n".join(lines) or "Nenhum grupo encontrado.")

    def update_actions(self, busy, context, scan_pending, scanning):
        has_inventory = context.inventory is not None
        has_classification = context.classification is not None
        self.import_button.setEnabled(not busy)
        self.scan_button.setEnabled(not busy and not scan_pending)
        self.pause_button.setEnabled(scanning)
        self.resume_button.setEnabled(not busy and scan_pending)
        self.compare_button.setEnabled(
            not busy and bool(self.main.scan_comparison_bases())
        )
        self.classify_button.setEnabled(not busy and has_inventory)
        self.simulate_button.setEnabled(not busy and has_classification)
        self.duplicates_button.setEnabled(not busy and has_classification)
        self.hash_button.setEnabled(not busy and has_classification)
        self.previous.setEnabled(not busy and has_classification and self.number > 1)
        self.next.setEnabled(
            not busy and has_classification and self.number < self.last
        )
        self.home.refresh()

    def set_context(self, context):
        self.data = None
        self.home.refresh()
        self._groups(self.main.duplicate_totals.get(context.classification))
        for form in (self.inventory, self.classification, self.duplicates, self.plan):
            form.clear()
        self.reload()

    def reload(self):
        context = self.main.context
        if context.inventory is None:
            return
        catalog = self.main.catalog
        catalog.read(
            browse.dashboard,
            context.inventory,
            context.classification,
            context.plan,
            on_result=lambda data: (
                self._show(data)
                if catalog is self.main.catalog and context == self.main.context
                else None
            ),
            on_error=self.main.show_error,
            heavy=True,
        )

    def _show(self, data):
        self.data = data
        self.home.refresh()
        report = data["inventario"]
        is_map = report["fonte"] == "mapa_txt"
        unavailable = "Indisponível no modo mapa"
        items = report["itens"]
        others = sum(
            total
            for kind, total in items.items()
            if kind not in ("arquivo", "diretorio")
        )
        form = self.inventory
        form.set("fonte", text.label(report["fonte"]))
        form.set("estado", text.label(report["estado"]))
        form.set("arquivos", text.integer(items.get("arquivo", 0)))
        form.set("pastas", text.integer(items.get("diretorio", 0)))
        form.set("outros", text.integer(others))
        form.set(
            "bytes", unavailable if is_map else text.size(report["bytes_conhecidos"])
        )
        form.set(
            "sem_tamanho",
            unavailable if is_map else text.integer(report["itens_sem_tamanho"]),
        )
        form.set("profundidade", text.integer(data["profundidade_maxima"]))
        form.set(
            "vazias",
            unavailable
            if is_map
            else text.integer(report["pastas_vazias_confirmadas"]),
        )
        form.set("exclusoes", text.integer(sum(report["exclusoes"].values())))
        form.set("erros", text.integer(sum(report["erros"].values())))
        form.set("pendentes", text.integer(report["diretorios_pendentes"]))

        classification = data["classificacao"]
        if classification is None:
            self.classification.clear("Sem classificação")
        else:
            for key, total in classification["estados"].items():
                self.classification.set(key, text.integer(total))
            self.classification.set(
                "com_destino", text.integer(classification["com_destino"])
            )
            self.classification.set(
                "com_cliente", text.integer(classification["com_cliente"])
            )
            self.classification.set(
                "pendentes", text.integer(classification["sem_decisao"])
            )
            for key, total in classification["revisoes"].items():
                self.classification.set(key, text.integer(total))

        cached = self.main.duplicate_totals.get(self.main.context.classification)
        self._groups(cached)
        if cached is None:
            self.duplicates.clear("Consulte os indícios")
        else:
            for key, total in cached["totais"].items():
                self.duplicates.set(key, text.integer(total))

        plan = data["plano"]
        if plan is None:
            self.plan.clear("Sem plano")
        else:
            self.plan.set("total", text.integer(plan["operacoes"]["total"]))
            self.plan.set("liberadas", text.integer(plan["operacoes"]["liberadas"]))
            self.plan.set("bloqueadas", text.integer(plan["operacoes"]["bloqueadas"]))
            for key, total in plan["decisoes"].items():
                self.plan.set(key, text.integer(total))
            self.plan.set("bytes", text.size(plan["bytes_conhecidos"]))
            self.plan.set("sem_tamanho", text.integer(plan["arquivos_sem_tamanho"]))
            self.plan.set("diretorios", text.integer(plan["diretorios_virtuais"]))
            self.plan.set("bloqueios", _reason_counts(plan["bloqueios"]))
            self.plan.set("riscos", _reason_counts(plan["riscos"]))

    def show_progress(self, value):
        self.progress.setText(value)
        self.progress.setVisible(bool(value))


def _reason_counts(counts):
    if not counts:
        return "Nenhum"
    return "; ".join(
        f"{text.reason(key)}: {text.integer(total)}" for key, total in counts.items()
    )


# ---------------------------------------------------------------------------
# Explorador e comparador


def _proposal_value(value, row):
    if "decisao" in row:
        return text.label(row["decisao"])
    if row.get("confianca") is not None:
        return str(row["confianca"])
    return "" if row.get("pasta") else text.UNKNOWN


class ExplorerPage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.main = window
        layout = QVBoxLayout(self)

        search = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar arquivos ou pastas pelo nome")
        self.search.setAccessibleName("Buscar arquivos ou pastas")
        self.search.returnPressed.connect(self.run_search)
        caption = QLabel("&Buscar")
        caption.setBuddy(self.search)
        search.addWidget(caption)
        search.addWidget(self.search, 1)
        search.addWidget(_button("Bu&scar", self.run_search))
        search.addWidget(_button("Limpar busc&a", self.clear_search))
        layout.addLayout(search)

        self.current_model = LazyTreeModel(
            window.catalog,
            (
                Column("nome", "Nome", width=16),
                Column("tipo", "Tipo", lambda value, row: text.label(value), width=5),
                Column(
                    "bytes",
                    "Tamanho",
                    lambda value, row: text.size(value),
                    numeric=True,
                ),
                Column(
                    "estado",
                    "Proposta",
                    lambda value, row: text.label(value) if value else "",
                ),
                Column("destino", "Destino proposto", lambda value, row: value or ""),
            ),
        )
        self.proposed_model = LazyTreeModel(
            window.catalog,
            (
                Column("nome", "Nome", width=16),
                Column("origem", "Origem", lambda value, row: value or "", width=14),
                Column(
                    "estado",
                    "Estado",
                    lambda value, row: text.label(value) if value else "",
                ),
                Column("decisao", "Decisão ou confiança", _proposal_value),
            ),
        )
        self.search_model = PagedTableModel(
            window.catalog,
            (
                Column("caminho", "Caminho", width=24),
                Column("tipo", "Tipo", lambda value, row: text.label(value)),
                Column(
                    "bytes",
                    "Tamanho",
                    lambda value, row: text.size(value),
                    numeric=True,
                ),
            ),
        )
        for model in (self.current_model, self.proposed_model, self.search_model):
            model.failed.connect(window.show_error)

        splitter = QSplitter(Qt.Horizontal)
        left = QGroupBox("Árvore atual")
        left_layout = QVBoxLayout(left)
        self.left_stack = QStackedWidget()
        self.current_view = _tree(self.current_model, "Árvore atual do inventário")
        self.search_view = _table(self.search_model)
        self.search_view.setAccessibleName("Resultados da busca")
        self.left_stack.addWidget(self.current_view)
        self.left_stack.addWidget(self.search_view)
        left_layout.addWidget(self.left_stack)
        self.search_status = QLabel("")
        left_layout.addWidget(self.search_status)
        right = QGroupBox("Árvore proposta")
        self.right_box = right
        right_layout = QVBoxLayout(right)
        self.proposed_view = _tree(self.proposed_model, "Árvore proposta")
        right_layout.addWidget(self.proposed_view)
        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setChildrenCollapsible(False)
        layout.addWidget(splitter, 1)

        self.details = _details()
        layout.addWidget(self.details)
        self.current_view.selectionModel().currentChanged.connect(
            lambda index, _: self._describe(self.current_model.node(index).data)
        )
        self.proposed_view.selectionModel().currentChanged.connect(
            lambda index, _: self._describe(self.proposed_model.node(index).data)
        )
        self.search_view.selectionModel().currentChanged.connect(
            lambda index, _: (
                self._describe(self.search_model.row(index.row()))
                if index.isValid()
                else None
            )
        )
        self.search_model.page_loaded.connect(
            lambda total: self.search_status.setText(
                f"{text.integer(total)} resultado(s)"
                + ("" if self.search_model.complete else " · role para carregar mais")
            )
        )

    def set_catalog(self, catalog):
        for model in (self.current_model, self.proposed_model, self.search_model):
            model.set_catalog(catalog)

    def set_context(self, context):
        self.details.clear()
        self.clear_search()
        if context.inventory is None:
            self.current_model.set_loader(None)
        else:
            self.current_model.set_loader(
                lambda node: (
                    browse.tree_children,
                    {
                        "inventory_id": context.inventory,
                        "parent": node.data.get("caminho", ""),
                        "classification_id": context.classification,
                    },
                )
            )
        if context.plan is not None:
            self.right_box.setTitle(
                f"Árvore proposta · destinos do plano {context.plan}"
            )
            scope = {"plan_id": context.plan}
        elif context.classification is not None:
            self.right_box.setTitle(
                f"Árvore proposta · regras da classificação "
                f"{context.classification} (sem correções)"
            )
            scope = {"classification_id": context.classification}
        else:
            self.right_box.setTitle("Árvore proposta · classifique o inventário")
            scope = None
        if scope is None:
            self.proposed_model.set_loader(None)
        else:
            self.proposed_model.set_loader(
                lambda node: (
                    browse.proposed_children,
                    {**scope, "prefix": node.data.get("caminho", "")},
                )
            )

    def run_search(self):
        context = self.main.context
        term = self.search.text().strip()
        if context.inventory is None or not term:
            return
        self.left_stack.setCurrentWidget(self.search_view)
        self.search_status.setText("Buscando…")
        self.search_model.set_query(
            browse.search_items, "", inventory_id=context.inventory, text=term
        )

    def clear_search(self):
        self.search.clear()
        self.search_model.clear()
        self.search_status.setText("")
        self.left_stack.setCurrentWidget(self.current_view)

    def _describe(self, data):
        if not data:
            self.details.clear()
            return
        labels = {
            "caminho": "Caminho",
            "origem": "Origem",
            "nome": "Nome",
            "tipo": "Tipo",
            "bytes": "Tamanho",
            "modificado_utc": "Modificado em",
            "disponibilidade": "Disponibilidade",
            "pasta_vazia": "Pasta vazia confirmada",
            "estado": "Estado",
            "decisao": "Decisão",
            "operacao": "Operação",
            "categoria": "Categoria",
            "confianca": "Confiança",
            "destino": "Destino proposto",
        }
        lines = []
        for key, name in labels.items():
            if key not in data:
                continue
            value = data[key]
            if key == "bytes":
                value = text.size(value)
            elif key == "modificado_utc":
                value = text.local_time(value)
            elif key in ("tipo", "estado", "decisao", "disponibilidade"):
                value = text.label(value)
            else:
                value = text.value(value)
            lines.append(f"{name}: {value}")
        self.details.setPlainText("\n".join(lines))


# ---------------------------------------------------------------------------
# Central de classificação


def _client(value, row):
    return row.get("codigo_cliente") or row.get("cliente") or text.UNKNOWN


def _corrected(key, rule_key):
    def display(value, row):
        shown = text.value(value)
        return f"{shown} (corrigido)" if value != row.get(rule_key) else shown

    return display


class ClassificationPage(QWidget):
    FILTERS = (
        ("state", "Proposta"),
        ("review", "Revisão"),
        ("client", "Cliente"),
        ("department", "Departamento"),
        ("year", "Exercício"),
        ("competence", "Competência"),
        ("category", "Categoria"),
    )

    def __init__(self, window):
        super().__init__()
        self.main = window
        layout = QVBoxLayout(self)
        note = QLabel(
            "Aceite, rejeite ou corrija as propostas das regras. As decisões ficam no "
            "catálogo e entram no próximo plano simulado. Os filtros de categoria e "
            "departamento usam a proposta das regras."
        )
        note.setWordWrap(True)
        layout.addWidget(note)

        filters = QGridLayout()
        self.combos = {}
        for position, (key, name) in enumerate(self.FILTERS):
            combo = QComboBox()
            combo.setAccessibleName(f"Filtro de {name.lower()}")
            caption = QLabel(name)
            caption.setBuddy(combo)
            row, col = divmod(position, 4)
            combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(6)
            combo.currentTextChanged.connect(combo.setToolTip)
            filters.addWidget(caption, row * 2, col)
            filters.addWidget(combo, row * 2 + 1, col)
            self.combos[key] = combo
        self.text = QLineEdit()
        self.text.setPlaceholderText("Parte do caminho")
        self.text.setAccessibleName("Filtro por caminho")
        self.text.returnPressed.connect(self.apply)
        caption = QLabel("Caminho")
        caption.setBuddy(self.text)
        filters.addWidget(caption, 2, 3)
        filters.addWidget(self.text, 3, 3)
        filters.addWidget(_button("&Aplicar filtros", self.apply), 1, 4)
        filters.addWidget(_button("Limpar filtros", self.reset), 3, 4)
        layout.addLayout(filters)

        actions = QHBoxLayout()
        self.accept_button = _button(
            "Ac&eitar seleção", self.accept_selected, primary=True
        )
        self.reject_button = _button("Re&jeitar seleção…", self.reject_selected)
        self.correct_button = _button("C&orrigir…", self.correct)
        self.rule_button = _button("Propor revisão de &regra…", self.propose_rule)
        self.buttons = (
            self.accept_button,
            self.reject_button,
            self.correct_button,
            self.rule_button,
        )
        for button in self.buttons:
            actions.addWidget(button)
        actions.addStretch(1)
        layout.addLayout(actions)

        self.model = PagedTableModel(
            window.catalog,
            (
                Column("origem", "Origem", width=20),
                Column("revisao", "Revisão", lambda value, row: text.label(value)),
                Column("estado", "Proposta", lambda value, row: text.label(value)),
                Column("confianca", "Confiança", numeric=True),
                Column(
                    "categoria",
                    "Categoria",
                    _corrected("categoria", "categoria_regra"),
                    width=9,
                ),
                Column("cliente", "Cliente", _client),
                Column("departamento", "Departamento", width=7),
                Column("exercicio", "Exercício"),
                Column("competencia", "Competência", width=7),
                Column(
                    "destino",
                    "Destino proposto",
                    _corrected("destino", "destino_regra"),
                    width=24,
                ),
            ),
        )
        self.model.failed.connect(window.show_error)
        self.view = _table(self.model, multi=True)
        self.view.setAccessibleName("Propostas de classificação")
        layout.addWidget(self.view, 1)
        self.status = QLabel("")
        layout.addWidget(self.status)
        self.model.page_loaded.connect(
            lambda total: self.status.setText(
                f"{text.integer(total)} proposta(s) carregada(s)"
                + ("" if self.model.complete else " · role para carregar mais")
                + " · seleção múltipla com Ctrl ou Shift"
            )
        )
        lower = QSplitter(Qt.Horizontal)
        self.details = _details()
        self.history = _details()
        self.history.setAccessibleName("Histórico de revisões da proposta")
        for title, widget in (("Detalhes", self.details), ("Histórico", self.history)):
            box = QGroupBox(title)
            QVBoxLayout(box).addWidget(widget)
            lower.addWidget(box)
        layout.addWidget(lower)
        self.view.selectionModel().currentChanged.connect(self._describe)
        self._shown = None
        self._options_cache = {}
        self._categories = {}
        self._reset_combos({})

    def set_catalog(self, catalog):
        self.model.set_catalog(catalog)

    def update_actions(self, busy, context):
        enabled = not busy and context.classification is not None
        for button in self.buttons:
            button.setEnabled(enabled)

    def _reset_combos(self, options):
        values = {
            "state": [(text.label(key), key) for key in browse.STATES],
            "review": [(text.label(key), key) for key in browse.REVIEW_STATES],
            "client": [
                (client["codigo"] or client["id"], client["id"])
                for client in options.get("clientes", [])
            ],
            "department": [
                (value, value) for value in options.get("departamentos", [])
            ],
            "year": [(str(value), value) for value in options.get("exercicios", [])],
            "competence": [(value, value) for value in options.get("competencias", [])],
            "category": [(value, value) for value in options.get("categorias", [])],
        }
        for key, combo in self.combos.items():
            current = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            combo.addItem("Todos", None)
            for name, data in values[key]:
                combo.addItem(name, data)
            if key in ("state", "review") and current is not None:
                combo.setCurrentIndex(max(combo.findData(current), 0))
            combo.blockSignals(False)

    def set_context(self, context):
        self.details.clear()
        self.history.clear()
        self.status.setText("")
        classification = context.classification
        if classification is None:
            self._shown = None
            self._reset_combos({})
            self.model.clear()
            self.status.setText("Classifique o inventário para consultar as propostas.")
            return
        key = (str(self.main.directory), classification)
        if key != self._shown:
            # Outra classificação: filtros voltam ao padrão. A mesma mantém a seleção.
            self._shown = key
            for combo in self.combos.values():
                combo.setCurrentIndex(0)
            cached = self._options_cache.get(key)
            self._reset_combos(cached or {})
            if cached is None:
                self.main.catalog.read(
                    browse.filter_options,
                    classification,
                    on_result=lambda options: self._options(key, options),
                    on_error=self.main.show_error,
                    heavy=True,
                )
        self.apply()

    def _options(self, key, options):
        # As propostas de uma classificação não mudam: o resultado pode ser reaproveitado.
        self._options_cache[key] = options
        if key == self._shown:
            self._reset_combos(options)

    def reset(self):
        for combo in self.combos.values():
            combo.setCurrentIndex(0)
        self.text.clear()
        self.apply()

    def filters(self):
        values = {key: combo.currentData() for key, combo in self.combos.items()}
        values["text"] = self.text.text().strip() or None
        return values

    def apply(self):
        classification = self.main.context.classification
        if classification is None:
            return
        self.details.clear()
        self.history.clear()
        self.model.set_query(
            browse.suggestions, "", classification_id=classification, **self.filters()
        )

    def selected_rows(self):
        return [
            self.model.row(index.row())
            for index in sorted(
                self.view.selectionModel().selectedRows(), key=lambda item: item.row()
            )
        ]

    def _describe(self, index, _previous=None):
        if not index.isValid():
            self.details.clear()
            self.history.clear()
            return
        row = self.model.row(index.row())
        lines = [
            f"Origem: {row['origem']}",
            (
                f"Tipo: {text.label(row['tipo'])} · Disponibilidade: "
                f"{text.label(row['disponibilidade'])}"
            ),
            (
                f"Categoria: {text.value(row['categoria'])} · Departamento: "
                f"{text.value(row['departamento'])}"
            ),
            f"Cliente: {_client(None, row)} · Funcionário: {text.value(row['funcionario'])}",
            (
                f"Exercício: {text.value(row['exercicio'])} · Competência: "
                f"{text.value(row['competencia'])} · Data: {text.value(row['data_documento'])}"
                f" · Parcela: {text.value(row['parcela'])}"
            ),
            f"Confiança: {row['confianca']} ({text.label(row['estado'])})",
            f"Revisão: {text.label(row['revisao'])}",
            f"Marcadores: {text.value(row['marcadores'])}",
            f"Destino efetivo: {text.value(row['destino'])}",
        ]
        if (row["categoria"], row["destino"]) != (
            row["categoria_regra"],
            row["destino_regra"],
        ):
            lines += [
                f"Categoria pelas regras: {text.value(row['categoria_regra'])}",
                f"Destino pelas regras: {text.value(row['destino_regra'])}",
            ]
        lines += [
            "Justificativas:",
            *(f"  • {text.evidence(item)}" for item in row["evidencias"]),
        ]
        self.details.setPlainText("\n".join(lines))
        self.history.setPlainText("Carregando…")
        self.main.catalog.read(
            review_history,
            self.main.context.classification,
            row["origem"],
            on_result=self._history,
            on_error=self.main.show_error,
        )

    def _history(self, entries):
        if not entries:
            self.history.setPlainText("Nenhuma revisão registrada.")
            return
        lines = []
        for entry in entries:
            line = (
                f"{text.local_time(entry['registrado_utc'])} · "
                f"{text.label(entry['acao'])} · {entry['operador']}"
            )
            if entry["acao"] == "corrigir":
                line += (
                    f" · categoria {text.value(entry['categoria'])}"
                    f" · destino {text.value(entry['destino'])}"
                )
            if entry["observacao"]:
                line += f"\n    {entry['observacao']}"
            lines.append(line)
        self.history.setPlainText("\n".join(lines))

    # Ações
    def _review(self, description, paths, action, **kwargs):
        self.main.run_task(
            description,
            jobs.review_suggestions,
            self.main.context.classification,
            paths,
            action,
            on_result=self._done,
            **kwargs,
        )

    def _done(self, result):
        self.main.status(
            f"{text.integer(result['registradas'])} revisão(ões) registrada(s). "
            + result["aviso"]
        )
        self.main.refresh()

    def _selection(self, title, single=False):
        rows = self.selected_rows()
        if not rows:
            self.main.dialogs.info(title, "Selecione ao menos uma proposta.")
            return None
        if single and len(rows) != 1:
            self.main.dialogs.info(title, "Selecione uma única proposta.")
            return None
        return rows

    def accept_selected(self):
        rows = self._selection("Aceitar propostas")
        if rows is not None:
            self._review(
                "Registrando aceite", [row["origem"] for row in rows], "aceitar"
            )

    def reject_selected(self):
        rows = self._selection("Rejeitar propostas")
        if rows is None:
            return
        if self.main.dialogs.confirm(
            "Rejeitar propostas",
            f"Rejeitar {len(rows)} proposta(s)? Elas ficam fora dos próximos planos "
            "simulados até uma nova decisão.",
            "Rejeitar",
        ):
            self._review(
                "Registrando rejeição", [row["origem"] for row in rows], "rejeitar"
            )

    def correct(self):
        rows = self._selection("Corrigir proposta", single=True)
        if rows is None:
            return
        row = rows[0]
        classification = self.main.context.classification
        categories = self._categories.get((str(self.main.directory), classification))
        if categories is None:
            self.main.catalog.read(
                browse.categories,
                classification,
                on_result=lambda items: self._correct(row, classification, items),
                on_error=self.main.show_error,
            )
            return
        self._correct(row, classification, categories)

    def _correct(self, row, classification, categories):
        self._categories[(str(self.main.directory), classification)] = categories
        values = self.main.dialogs.correction(
            categories, row["categoria"], row["destino"]
        )
        if values is None:
            return
        category, target = values
        changes = {}
        if category is not None and category != row["categoria"]:
            changes["category"] = category
        if target is not None and target != row["destino"]:
            changes["target"] = target
        if not changes:
            self.main.dialogs.info("Corrigir proposta", "Nenhuma alteração informada.")
            return
        self._review("Registrando correção", [row["origem"]], "corrigir", **changes)

    def propose_rule(self):
        rows = self._selection("Propor revisão de regra", single=True)
        if rows is None:
            return
        note = self.main.dialogs.note(
            "Propor revisão de regra",
            "Descreva a mudança sugerida para o administrador (até 500 caracteres). "
            "As regras não mudam automaticamente.",
        )
        if note is None or not note.strip():
            return
        self._review(
            "Registrando proposta de regra",
            [rows[0]["origem"]],
            "propor_regra",
            note=note,
        )


# ---------------------------------------------------------------------------
# Central de operações


class OperationsPage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.main = window
        layout = QVBoxLayout(self)
        self.summary = QLabel("Simule um plano para revisar as operações.")
        self.summary.setWordWrap(True)
        self.summary.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.summary.setAccessibleName("Resumo do plano")
        layout.addWidget(self.summary)

        bar = QHBoxLayout()
        self.situation = QComboBox()
        self.situation.setAccessibleName("Filtro de situação")
        self.situation.addItem("Todas", None)
        for key in (
            "liberada",
            "bloqueada",
            "pendente",
            "aprovada",
            "rejeitada",
            "revalidacao_pendente",
        ):
            self.situation.addItem(text.label(key), key)
        self.situation.currentIndexChanged.connect(self.reload_table)
        caption = QLabel("Situ&ação")
        caption.setBuddy(self.situation)
        bar.addWidget(caption)
        bar.addWidget(self.situation)
        self.revalidate_button = _button("Re&validar", self.revalidate)
        self.approve_button = _button(
            "&Aprovar selecionadas…", self.approve_selected, primary=True
        )
        self.approve_all_button = _button("Aprovar &todas…", self.approve_all)
        self.reject_button = _button("&Rejeitar selecionadas…", self.reject_selected)
        self.reject_all_button = _button("Rejeitar todas…", self.reject_all)
        self.adjust_button = _button("A&justar destino…", self.adjust)
        self.export_button = _button("&Exportar…", self.export)
        self.buttons = (
            self.revalidate_button,
            self.approve_button,
            self.approve_all_button,
            self.reject_button,
            self.reject_all_button,
            self.adjust_button,
            self.export_button,
        )
        # Primeira linha: filtro, conferência e saída. Segunda: decisões de revisão.
        bar.addWidget(self.revalidate_button)
        bar.addWidget(self.export_button)
        bar.addStretch(1)
        layout.addLayout(bar)
        decisions = QHBoxLayout()
        for button in (self.approve_button, self.reject_button, self.adjust_button):
            decisions.addWidget(button)
        decisions.addStretch(1)
        layout.addLayout(decisions)
        bulk = QHBoxLayout()
        bulk.addWidget(self.approve_all_button)
        bulk.addWidget(self.reject_all_button)
        bulk.addStretch()
        layout.addLayout(bulk)

        self.model = PagedTableModel(
            window.catalog,
            (
                Column("operacao", "ID", numeric=True, width=3),
                Column("origem", "Origem", width=20),
                Column("destino", "Destino", width=22),
                Column("situacao", "Situação", lambda value, row: text.label(value)),
                Column("decisao", "Decisão", lambda value, row: text.label(value)),
                Column(
                    "bloqueios",
                    "Bloqueios",
                    lambda value, row: text.reasons(value),
                    width=12,
                ),
                Column(
                    "riscos", "Riscos", lambda value, row: text.reasons(value), width=9
                ),
                Column(
                    "bytes",
                    "Tamanho",
                    lambda value, row: text.size(value),
                    numeric=True,
                ),
                Column("confianca", "Confiança", numeric=True),
            ),
        )
        self.model.failed.connect(window.show_error)
        self.view = _table(self.model, multi=True)
        self.view.setAccessibleName("Operações do plano simulado")
        layout.addWidget(self.view, 1)
        self.status = QLabel("")
        layout.addWidget(self.status)
        self.model.page_loaded.connect(
            lambda total: self.status.setText(
                f"{text.integer(total)} operação(ões) carregada(s)"
                + ("" if self.model.complete else " · role para carregar mais")
                + " · seleção múltipla com Ctrl ou Shift"
            )
        )
        lower = QSplitter(Qt.Horizontal)
        self.details = _details()
        self.history = _details()
        self.history.setAccessibleName("Histórico de revisões e migração da operação")
        for title, widget in (("Detalhes", self.details), ("Histórico", self.history)):
            box = QGroupBox(title)
            QVBoxLayout(box).addWidget(widget)
            lower.addWidget(box)
        layout.addWidget(lower)
        self.view.selectionModel().currentChanged.connect(self._describe)

    def set_catalog(self, catalog):
        self.model.set_catalog(catalog)

    def update_actions(self, busy, context):
        enabled = not busy and context.plan is not None
        for button in self.buttons:
            button.setEnabled(enabled)

    def set_context(self, context):
        self.details.clear()
        self.history.clear()
        if context.plan is None:
            self.model.clear()
            self.summary.setText(
                "Simule um plano para revisar as operações."
                if context.classification is not None
                else "Classifique um inventário e simule um plano para revisar as operações."
            )
            self.status.setText("")
            return
        self.reload()

    def reload(self):
        plan = self.main.context.plan
        if plan is None:
            return
        self.main.catalog.read(
            plan_summary,
            plan,
            on_result=self._summary,
            on_error=self.main.show_error,
            heavy=True,
        )
        self.reload_table()

    def reload_table(self):
        plan = self.main.context.plan
        if plan is None:
            return
        self.details.clear()
        self.history.clear()
        self.model.set_query(
            browse.operations, 0, plan_id=plan, situation=self.situation.currentData()
        )

    def _summary(self, summary):
        operations = summary["operacoes"]
        decisions = summary["decisoes"]
        lines = [
            (
                f"<b>Plano {summary['plano_id']}</b> · revisão {summary['numero_revisao']} "
                f"(<code>{summary['revisao_plano']}</code>) · verificação "
                f"{text.label(summary['verificacao'])} · conferido em "
                f"{text.local_time(summary['verificado_em_utc'])}"
            ),
            f"Origem: {summary['raiz_origem']} → destino: {summary['raiz_destino']}",
            (
                f"Operações: {text.integer(operations['total'])} · liberadas "
                f"{text.integer(operations['liberadas'])} · bloqueadas "
                f"{text.integer(operations['bloqueadas'])} · bytes "
                f"{text.size(summary['bytes_conhecidos'])} · sem tamanho "
                f"{text.integer(summary['arquivos_sem_tamanho'])} · diretórios virtuais "
                f"{text.integer(summary['diretorios_virtuais'])}"
            ),
            "Decisões: "
            + " · ".join(
                f"{text.label(key).lower()} {text.integer(total)}"
                for key, total in decisions.items()
            ),
            f"Bloqueios: {_reason_counts(summary['bloqueios'])}",
            f"Riscos: {_reason_counts(summary['riscos'])}",
            *(
                [
                    (
                        f"Atenção: {text.integer(summary['revisoes_posteriores'])} "
                        "revisão(ões) de proposta registrada(s) depois deste plano. "
                        "Simule novamente para incluí-las."
                    )
                ]
                if summary["revisoes_posteriores"]
                else []
            ),
            summary["aviso"],
        ]
        self.summary.setText("<br>".join(_escape(line) for line in lines))

    def selected_ids(self):
        return sorted(
            self.model.row(index.row())["operacao"]
            for index in self.view.selectionModel().selectedRows()
        )

    def _describe(self, index, _previous=None):
        if not index.isValid():
            self.details.clear()
            self.history.clear()
            return
        row = self.model.row(index.row())
        lines = [
            f"Operação {row['operacao']} · {text.label(row['tipo'])}",
            f"Origem: {row['origem']}",
            f"Destino: {row['destino']}",
            *(
                [f"Destino proposto pela regra: {row['destino_proposto']}"]
                if row["ajustado"]
                else []
            ),
            f"Situação: {text.label(row['situacao'])} · Decisão: {text.label(row['decisao'])}",
            f"Bloqueios: {text.reasons(row['bloqueios']) or 'nenhum'}",
            f"Riscos: {text.reasons(row['riscos']) or 'nenhum'}",
            f"Diretórios virtuais: {text.value(row['dependencias'])}",
            (
                f"Categoria: {text.value(row['categoria'])} · Cliente: {_client(None, row)} · "
                f"Competência: {text.value(row['competencia'])} · Confiança: {row['confianca']}"
            ),
            "Justificativas: "
            + (", ".join(text.evidence(item) for item in row["evidencias"]) or "—"),
        ]
        self.details.setPlainText("\n".join(lines))
        self.history.setPlainText("Carregando…")
        self.main.catalog.read(
            browse.operation_activity,
            self.main.context.plan,
            row["operacao"],
            on_result=self._history,
            on_error=self.main.show_error,
        )

    def _history(self, activity):
        entries = [
            f"{text.local_time(entry['registrado_utc'])} · {text.label(entry['acao'])}"
            f" · {entry['operador']}"
            + (f" · destino {entry['destino']}" if entry["destino"] else "")
            + ("" if entry["vale_para_estado_atual"] else " · superada por mudança")
            for entry in activity["revisoes"]
        ]
        states = {
            "pendente": "pendente de recuperação",
            "confirmada": "confirmada",
            "recuperada": "confirmada na recuperação",
            "nao_executada": "não executada",
            "intervencao": "com intervenção pendente",
        }
        migration = []
        for entry in activity["migracao"]:
            label = "Migração" if entry["action"] == "executar" else "Reversão"
            code = f" · {entry['error_code']}" if entry["error_code"] else ""
            migration.append(
                f"{text.local_time(entry['time'])} · {label} {states[entry['state']]}"
                f" · {entry['operator']}{code}"
            )
        self.history.setPlainText(
            "\n".join([*migration, *entries]) or "Nenhuma revisão registrada."
        )

    # Ações
    def revalidate(self):
        self.main.run_task(
            "Revalidando o plano",
            jobs.revalidate,
            self.main.context.plan,
            on_result=lambda _: self.main.refresh(),
        )

    def approve_selected(self):
        ids = self.selected_ids()
        if not ids:
            self.main.dialogs.info("Aprovar", "Selecione ao menos uma operação.")
            return
        self._preview(ids)

    def approve_all(self):
        self._preview(None)

    def _preview(self, ids):
        self.main.run_task(
            "Revalidando e preparando a prévia",
            jobs.approve_preview,
            self.main.context.plan,
            ids,
            on_result=lambda preview: self._confirm(ids, preview),
        )

    def _confirm(self, ids, preview):
        lines = [
            f"Selecionadas: {text.integer(preview['selecionadas'])}",
            f"Elegíveis: {text.integer(preview['elegiveis'])}",
            f"Bytes elegíveis: {text.size(preview['bytes_elegiveis'])}",
            f"Arquivos sem tamanho: {text.integer(preview['arquivos_sem_tamanho'])}",
            f"Impedidas (bloqueadas): {text.integer(preview['impedidas'])}",
            f"Já aprovadas: {text.integer(preview['ja_aprovadas'])}",
            f"Revisão do plano: {preview['revisao_plano']}",
            "",
            preview["aviso"],
        ]
        message = "\n".join(lines)
        self.main.refresh()
        if ids is not None and preview["impedidas"]:
            blocked = ", ".join(map(str, preview["operacoes_impedidas"]))
            self.main.dialogs.error(
                "Seleção com operações bloqueadas",
                f"{message}\n\nRemova da seleção as operações bloqueadas ({blocked}) "
                "ou resolva os conflitos antes de aprovar.",
            )
            return
        if not preview["elegiveis"]:
            self.main.dialogs.info(
                "Aprovar", f"{message}\n\nNenhuma operação elegível."
            )
            return
        if self.main.dialogs.confirm(
            "Confirmar aprovação", message, "Aprovar operações"
        ):
            self.main.run_task(
                "Registrando a aprovação",
                jobs.approve,
                self.main.context.plan,
                ids,
                preview["revisao_plano"],
                on_result=lambda result: self._done(
                    f"{text.integer(result['aprovadas_agora'])} operação(ões) aprovada(s). "
                    + result["aviso"]
                ),
            )

    def reject_selected(self):
        ids = self.selected_ids()
        if not ids:
            self.main.dialogs.info("Rejeitar", "Selecione ao menos uma operação.")
            return
        self._reject(ids, f"Rejeitar {len(ids)} operação(ões) selecionada(s)?")

    def reject_all(self):
        self._reject(None, "Rejeitar todas as operações do plano?")

    def _reject(self, ids, question):
        if not self.main.dialogs.confirm("Rejeitar operações", question, "Rejeitar"):
            return
        self.main.run_task(
            "Registrando a rejeição",
            jobs.reject,
            self.main.context.plan,
            ids,
            on_result=lambda result: self._done(
                f"{text.integer(result['rejeitadas_agora'])} operação(ões) rejeitada(s)."
            ),
        )

    def adjust(self):
        ids = self.selected_ids()
        if len(ids) != 1:
            self.main.dialogs.info("Ajustar destino", "Selecione uma única operação.")
            return
        index = self.view.selectionModel().selectedRows()[0]
        row = self.model.row(index.row())
        destination = self.main.dialogs.text(
            "Ajustar destino",
            "Novo destino relativo à raiz de destino (use / entre as pastas):",
            row["destino"],
        )
        if destination is None or destination == row["destino"]:
            return
        self.main.run_task(
            "Ajustando o destino",
            jobs.adjust,
            self.main.context.plan,
            ids[0],
            destination,
            on_result=lambda _: self._done(
                "Destino ajustado. A operação precisa de nova revisão."
            ),
        )

    def export(self):
        options = self.main.dialogs.export_options()
        if options is None:
            return
        kind, output = options
        self.main.run_task(
            "Exportando o plano",
            jobs.export,
            self.main.context.plan,
            kind,
            output,
            on_result=lambda result: self.main.dialogs.info(
                "Exportação concluída",
                f"{text.integer(result['operacoes'])} operação(ões) em "
                f"{result['formato'].upper()}:\n{result['arquivo']}\n\n{result['aviso']}",
            ),
        )

    def _done(self, message):
        self.main.status(message)
        self.main.refresh()


def _escape(line):
    if line.startswith("<b>"):
        return line
    return line.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ---------------------------------------------------------------------------
# Configurações


class SettingsPage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.main = window
        self.validated = None
        layout = QVBoxLayout(self)

        theme_box = QGroupBox("Tema")
        theme_row = QHBoxLayout(theme_box)
        self.themes = QButtonGroup(self)
        for name in style.THEMES:
            button = QPushButton(name)
            button.setObjectName("theme")
            button.setCheckable(True)
            button.setChecked(name == QApplication.instance().property("theme"))
            button.setMinimumWidth(110)
            self.themes.addButton(button)
            theme_row.addWidget(button)
        self.themes.buttonClicked.connect(self._theme_changed)
        theme_row.addStretch()
        layout.addWidget(theme_box)

        catalog = QGroupBox("Catálogo")
        catalog_layout = QHBoxLayout(catalog)
        self.catalog_path = QLabel()
        self.catalog_path.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.catalog_path.setWordWrap(True)
        catalog_layout.addWidget(self.catalog_path, 1)
        self.catalog_button = _button("Abrir outro &catálogo…", window.choose_catalog)
        catalog_layout.addWidget(self.catalog_button)
        layout.addWidget(catalog)

        roots = QGroupBox("Raízes e autorização de execução")
        roots_layout = QVBoxLayout(roots)
        self.roots = QTableWidget(0, len(ROOT_COLUMNS))
        self.roots.setHorizontalHeaderLabels([name for name, _ in ROOT_COLUMNS])
        self.roots.setAccessibleName("Raízes registradas")
        self.roots.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.roots.setSelectionMode(QAbstractItemView.SingleSelection)
        self.roots.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.roots.setAlternatingRowColors(True)
        self.roots.setTabKeyNavigation(False)
        self.roots.verticalHeader().setVisible(False)
        self.roots.horizontalHeader().setStretchLastSection(True)
        lines = self.roots.fontMetrics().lineSpacing()
        self.roots.setMinimumHeight(6 * lines)
        self.roots.setMaximumHeight(12 * lines)
        self.roots.itemSelectionChanged.connect(self._root_selected)
        roots_layout.addWidget(self.roots)
        self.root_details = QLabel("Nenhuma raiz selecionada.")
        self.root_details.setWordWrap(True)
        self.root_details.setTextInteractionFlags(Qt.TextSelectableByMouse)
        roots_layout.addWidget(self.root_details)
        self.root_buttons = {
            "registrar": _button("&Registrar pasta…", self.register_root),
            "conferir": _button("C&onferir no disco", self.refresh_root),
            "autorizar": _button(
                "A&utorizar execução…", self.authorize_root, primary=True
            ),
            "revogar": _button("Re&vogar autorização", self.revoke_root),
            "declarar": _button("&Declarar sincronização…", self.declare_root),
        }
        buttons = list(self.root_buttons.values())
        for row in (buttons[:3], buttons[3:]):
            root_actions = QHBoxLayout()
            for button in row:
                root_actions.addWidget(button)
            root_actions.addStretch(1)
            roots_layout.addLayout(root_actions)
        layout.addWidget(roots)
        self.root_rows = []
        self.busy = False
        self._root_selected()

        rules = QGroupBox("Regras de classificação e cadastro")
        form = QFormLayout(rules)
        self.rules = QLineEdit()
        self.rules.setReadOnly(True)
        self.rules.setPlaceholderText("Regras padrão do aplicativo")
        self.rules.setAccessibleName("Pasta de regras YAML")
        rules_row = QHBoxLayout()
        rules_row.addWidget(self.rules, 1)
        rules_row.addWidget(_button("Escolher &pasta…", self.choose_rules))
        rules_row.addWidget(_button("Usar padrão", lambda: self._set_rules(None)))
        form.addRow("Pasta com os três YAMLs", rules_row)
        self.register = QLineEdit()
        self.register.setReadOnly(True)
        self.register.setPlaceholderText(
            "Sem cadastro: itens de cliente seguem para revisão"
        )
        self.register.setAccessibleName("Arquivo de cadastro YAML")
        register_row = QHBoxLayout()
        register_row.addWidget(self.register, 1)
        register_row.addWidget(_button("Escolher ca&dastro…", self.choose_register))
        register_row.addWidget(
            _button("Sem cadastro", lambda: self._set_register(None))
        )
        form.addRow("Cadastro de clientes", register_row)
        actions = QHBoxLayout()
        actions.addWidget(_button("&Validar e revisar alterações", self.validate))
        self.activate_button = _button(
            "A&tivar estas regras", self.activate, primary=True
        )
        self.activate_button.setEnabled(False)
        actions.addWidget(self.activate_button)
        actions.addStretch(1)
        form.addRow(actions)
        self.active = QLabel()
        self.active.setWordWrap(True)
        form.addRow("Em uso", self.active)
        self.review = _details()
        self.review.setAccessibleName("Resumo da validação das regras")
        form.addRow(self.review)
        self.review.setPlainText("Escolha os arquivos e valide antes de ativar.")
        layout.addWidget(rules)

        policy = QGroupBox(f"Política de exclusões · versão {POLICY_VERSION}")
        policy_layout = QVBoxLayout(policy)
        policy_text = QLabel(
            "Itens protegidos ficam fora do inventário e das exportações, com contagem "
            "e motivo genérico.<br>"
            f"<b>Extensões:</b> {', '.join(sorted(_PROTECTED_EXTENSIONS))}<br>"
            f"<b>Nomes:</b> {', '.join(sorted(_PROTECTED_NAMES))}, .env<br>"
            f"<b>Palavras:</b> {', '.join(sorted(_PROTECTED_WORDS))}<br>"
            f"<b>Rótulos:</b> {', '.join(sorted(_PROTECTED_LABELS))}<br>"
            "A política é definida pelo aplicativo. Revisões dependem de autorização "
            "do administrador."
        )
        policy_text.setWordWrap(True)
        policy_text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        policy_layout.addWidget(policy_text)
        layout.addWidget(policy)

        note = QLabel(
            "As regras e o cadastro escolhidos valem para a sessão atual. Raízes e "
            "autorizações ficam registradas no catálogo, com operador e horário. "
            "Esta tela não cria, move, renomeia nem exclui arquivos."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch(1)
        self.show_active()

    def _theme_changed(self, button):
        name = button.text()
        style.apply(QApplication.instance(), name)
        try:
            style.save_theme(name)
        except OSError:
            self.main.show_error("Não foi possível salvar a preferência de tema.")

    def set_catalog_path(self, path):
        self.catalog_path.setText(str(path))

    def update_actions(self, busy):
        self.busy = busy
        self.catalog_button.setEnabled(not busy)
        self._root_selected()

    # Raízes
    def load_roots(self):
        catalog = self.main.catalog
        if catalog is None:
            return
        catalog.read(
            jobs.list_roots, on_result=self._show_roots, on_error=self.main.show_error
        )

    def _show_roots(self, rows, select=None):
        if select is None:
            current = self.selected_root()
            select = current["id"] if current else None
        self.root_rows = rows
        self.roots.setRowCount(len(rows))
        for index, row in enumerate(rows):
            for column, (_, key) in enumerate(ROOT_COLUMNS):
                value = row[key]
                if key == "impedimentos":
                    value = f"{len(value)} impedimento(s)" if value else "nenhum"
                elif key in ("perfil", "execucao"):
                    value = text.label(value)
                cell = QTableWidgetItem(text.value(value))
                cell.setToolTip(str(row["caminho"]))
                self.roots.setItem(index, column, cell)
            if row["id"] == select:
                self.roots.selectRow(index)
        self.roots.resizeColumnsToContents()
        self._root_selected()

    def selected_root(self):
        rows = self.roots.selectionModel().selectedRows()
        if not rows or rows[0].row() >= len(self.root_rows):
            return None
        return self.root_rows[rows[0].row()]

    def _root_selected(self):
        root = self.selected_root()
        catalog_ready = self.main.catalog is not None and not self.busy
        self.root_buttons["registrar"].setEnabled(catalog_ready)
        for key in ("conferir", "autorizar", "revogar", "declarar"):
            self.root_buttons[key].setEnabled(catalog_ready and root is not None)
        if root is None:
            self.root_details.setText("Nenhuma raiz selecionada.")
            return
        self.root_buttons["autorizar"].setEnabled(
            catalog_ready and root["execucao"] != "autorizada"
        )
        self.root_buttons["revogar"].setEnabled(
            catalog_ready and root["execucao"] in ("autorizada", "invalidada")
        )
        self.root_buttons["declarar"].setEnabled(
            catalog_ready
            and root["motivo"] in ("ntfs_local", "declarada_pelo_operador")
        )
        reason = text.PROFILE_REASONS.get(root["motivo"], root["motivo"])
        lines = [
            f"<b>{escape(root['caminho'])}</b>",
            f"Perfil: {text.label(root['perfil'])} ({escape(reason)})",
        ]
        if root["conta_drive"]:
            lines.append(f"Conta do Drive: {escape(root['conta_drive'])}")
        lines.append(f"Execução: {text.label(root['execucao'])}")
        if root["recuperacao"]:
            recovery = text.label(root["recuperacao"])
            if root["nota_recuperacao"]:
                recovery += f" · {escape(root['nota_recuperacao'])}"
            lines.append(f"Recuperação: {recovery}")
        if root["operador"]:
            lines.append(
                f"Última decisão: {escape(root['operador'])} · "
                f"{text.local_time(root['decidido_em_utc'])}"
            )
        for problem in root["impedimentos"]:
            lines.append(
                "Impedimento: " + escape(text.ROOT_PROBLEMS.get(problem, problem))
            )
        lines.append(f"Conferida em {text.local_time(root['conferida_em_utc'])}")
        self.root_details.setText("<br>".join(lines))

    def _root_task(self, description, fn, *args):
        def done(row):
            self.main.status(
                f"Raiz {row['caminho']}: {text.label(row['execucao']).lower()}."
            )
            self.main.catalog.read(
                jobs.list_roots,
                on_result=lambda rows: self._show_roots(rows, row["id"]),
                on_error=self.main.show_error,
            )

        self.main.run_task(description, fn, *args, on_result=done)

    def register_root(self):
        path = self.main.dialogs.open_directory("Pasta a registrar como raiz")
        if path is not None:
            self._root_task("Registrando a raiz", jobs.register_root, path)

    def refresh_root(self):
        root = self.selected_root()
        if root is not None:
            self._root_task("Conferindo a raiz", jobs.refresh_root, root["id"])

    def authorize_root(self):
        root = self.selected_root()
        if root is None:
            return
        if root["impedimentos"]:
            self.main.dialogs.error(
                "Autorizar execução",
                "Esta raiz não aceita execução: "
                + "; ".join(
                    text.ROOT_PROBLEMS.get(item, item) for item in root["impedimentos"]
                )
                + ".",
            )
            return
        values = self.main.dialogs.recovery(root)
        if values is None:
            return
        recovery, note = values
        self._root_task(
            "Autorizando a execução", jobs.authorize_root, root["id"], recovery, note
        )

    def revoke_root(self):
        root = self.selected_root()
        if root is None or not self.main.dialogs.confirm(
            "Revogar autorização",
            f"Revogar a autorização de execução em:\n{root['caminho']}",
            "Revogar",
        ):
            return
        self._root_task("Revogando a autorização", jobs.revoke_root, root["id"])

    def declare_root(self):
        root = self.selected_root()
        if root is None:
            return
        answer = self.main.dialogs.synchronization(root["caminho"])
        if answer is not None:
            self._root_task(
                "Declarando a sincronização", jobs.declare_root, root["id"], answer
            )

    def show_active(self):
        rules, register = self.main.rules, self.main.register
        self.active.setText(
            f"Regras: {rules or 'padrão do aplicativo'} · Cadastro: {register or 'nenhum'}"
        )

    def choose_rules(self):
        path = self.main.dialogs.open_directory("Pasta com as regras YAML")
        if path is not None:
            self._set_rules(path)

    def choose_register(self):
        path = self.main.dialogs.open_file(
            "Cadastro de clientes", "YAML (*.yaml *.yml)"
        )
        if path is not None:
            self._set_register(path)

    def _set_rules(self, path):
        self.rules.setText("" if path is None else str(path))
        self._invalidate()

    def _set_register(self, path):
        self.register.setText("" if path is None else str(path))
        self._invalidate()

    def _invalidate(self):
        self.validated = None
        self.activate_button.setEnabled(False)
        self.review.setPlainText("Valide as regras antes de ativá-las.")

    def selection(self):
        from pathlib import Path

        rules = self.rules.text().strip()
        register = self.register.text().strip()
        return (Path(rules) if rules else None, Path(register) if register else None)

    def validate(self):
        rules, register = self.selection()
        self.review.setPlainText("Validando…")
        self.main.catalog.read(
            jobs.rules_summary,
            rules=rules,
            register=register,
            on_result=lambda summary: self._validated((rules, register), summary),
            on_error=self._invalid,
        )

    def _invalid(self, message):
        self.validated = None
        self.activate_button.setEnabled(False)
        self.review.setPlainText(f"Regras não ativadas: {message}")

    def _validated(self, selection, summary):
        if selection != self.selection():
            return
        self.validated = selection
        changes = summary["alteracoes"]
        limits = summary["limites"]
        lines = [
            f"Revisão: {summary['revisao'][:16]}",
            f"Categorias: {summary['categorias']} · Aliases: {summary['aliases']}",
            (
                f"Cadastro: {summary['clientes']} cliente(s), {summary['funcionarios']} "
                f"funcionário(s), {summary['vinculos']} vínculo(s)"
            ),
            (
                f"Limites: alta {limits['alta']} · conferência {limits['conferencia']} · "
                f"arquivo {limits['arquivo']} · pasta {limits['pasta']}"
            ),
            "",
            "Alterações em relação às regras padrão:",
        ]
        if changes["mesma_revisao"]:
            lines.append("  Nenhuma. É a revisão padrão.")
        else:
            for key, name in (
                ("categorias_incluidas", "Categorias incluídas"),
                ("categorias_removidas", "Categorias removidas"),
                ("categorias_alteradas", "Categorias alteradas"),
                ("limites_alterados", "Limites alterados"),
            ):
                lines.append(f"  {name}: {text.value(changes[key])}")
            lines.append(
                f"  Aliases alterados: {text.value(changes['aliases_alterados'])}"
            )
            lines.append(
                "  Marcadores ou resíduos alterados: "
                f"{text.value(changes['marcadores_ou_residuos_alterados'])}"
            )
            lines.append("  O cadastro faz parte da revisão e muda o identificador.")
        lines.append("")
        lines.append(
            "Ao ativar, a próxima classificação usa esta revisão. As propostas "
            "anteriores continuam disponíveis para consulta."
        )
        self.review.setPlainText("\n".join(lines))
        self.activate_button.setEnabled(True)

    def activate(self):
        if self.validated is None or self.validated != self.selection():
            self._invalidate()
            return
        self.main.rules, self.main.register = self.validated
        self.show_active()
        self.main.status("Regras ativadas para a próxima classificação.")
