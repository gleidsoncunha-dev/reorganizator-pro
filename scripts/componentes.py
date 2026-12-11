"""Confere componentes e licenças do executável e monta a pasta de licenças.

Uso, com o Python do ambiente de empacotamento, depois do PyInstaller:

    python scripts/componentes.py <componentes.json> <pasta do executável>

Cada módulo, DLL e arquivo de dados do pacote precisa vir de uma distribuição
conhecida, com a versão e a licença revisadas na tabela COMPONENTES. Arquivos
na pasta do executável sem origem registrada também reprovam a conferência.
Ao atualizar uma dependência, revise a licença e atualize a tabela.
"""

import importlib.metadata
import json
import os
import shutil
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
FONTE = RAIZ / "src" / "reorganizator"
TEXTOS = RAIZ / "packaging" / "licencas"

LGPL = "LGPL-3.0-only (opção entre LGPL-3.0-only, GPL-2.0-only e GPL-3.0-only)"
# Distribuição -> (versão revisada, licença aplicada, observação)
COMPONENTES = {
    "reorganizator-pro": (None, "Proprietária", "Código do próprio aplicativo."),
    "CPython": (
        "3.14.4",
        "PSF-2.0",
        (
            "Interpretador, biblioteca padrão, VC++ runtime e bibliotecas listadas "
            "no LICENSE.txt do Python (OpenSSL, libffi, SQLite, bzip2, xz, zstd, "
            "expat, mpdecimal)."
        ),
    ),
    "pyinstaller": (
        "6.19.0",
        "GPL-2.0-or-later WITH Bootloader-exception",
        (
            "Somente o carregador dos executáveis. A exceção permite distribuir o "
            "aplicativo sob outra licença."
        ),
    ),
    "PySide6_Essentials": ("6.12.1", LGPL, "Qt 6 e PySide6, em DLLs separadas."),
    "shiboken6": ("6.12.1", LGPL, "Suporte de execução do PySide6."),
    "pydantic": ("2.14.4", "MIT", ""),
    "pydantic_core": ("2.50.5", "MIT", ""),
    "annotated-types": ("0.8.0", "MIT", ""),
    "typing_extensions": ("4.16.0", "PSF-2.0", ""),
    "typing-inspection": ("0.4.5", "MIT", ""),
    "PyYAML": ("6.0.4", "MIT", ""),
    "openpyxl": ("3.1.5", "MIT", ""),
    "et_xmlfile": ("2.0.0", "MIT", ""),
    "pywin32": ("312", "PSF-2.0", ""),
}
LICENCA_DECLARADA = {
    "PySide6_Essentials": "LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only",
    "shiboken6": "LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only",
    "pydantic": "MIT",
    "pydantic_core": "MIT",
    "annotated-types": "MIT",
    "typing_extensions": "PSF-2.0",
    "typing-inspection": "MIT",
    "PyYAML": "MIT",
    "openpyxl": "MIT",
    "et_xmlfile": "MIT",
    "pywin32": "PSF",
}
QT_FONTES = "https://download.qt.io/official_releases/QtForPython/"
QT_TERCEIROS = "https://doc.qt.io/qt-6/licenses-used-in-qt.html"


def _chave(caminho):
    return os.path.normcase(os.path.abspath(caminho))


def _mapa_distribuicoes():
    mapa = {}
    for dist in importlib.metadata.distributions():
        for arquivo in dist.files or ():
            mapa[_chave(dist.locate_file(arquivo))] = dist
    return mapa


def _licenca(dist):
    metadados = dist.metadata
    return metadados.get("License-Expression") or metadados.get("License") or ""


def _arquivos_de_licenca(dist):
    for arquivo in dist.files or ():
        partes = [parte.upper() for parte in arquivo.parts]
        if not partes[0].endswith(".DIST-INFO"):
            continue
        nome = partes[-1]
        if nome.startswith("LICENSEREF-QT-COMMERCIAL"):
            continue  # Licença comercial do Qt, que este pacote não usa.
        na_pasta = len(partes) > 2 and partes[1] in ("LICENSES", "SBOMS")
        if na_pasta or nome.startswith(("LICEN", "COPYING", "NOTICE")):
            yield arquivo


def _origem(componente, mapa, prefixo, trabalho, pyinstaller):
    if componente["origem"] == "-":
        # Pacote de namespace, sem arquivo próprio. Vale o dono do nome.
        topo = componente["nome"].split(".")[0]
        donos = {
            dist.metadata["Name"]
            for dist in importlib.metadata.distributions()
            if any(arquivo.parts[0] == topo for arquivo in dist.files or ())
        }
        return donos.pop() if len(donos) == 1 else None
    origem = _chave(componente["origem"])
    if origem.startswith(_chave(FONTE) + os.sep):
        return "reorganizator-pro"
    if origem in mapa:
        return mapa[origem].metadata["Name"]
    if origem.startswith(_chave(prefixo) + os.sep):
        return "CPython"
    if origem == _chave(Path(trabalho) / "base_library.zip"):
        return "CPython"
    if origem.startswith(_chave(pyinstaller) + os.sep):
        return "pyinstaller"
    return None


def conferir(inventario, pasta):
    import PyInstaller

    dados = json.loads(Path(inventario).read_text(encoding="utf-8"))
    pasta = Path(pasta)
    interno = pasta / "_internal"
    mapa = _mapa_distribuicoes()
    falhas = []
    por_dist = {}
    destinos = {"base_library.zip"}
    for componente in dados["componentes"]:
        nome = _origem(
            componente,
            mapa,
            dados["prefixo_python"],
            Path(inventario).parent,
            Path(PyInstaller.__file__).parent,
        )
        if nome is None:
            falhas.append(f"origem desconhecida: {componente['origem']}")
            continue
        por_dist.setdefault(nome, []).append(componente)
        if componente["tipo"] != "modulo":
            destinos.add(os.path.normcase(componente["nome"]))
    if dados["python"] != COMPONENTES["CPython"][0]:
        falhas.append(f"CPython {dados['python']} sem revisão de licença")

    esperados = {"reorganizator.exe", "reorganizator-interface.exe", "_internal"}
    for item in pasta.iterdir():
        if item.name not in esperados | {"licencas", "Manual.html"}:
            falhas.append(f"item inesperado na pasta do executável: {item.name}")
    for arquivo in interno.rglob("*"):
        if arquivo.is_file():
            relativo = os.path.normcase(str(arquivo.relative_to(interno)))
            if relativo not in destinos:
                falhas.append(f"arquivo sem origem registrada: {relativo}")

    distribuicoes = {}
    for nome in sorted(por_dist, key=str.lower):
        if nome not in COMPONENTES:
            falhas.append(f"componente sem revisão de licença: {nome}")
            continue
        if nome in ("reorganizator-pro", "CPython"):
            continue
        dist = importlib.metadata.distribution(nome)
        distribuicoes[nome] = dist
        revisada = COMPONENTES[nome][0]
        if dist.version != revisada:
            falhas.append(f"{nome} {dist.version} difere da versão revisada {revisada}")
        declarada = LICENCA_DECLARADA.get(nome)
        if declarada is not None and _licenca(dist) != declarada:
            falhas.append(f"{nome}: licença declarada mudou para {_licenca(dist)!r}")
        if nome != "pyinstaller" and not any(_arquivos_de_licenca(dist)):
            falhas.append(f"{nome}: nenhum arquivo de licença na distribuição")
    return dados, por_dist, distribuicoes, falhas


def montar(dados, por_dist, distribuicoes, pasta):
    destino = Path(pasta) / "licencas"
    if destino.exists():
        shutil.rmtree(destino)
    destino.mkdir()
    for nome, dist in distribuicoes.items():
        alvo = destino / f"{nome}-{dist.version}"
        for arquivo in _arquivos_de_licenca(dist):
            copia = alvo.joinpath(*arquivo.parts[1:])
            copia.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(dist.locate_file(arquivo), copia)
    python = destino / f"CPython-{dados['python']}"
    python.mkdir()
    shutil.copyfile(
        Path(dados["prefixo_python"]) / "LICENSE.txt", python / "LICENSE.txt"
    )
    for texto in ("LGPL-3.0.txt", "GPL-3.0.txt"):
        shutil.copyfile(TEXTOS / texto, destino / texto)

    linhas = []
    for nome in sorted(por_dist, key=str.lower):
        versao = dados["python"] if nome == "CPython" else None
        if nome in distribuicoes:
            versao = distribuicoes[nome].version
        if nome == "reorganizator-pro":
            versao = dados["versao"]
        _, licenca, nota = COMPONENTES[nome]
        linhas.append(
            {
                "componente": nome,
                "versao": versao,
                "licenca": licenca,
                "arquivos": len(por_dist[nome]),
                "observacao": nota,
            }
        )
    (destino / "componentes.json").write_text(
        json.dumps(linhas, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    tabela = "\n".join(
        f"| {item['componente']} | {item['versao']} | {item['licenca']} "
        f"| {item['arquivos']} | {item['observacao']} |"
        for item in linhas
    )
    (destino / "LEIA-ME.md").write_text(
        f"""# Componentes de terceiros do Reorganizator Pro {dados["versao"]}

Este pacote contém os componentes abaixo. Os textos das licenças estão nas
subpastas desta pasta, com o nome e a versão de cada componente.

| Componente | Versão | Licença | Arquivos | Observação |
|---|---|---|---|---|
{tabela}

## Qt e PySide6

O Qt 6 e o PySide6 são usados sob a GNU Lesser General Public License
versão 3 (`LGPL-3.0.txt`), que incorpora a GNU General Public License
versão 3 (`GPL-3.0.txt`). As bibliotecas ficam como DLLs separadas em
`_internal\\PySide6` e `_internal\\shiboken6`, sem modificação. Você pode
substituí-las por versões compatíveis que você mesmo compilar.

O código-fonte correspondente do PySide6 e do Qt está em {QT_FONTES}.
Se precisar de uma cópia, peça ao responsável pela distribuição deste
aplicativo. As licenças de componentes de terceiros embutidos nas
bibliotecas do Qt estão listadas em {QT_TERCEIROS}. As listas de materiais
(SBOM) publicadas com o PySide6 e o shiboken6 estão nas pastas desses
componentes.
""",
        encoding="utf-8",
    )
    return linhas


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    dados, por_dist, distribuicoes, falhas = conferir(*argv)
    if falhas:
        print("Conferência de componentes reprovada:", file=sys.stderr)
        for falha in falhas:
            print(f"- {falha}", file=sys.stderr)
        return 1
    linhas = montar(dados, por_dist, distribuicoes, argv[1])
    sys.stdout.reconfigure(encoding="utf-8")
    json.dump(linhas, sys.stdout, ensure_ascii=False, indent=1)
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
