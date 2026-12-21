"""Ponto de entrada da interface."""

import argparse
import os
import sys
from pathlib import Path

from .. import __version__

WINDOWS_APP_ID = "MyUbbe.ReorganizatorPro.Desktop"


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

    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication
    from win32com.shell import shell

    from . import style
    from .icons import ASSETS
    from .window import MainWindow

    # Antes de criar janelas, separe o grupo da barra de tarefas do pythonw.exe.
    shell.SetCurrentProcessExplicitAppUserModelID(WINDOWS_APP_ID)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("Reorganizator Pro")
    app.setApplicationVersion(__version__)
    app.setWindowIcon(QIcon(str(ASSETS / "logo.svg")))
    style.apply(app)
    directory = args.catalogo or Path(os.environ["LOCALAPPDATA"]) / "ReorganizatorPro"
    window = MainWindow(directory)
    window.show()
    return app.exec()
