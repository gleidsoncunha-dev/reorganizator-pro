"""Converte o MANUAL.md em HTML para o instalador.

Uso, com o Python do ambiente de empacotamento:

    python scripts/manual.py <MANUAL.md> <Manual.html>

Usa o leitor de Markdown do próprio Qt, que já faz parte do pacote.
"""

import html
import os
import re
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

BLOCOS = re.compile(r'<(h[1-6]|p|ul|ol|li|table|tr|td|th|pre)( [^>]*)? style="[^"]*"')

ESTILO = """
body { font-family: "Segoe UI", sans-serif; font-size: 100%; line-height: 1.5;
       max-width: 46rem; margin: 2rem auto; padding: 0 1rem; color: #111; }
h1, h2, h3 { line-height: 1.25; }
table { border-collapse: collapse; }
td, th { border: 1px solid #999; padding: 0.25rem 0.5rem; vertical-align: top; }
pre { background: #f2f2f2; padding: 0.75rem; overflow-x: auto; }
code { font-family: Consolas, monospace; }
"""


def converter(origem, destino):
    from PySide6.QtGui import QGuiApplication, QTextDocument

    app = QGuiApplication.instance() or QGuiApplication([])
    documento = QTextDocument()
    texto = Path(origem).read_text(encoding="utf-8")
    documento.setMarkdown(texto)
    corpo = documento.toHtml()
    inicio = corpo.index("<body")
    inicio = corpo.index(">", inicio) + 1
    fim = corpo.rindex("</body>")
    # O Qt fixa margens em cada bloco. O estilo da página cuida disso.
    corpo = corpo[:inicio] + BLOCOS.sub(r"<\1", corpo[inicio:fim]) + corpo[fim:]
    fim = corpo.rindex("</body>")
    titulo = html.escape(texto.splitlines()[0].lstrip("# ").strip())
    Path(destino).write_text(
        '<!DOCTYPE html>\n<html lang="pt-BR"><head><meta charset="utf-8">'
        f"<title>{titulo}</title><style>{ESTILO}</style></head>"
        f"<body>{corpo[inicio:fim]}</body></html>\n",
        encoding="utf-8",
    )
    del app


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__, file=sys.stderr)
        raise SystemExit(2)
    converter(*sys.argv[1:])
