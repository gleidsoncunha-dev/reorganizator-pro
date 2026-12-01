"""Ponto de entrada da interface."""

import argparse
import os
import sys
from pathlib import Path

from .. import __version__


def _parser():
    parser = argparse.ArgumentParser(
        prog="reorganizator-interface",
        description="Interface do Reorganizator Pro — inventário, classificação e simulação",
    )
    parser.add_argument(
        "--versao",
        "--version",
        action="version",
        version=f"Reorganizator Pro {__version__}",
    )
    parser.add_argument(
        "--catalogo", type=Path, help="Pasta local protegida do catálogo"
    )
    return parser


def main(argv=None):
    args = _parser().parse_args(argv)
    if sys.platform != "win32":
        print("O Reorganizator Pro requer Windows.", file=sys.stderr)
        return 1

    from PySide6.QtWidgets import QApplication

    from . import style
    from .window import MainWindow

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("Reorganizator Pro")
    app.setApplicationVersion(__version__)
    style.apply(app)
    directory = args.catalogo or Path(os.environ["LOCALAPPDATA"]) / "ReorganizatorPro"
    window = MainWindow(directory)
    window.show()
    return app.exec()
