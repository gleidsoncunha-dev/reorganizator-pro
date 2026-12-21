"""Ícones vetoriais do aplicativo, renderizados pelo próprio Qt."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

ASSETS = Path(__file__).parent
PATHS = {
    "home": "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
    "folder": "M2 7V5q0-1 2-1h5l3 3h8q2 0 2 2v9q0 2-2 2H4q-2 0-2-2ZM2 10h20",
    "scan": "M8 3H5q-2 0-2 2v3m13-5h3q2 0 2 2v3M3 16v3q0 2 2 2h3m8 0h3q2 0 2-2v-3M2 12h20M7 8h10M7 16h10",
    "tag": "M3 4q0-1 1-1h8l9 9q1 1 0 2l-7 7q-1 1-2 0l-9-9ZM8 7a1 1 0 1 0 .01 0",
    "copy": "M10 8h9q2 0 2 2v9q0 2-2 2h-9q-2 0-2-2v-9q0-2 2-2ZM16 5q0-2-2-2H5q-2 0-2 2v9q0 2 2 2",
    "plan": "M5 6h1m3 0h11M5 12h1m3 0h11M5 18h1m3 0h11",
    "play": "M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 1 1 19 0ZM10 8l6 4-6 4z",
    "check": "M8 4H6a2 2 0 0 0-2 2v14q0 2 2 2h12q2 0 2-2V6a2 2 0 0 0-2-2h-2M8 2h8v5H8zm0 12 3 3 5-6",
    "gear": "m9 4 1-2h4l1 2 2 1 2-.2 2 3.5-1.3 2v3.4L21 16l-2 3-2-.3-2 1-1 2.3h-4l-1-2.3-2-1-2 .3-2-3 1.3-2.3v-3.4L3 8.3l2-3.5L7 5ZM15.5 12a3.5 3.5 0 1 0-7 0 3.5 3.5 0 1 0 7 0",
    "plus": "M12 4v16M4 12h16",
    "arrow": "M4 12h16m-7-7 7 7-7 7",
    "shield": "M12 2c3 2 6 3 9 3 0 9-1 13-9 17C4 18 3 14 3 5c3 0 6-1 9-3Zm-4 10 3 3 5-6",
    "db": "M3 6a9 3.5 0 1 1 18 0 9 3.5 0 1 1-18 0v12a9 3.5 0 0 0 18 0V6M3 12a9 3.5 0 0 0 18 0",
    "file": "M6 2h8l5 5v14q0 1-1 1H6q-1 0-1-1V3q0-1 1-1Zm7 0v6h6M9 12h6m-6 4h6",
    "compare": "M3 8h17m-5-5 5 5-5 5M21 16H4m5-5-5 5 5 5",
    "upload": "M4 15v5h16v-5M12 3v12M6 9l6-6 6 6",
    "lock": "M5 10h14v11H5zM8 10V7a4 4 0 1 1 8 0v3m-4 5v2",
}


def icon(name, color="#4977be", active=None):
    result = QIcon()
    for state, ink in ((QIcon.Off, color), (QIcon.On, active or color)):
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
            f'fill="none" stroke="{ink}" stroke-width="1.8" '
            f'stroke-linecap="round" stroke-linejoin="round"><path d="{PATHS[name]}"/></svg>'
        )
        pixmap = QPixmap(48, 48)
        pixmap.fill(Qt.transparent)
        with QPainter(pixmap) as painter:
            QSvgRenderer(svg.encode()).render(painter)
        result.addPixmap(pixmap, QIcon.Normal, state)
    return result
