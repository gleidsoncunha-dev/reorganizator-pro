"""Visual em branco, cinza e preto, com base tipográfica de 16 px e foco visível."""

from PySide6.QtGui import QColor, QFont, QPalette

BASE_PIXELS = 16

STYLE = """
QWidget {
    color: #111111; background: #ffffff;
    font-family: "Segoe UI"; font-size: 16px;
}
QMainWindow, QDialog { background: #ffffff; }
QLabel#notice {
    background: #f2f2f2; border: 1px solid #c4c4c4; border-radius: 4px;
    padding: 6px 10px;
}
QLabel#title { font-weight: 600; }
QLabel#metric { font-weight: 600; }
QLabel#error { color: #000000; font-weight: 600; }
QGroupBox {
    border: 1px solid #c4c4c4; border-radius: 6px; margin-top: 14px;
    padding: 12px 10px 10px 10px; font-weight: 600;
}
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; }
QPushButton {
    background: #f2f2f2; border: 1px solid #6e6e6e; border-radius: 4px;
    padding: 6px 14px; min-height: 22px;
}
QPushButton:hover { background: #e4e4e4; }
QPushButton:pressed { background: #d2d2d2; }
QPushButton:disabled { color: #8a8a8a; border-color: #c4c4c4; background: #f7f7f7; }
QPushButton#primary { background: #111111; color: #ffffff; border-color: #111111; }
QPushButton#primary:hover { background: #333333; }
QPushButton#primary:disabled { background: #9a9a9a; border-color: #9a9a9a; }
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit {
    border: 1px solid #8a8a8a; border-radius: 4px; padding: 4px 6px; background: #ffffff;
}
QTreeView, QTableView {
    border: 1px solid #c4c4c4; gridline-color: #e2e2e2;
    selection-background-color: #d9d9d9; selection-color: #000000;
    alternate-background-color: #f7f7f7;
}
QTreeView::item:selected, QTableView::item:selected {
    background: #d4d4d4; color: #000000;
}
QHeaderView::section {
    background: #f2f2f2; color: #111111; border: none;
    border-bottom: 1px solid #c4c4c4; border-right: 1px solid #e2e2e2;
    padding: 6px; font-weight: 600;
}
QTabBar::tab {
    background: #f2f2f2; border: 1px solid #c4c4c4; border-bottom: none;
    padding: 8px 16px; margin-right: 2px;
}
QTabBar::tab:selected { background: #ffffff; font-weight: 600; border-color: #111111; }
QTabWidget::pane { border: 1px solid #c4c4c4; top: -1px; }
QScrollArea#pageScroll { border: 2px solid transparent; }
QScrollArea#pageScroll:focus { border-color: #000000; }
QStatusBar { background: #f2f2f2; border-top: 1px solid #c4c4c4; }
QProgressBar { border: 1px solid #8a8a8a; border-radius: 4px; background: #ffffff; }
QProgressBar::chunk { background: #4a4a4a; }

QPushButton:focus, QLineEdit:focus, QComboBox:focus, QSpinBox:focus,
QPlainTextEdit:focus, QTreeView:focus, QTableView:focus, QCheckBox:focus,
QTabBar::tab:focus {
    border: 2px solid #000000;
}
QCheckBox:focus { border-radius: 3px; }
"""


def apply(app):
    # Fusion aplica a folha de estilo de forma igual em todas as versões do Windows.
    app.setStyle("Fusion")
    palette = QPalette()
    for role, color in (
        (QPalette.Window, "#ffffff"),
        (QPalette.Base, "#ffffff"),
        (QPalette.AlternateBase, "#f7f7f7"),
        (QPalette.Button, "#f2f2f2"),
        (QPalette.Text, "#111111"),
        (QPalette.WindowText, "#111111"),
        (QPalette.ButtonText, "#111111"),
        (QPalette.Highlight, "#d4d4d4"),
        (QPalette.HighlightedText, "#000000"),
        (QPalette.ToolTipBase, "#ffffff"),
        (QPalette.ToolTipText, "#111111"),
        (QPalette.PlaceholderText, "#5c5c5c"),
    ):
        palette.setColor(role, QColor(color))
    app.setPalette(palette)
    font = QFont("Segoe UI")
    font.setPixelSize(BASE_PIXELS)
    app.setFont(font)
    app.setStyleSheet(STYLE)
