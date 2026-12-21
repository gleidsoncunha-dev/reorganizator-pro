"""Temas da interface. A preferência do usuário independe do catálogo."""

import os
from pathlib import Path
from string import Template
from tempfile import NamedTemporaryFile

from PySide6.QtGui import QColor, QFont, QPalette

from .icons import ASSETS

BASE_PIXELS = 16
THEMES = {
    "Claro": {
        "bg": "#f5f8fc",
        "surface": "#ffffff",
        "ink": "#172945",
        "muted": "#536580",
        "line": "#dce5f2",
        "edge": "#bdcce0",
        "soft": "#e8f1ff",
        "accent": "#205bd3",
        "hero": "#dbeaff",
        "green": "#08745d",
        "mint": "#def6ee",
        "amber": "#97570b",
        "sand": "#fff2db",
        "lilac": "#f0ebff",
        "disabled": "#66768d",
        "focus": "#154baf",
    },
    "Escuro": {
        "bg": "#121b2a",
        "surface": "#1c283c",
        "ink": "#edf3ff",
        "muted": "#b2c3dc",
        "line": "#35435a",
        "edge": "#506483",
        "soft": "#223c66",
        "accent": "#98c4ff",
        "hero": "#254778",
        "green": "#65e6bf",
        "mint": "#183f3b",
        "amber": "#ffd191",
        "sand": "#503a22",
        "lilac": "#3b315c",
        "disabled": "#97a9c3",
        "focus": "#8dc6ff",
    },
}


def theme_path():
    return Path(os.environ["LOCALAPPDATA"]) / "ReorganizatorPro-Interface" / "tema.txt"


def save_theme(value):
    path = theme_path()
    path.parent.mkdir(exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete_on_close=False) as temp:
        temp.write(value.encode("utf-8"))
        temp.close()
        os.replace(temp.name, path)


def current_theme():
    try:
        value = theme_path().read_text(encoding="utf-8").strip()
    except OSError, UnicodeError:
        return "Claro"
    return value if value in THEMES else "Claro"


STYLE = Template("""
QWidget { color: $ink; font-family: "Segoe UI"; font-size: 16px; }
QMainWindow, QDialog, QScrollArea, QStackedWidget, QWidget#workspace { background: $bg; }
QLabel, QCheckBox, QRadioButton, QSplitter { background: transparent; }
QFrame#sidebar, QWidget#menu, QStatusBar { background: $surface; }
QFrame#sidebar { border: none; border-right: 1px solid $line; }
QFrame#panel, QGroupBox { background: $surface; border: 1px solid $line; border-radius: 13px; }
QGroupBox { margin-top: 13px; padding: 15px 10px 10px; font-weight: 600; }
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 1px 7px;
    background: $surface; border-radius: 5px; }
QFrame#hero {
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 $soft,stop:1 $hero);
    border: 1px solid $line; border-radius: 14px;
}
QLabel#heading { font-size: 28px; font-weight: 700; }
QLabel#headline { font-size: 23px; font-weight: 700; }
QLabel#section { font-size: 18px; font-weight: 600; }
QLabel#title, QLabel#metric, QLabel#error { font-weight: 600; }
QLabel#subtle, QLabel#status { color: $muted; font-size: 14px; }
QLabel#group { color: $muted; font-size: 12px; font-weight: 600; padding: 8px 10px; }
QLabel#mode { color: $green; font-size: 14px; font-weight: 600; }
QLabel#notice { background: $sand; color: $amber; padding: 8px; border-radius: 7px; }
QLabel#ok, QLabel#partial, QLabel#badge { font-size: 13px; font-weight: 600;
    padding: 4px 9px; border-radius: 10px; background: $mint; color: $green; }
QLabel#partial { color: $amber; background: $sand; }
QLabel#badge { color: $accent; background: $soft; }
QLabel#files, QLabel#folders, QLabel#copies { border-radius: 12px; background: $soft; }
QLabel#folders { background: $sand; }
QLabel#copies { background: $lilac; }
QFrame#divider { background: $line; border: none; }
QPushButton {
    background: $surface; border: 1px solid $edge; border-radius: 8px;
    padding: 7px 12px; min-height: 22px; font-weight: 500;
}
QPushButton#nav, QPushButton#link, QPushButton#recent {
    background: transparent; border: 2px solid transparent; text-align: left;
}
QPushButton#nav { padding: 9px; }
QPushButton#recent { padding: 5px 2px; }
QPushButton#link { color: $accent; font-weight: 600; font-size: 14px; padding: 4px 6px; }
QPushButton:hover, QPushButton#nav:hover, QPushButton#link:hover, QPushButton#recent:hover,
QPushButton#nav:checked, QPushButton#theme:checked { background: $soft; color: $accent; }
QPushButton#nav:checked, QPushButton#theme:checked { font-weight: 600; }
QPushButton#theme:checked { border: 2px solid $accent; }
QPushButton:pressed { background: $line; }
QPushButton#primary { background: #235edc; color: white; border-color: #235edc; font-weight: 600; }
QPushButton#primary:hover { background: #184fbc; }
QPushButton:disabled, QPushButton#primary:disabled, QPushButton#link:disabled {
    color: $disabled; background: $bg; border-color: $line; }
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit {
    border: 1px solid $edge; border-radius: 7px; padding: 6px; background: $surface;
}
QComboBox#context { font-size: 14px; padding: 5px; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox::down-arrow { image: url("$arrow"); width: 14px; height: 14px; }
QPushButton#summary { background: transparent; border: 2px solid transparent;
    padding: 0; text-align: left; font-size: 14px; color: $muted; }
QPushButton#summary:hover { color: $accent; text-decoration: underline; }
QPushButton#summary:focus { border-color: $focus; }
QComboBox QAbstractItemView, QMenu { background: $surface; color: $ink;
    selection-background-color: $soft; selection-color: $accent; }
QTreeView, QTableView {
    background: $surface; border: 1px solid $line; border-radius: 9px; gridline-color: $line;
    selection-background-color: $soft; selection-color: $accent; alternate-background-color: $bg;
}
QTreeView::item, QTableView::item { padding: 4px; }
QTreeView::item:selected, QTableView::item:selected { background: $soft; color: $accent; }
QHeaderView::section { background: $bg; color: $muted; border: none;
    border-bottom: 1px solid $line; border-right: 1px solid $line;
    padding: 7px; font-size: 14px; font-weight: 600; }
QScrollArea#pageScroll { border: 2px solid transparent; }
QStatusBar { border-top: 1px solid $line; padding: 3px 10px; }
QStatusBar::item { border: none; }
QProgressBar { border: 1px solid $edge; border-radius: 4px; background: $surface; }
QProgressBar::chunk { background: #235edc; }
QPushButton:focus, QPushButton#nav:focus, QPushButton#recent:focus, QPushButton#link:focus,
QPushButton#theme:focus, QScrollArea#pageScroll:focus, QLineEdit:focus, QComboBox:focus,
QSpinBox:focus, QPlainTextEdit:focus, QTreeView:focus, QTableView:focus, QCheckBox:focus {
    border: 2px solid $focus;
}
QPushButton#primary:focus { border: 2px solid $ink; }
QToolTip { color: $ink; background: $surface; border: 1px solid $line; padding: 5px; }
""")


def apply(app, theme=None):
    if theme is None:
        theme = current_theme()
        app.setStyle("Fusion")
        font = QFont("Segoe UI")
        font.setPixelSize(BASE_PIXELS)
        app.setFont(font)
    colors = THEMES[theme]
    palette = QPalette()
    for role, key in (
        (QPalette.Window, "bg"),
        (QPalette.Base, "surface"),
        (QPalette.AlternateBase, "bg"),
        (QPalette.Button, "surface"),
        (QPalette.Text, "ink"),
        (QPalette.WindowText, "ink"),
        (QPalette.ButtonText, "ink"),
        (QPalette.Highlight, "soft"),
        (QPalette.HighlightedText, "accent"),
        (QPalette.ToolTipBase, "surface"),
        (QPalette.ToolTipText, "ink"),
        (QPalette.PlaceholderText, "muted"),
    ):
        palette.setColor(role, QColor(colors[key]))
    app.setPalette(palette)
    app.setStyleSheet(STYLE.substitute(colors, arrow=(ASSETS / "down.svg").as_posix()))
    app.setProperty("theme", theme)
