"""Resumo navegável do inventário e origens recentes."""

from pathlib import PureWindowsPath

from PySide6.QtCore import QSize, Qt
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
)

from .. import browse
from . import text
from .icons import ASSETS, icon


def label(value, name):
    widget = QLabel(value)
    widget.setObjectName(name)
    widget.setTextFormat(Qt.PlainText)
    return widget


def panel(name="panel"):
    box = QFrame()
    box.setObjectName(name)
    return box


def origin(row):
    path = PureWindowsPath(row["source"])
    return path.name or str(path)


class Recent(QFrame):
    def __init__(self, window, compare):
        super().__init__()
        self.main = window
        self.setObjectName("panel")
        grid = QGridLayout(self)
        grid.setContentsMargins(20, 12, 20, 14)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)
        top = QHBoxLayout()
        top.addWidget(label("Inventários recentes", "section"))
        top.addStretch()
        compare.setIcon(icon("compare"))
        compare.setObjectName("link")
        top.addWidget(compare)
        grid.addLayout(top, 0, 0, 1, 4)
        self.empty = label(
            "Suas varreduras e mapas importados aparecerão aqui.", "subtle"
        )
        self.empty.setWordWrap(True)
        grid.addWidget(self.empty, 1, 0, 1, 4)
        self.headers = []
        for column, title in enumerate(
            ("Origem", "Data e hora", "Arquivos", "Situação")
        ):
            caption = label(title, "subtle")
            self.headers.append(caption)
            grid.addWidget(caption, 2, column)
        grid.setColumnStretch(0, 3)
        grid.setColumnStretch(1, 2)
        grid.setColumnStretch(2, 1)
        self.rows = []
        self.ids = []
        for i in range(3):
            button = QPushButton()
            button.setObjectName("recent")
            button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            button.setIconSize(QSize(21, 21))
            button.clicked.connect(lambda checked=False, i=i: self.open_inventory(i))
            row = (button, label("", "subtle"), label("", "subtle"), label("", "ok"))
            self.rows.append(row)
            for col, cell in enumerate(row):
                grid.addWidget(cell, i + 3, col)
        self.update_rows([])

    def open_inventory(self, i):
        combo = self.main.inventory_combo
        index = combo.findData(self.ids[i])
        if index >= 0:
            combo.setCurrentIndex(index)
            self.main.tabs.open_page(self.main.dashboard.details)

    def update_rows(self, rows):
        self.ids = [row["id"] for row in rows[:3]]
        self.empty.setVisible(not rows)
        for header in self.headers:
            header.setVisible(bool(rows))
        for i, cells in enumerate(self.rows):
            for cell in cells:
                cell.setVisible(i < len(self.ids))
            if i >= len(self.ids):
                continue
            row = rows[i]
            button, date, amount, status = cells
            is_map = row["kind"] == "mapa_txt"
            button.setIcon(icon("file" if is_map else "folder", "#da9328"))
            button.setText(origin(row).replace("&", "&&"))
            button.setToolTip(f"#{row['id']} · {row['source']}")
            button.setAccessibleName(f"Abrir inventário {row['id']} · {origin(row)}")
            date.setText(text.local_time(row["started_at"]))
            amount.setText(text.UNKNOWN)
            status.setText(text.label(row["status"]))
            status.setObjectName("ok" if row["status"] == "completo" else "partial")
            status.style().unpolish(status)
            status.style().polish(status)
        scans = [r["id"] for r in rows[:3] if r["kind"] == "varredura"]
        if scans:
            catalog = self.main.catalog

            def loaded(counts):
                if catalog is self.main.catalog:
                    for run_id, cells in zip(self.ids, self.rows, strict=False):
                        if run_id in counts:
                            cells[2].setText(text.integer(counts[run_id]))

            catalog.read(
                browse.recent_files,
                scans,
                heavy=True,
                on_result=loaded,
                on_error=self.main.show_error,
            )


class Overview(QFrame):
    def __init__(self, dashboard):
        super().__init__()
        self.dashboard = dashboard
        self.main = dashboard.main
        self.setObjectName("hero")
        row = QHBoxLayout(self)
        row.setContentsMargins(24, 12, 17, 12)
        content = QVBoxLayout()
        content.addStretch()
        self.title = label("", "headline")
        self.title.setWordWrap(True)
        content.addWidget(self.title)
        self.description = label("", "subtle")
        self.description.setWordWrap(True)
        content.addWidget(self.description)
        content.addSpacing(8)
        self.action = QPushButton()
        self.action.setObjectName("primary")
        self.action.setIcon(icon("arrow", "#ffffff"))
        self.action.setLayoutDirection(Qt.RightToLeft)
        self.action.clicked.connect(self._continue)
        content.addWidget(self.action, 0, Qt.AlignLeft | Qt.AlignAbsolute)
        content.addStretch()
        row.addLayout(content, 2)
        art = QSvgWidget(str(ASSETS / "folder.svg"))
        art.renderer().setAspectRatioMode(Qt.KeepAspectRatio)
        art.setFixedHeight(150)
        art.setMinimumWidth(155)
        art.setMaximumWidth(300)
        row.addWidget(art, 1)
        self.counts = panel()
        totals = QHBoxLayout(self.counts)
        totals.setContentsMargins(18, 16, 18, 16)
        totals.setSpacing(12)
        self.values = []
        for i, (title, name, glyph, color) in enumerate(
            (
                ("Arquivos", "files", "file", "#367bf5"),
                ("Pastas", "folders", "folder", "#ce8620"),
                ("Cópias exatas", "copies", "copy", "#9269ec"),
            )
        ):
            if i:
                line = panel("divider")
                line.setFixedWidth(1)
                totals.addWidget(line)
            badge = label("", name)
            badge.setFixedSize(44, 44)
            badge.setAlignment(Qt.AlignCenter)
            badge.setPixmap(icon(glyph, color).pixmap(24, 24))
            totals.addWidget(badge)
            pair = QVBoxLayout()
            pair.setSpacing(0)
            value = label(text.UNKNOWN, "headline")
            pair.addWidget(value)
            self.values.append(value)
            caption = QPushButton(title)
            caption.setObjectName("summary")
            caption.clicked.connect(
                lambda checked=False, i=i: self.main.tabs.open_page(
                    self.dashboard.duplicate_page if i == 2 else self.main.explorer
                )
            )
            if i == 2:
                caption.setToolTip("Grupos de cópias exatas confirmados por hash")
            pair.addWidget(caption)
            totals.addLayout(pair, 1)
        self.recent = Recent(self.main, dashboard.compare_button)

    def refresh(self):
        data = self.dashboard.data or {}
        context = self.main.context
        report = data.get("inventario", {})
        items = report.get("itens", {})
        classification = data.get("classificacao") or {}
        pending = classification.get("sem_decisao", 0)
        self.main.tabs.show_pending(pending)
        is_map = report.get("fonte") == "mapa_txt"
        self.values[0].setText(
            text.integer(items.get("arquivo", 0))
            if report and not is_map
            else text.UNKNOWN
        )
        self.values[1].setText(
            text.integer(items.get("diretorio", 0)) if report else text.UNKNOWN
        )
        cached = self.main.duplicate_totals.get(context.classification)
        self.values[2].setText(
            text.integer(cached["totais"]["exata"]) if cached else text.UNKNOWN
        )
        self.values[2].setToolTip(
            "Consulte Duplicidades para conferir os grupos confirmados por hash."
        )
        if self.main._scanning:
            title, description, button = (
                "Varredura em andamento",
                "Você pode pausar e retomar a leitura pelo catálogo.",
                self.dashboard.pause_button,
            )
        elif self.main.scan_pending:
            title, description, button = (
                "Varredura interrompida",
                "Continue a leitura a partir da última pasta concluída.",
                self.dashboard.resume_button,
            )
        elif context.inventory is None:
            title, description, button = (
                "Organize seus documentos",
                "Escolha uma pasta para analisar. Os arquivos originais ficam intactos.",
                self.dashboard.scan_button,
            )
        elif context.classification is None:
            title, description, button = (
                "Inventário disponível",
                "Classifique os itens para descobrir os destinos sugeridos.",
                self.dashboard.classify_button,
            )
        elif not classification:
            title, description, button = (
                "Carregando propostas…",
                "Consultando o catálogo local.",
                None,
            )
        elif pending:
            title = (
                "1 proposta para revisar"
                if pending == 1
                else f"{text.integer(pending)} propostas para revisar"
            )
            description, button = (
                "Confira os destinos sugeridos antes de simular o plano.",
                None,
            )
        elif context.plan is None:
            title, description, button = (
                "Revisão concluída",
                "Veja como as pastas ficariam após a organização.",
                self.dashboard.simulate_button,
            )
        else:
            title, description, button = (
                "Plano disponível",
                "Confira operações, conflitos e aprovações na simulação.",
                None,
            )
        self.title.setText(title)
        self.description.setText(description)
        self.target = button
        self.action.setText(
            button.text().replace("&", "")
            if button
            else ("Revisar propostas" if pending else "Ver simulação")
        )
        self.action.setEnabled(button.isEnabled() if button else bool(classification))

    def _continue(self):
        if self.target:
            self.target.click()
        elif self.dashboard.data["classificacao"]["sem_decisao"]:
            page = self.main.classification_page
            self.main.tabs.open_page(page)
            for combo in page.combos.values():
                combo.setCurrentIndex(0)
            page.text.clear()
            page.combos["review"].setCurrentIndex(
                page.combos["review"].findData("pendente")
            )
            page.apply()
        else:
            self.main.tabs.open_page(self.main.operations)
