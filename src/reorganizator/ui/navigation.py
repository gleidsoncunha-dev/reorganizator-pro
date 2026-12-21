"""Navegação lateral com a ordem dos atalhos históricos preservada."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFrame,
    QLabel,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .icons import icon


class ContextSelector(QComboBox):
    """Resume a seleção fechada e preserva os detalhes da lista e da dica."""

    def initStyleOption(self, option):
        super().initStyleOption(option)
        parts = self.currentText().split(" · ")
        count = 2 if self.accessibleName() == "Inventário" else 1
        summary = " · ".join(parts[:count])
        option.currentText = self.fontMetrics().elidedText(
            summary, Qt.ElideRight, max(0, self.width() - 38)
        )


class Navigation(QStackedWidget):
    def __init__(self, pages):
        super().__init__()
        self.sidebar = QScrollArea()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setAccessibleName("Navegação")
        self.sidebar.setWidgetResizable(True)
        self.sidebar.setFixedWidth(224)
        self.sidebar.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        menu = QWidget()
        menu.setObjectName("menu")
        self.sidebar.setWidget(menu)
        layout = QVBoxLayout(menu)
        layout.setContentsMargins(11, 14, 11, 12)
        layout.setSpacing(4)
        self.areas = {}
        self.buttons = QButtonGroup(self)
        self.buttons.idClicked.connect(self.setCurrentIndex)
        self.currentChanged.connect(self._select)
        for page, title, glyph, shortcut in sorted(pages, key=lambda p: p[3]):
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setFrameShape(QFrame.NoFrame)
            area.setObjectName("pageScroll")
            area.setAccessibleName(f"Conteúdo de {title}")
            area.setWidget(page)
            self.areas[page] = area
            button = QPushButton(title)
            button.setObjectName("nav")
            button.setAccessibleName(title)
            button.setIcon(icon(glyph, "#6282ac", "#4689f5"))
            button.setIconSize(QSize(20, 20))
            button.setCheckable(True)
            button.setToolTip(f"{title}  ·  Ctrl+{shortcut}")
            self.buttons.addButton(button, self.count())
            self.addWidget(area)

        for page, title, glyph, shortcut in pages:
            if glyph in ("home", "plan"):
                label = QLabel("ANÁLISE" if glyph == "home" else "ORGANIZAÇÃO")
                label.setObjectName("group")
                if glyph == "plan":
                    layout.addSpacing(10)
                layout.addWidget(label)
            if glyph == "gear":
                layout.addStretch()
                line = QFrame()
                line.setObjectName("divider")
                line.setFixedHeight(1)
                layout.addWidget(line)
            button = self.buttons.button(shortcut - 1)
            layout.addWidget(button)
            if glyph == "tag":
                self.badge = QLabel(button)
                self.badge.setObjectName("badge")
                self.badge.setAttribute(Qt.WA_TransparentForMouseEvents)
                self.badge.hide()

    def tabBar(self):
        return self.buttons.button(self.currentIndex())

    def tabText(self, index):
        return self.buttons.button(index).text()

    def _select(self, index):
        button = self.buttons.button(index)
        button.setChecked(True)
        self.sidebar.ensureWidgetVisible(button, 0, 5)

    def show_pending(self, count):
        self.badge.setText(str(count) if count < 100 else "99+")
        self.badge.adjustSize()
        button = self.badge.parentWidget()
        self.badge.move(149, 9)
        self.badge.setVisible(bool(count))
        button.setAccessibleDescription(
            f"{count} propostas para revisar" if count else ""
        )

    def open_page(self, page):
        self.setCurrentWidget(self.areas[page])
