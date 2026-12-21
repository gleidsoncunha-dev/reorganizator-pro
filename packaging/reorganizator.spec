# -*- mode: python ; coding: utf-8 -*-
"""Executáveis Windows x64 da Etapa 8 (PyInstaller, modo onedir).

Gera uma pasta com reorganizator.exe (linha de comando) e
reorganizator-interface.exe (janela), que compartilham o mesmo runtime.
O laboratório de migração fica fora: a 0.1.0 é distribuída sem o fluxo
de migração, como registrado no roadmap.

Use scripts/empacotar.ps1, que prepara o ambiente fixado e confere os
componentes e as licenças depois desta etapa.
"""

import json
import os
import re
import sys

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo,
    StringFileInfo,
    StringStruct,
    StringTable,
    VarFileInfo,
    VarStruct,
    VSVersionInfo,
)

sys.path.insert(0, os.path.join(SPECPATH, "..", "src"))
from reorganizator import __version__  # noqa: E402

NOME = "Reorganizator Pro"
PASTA = "Reorganizator Pro"

# Laboratório de migração com arquivos fictícios. Fica fora do pacote. As
# primitivas de disco de migration_windows entram, porque o executor da 0.2 as usa.
SEM_MIGRACAO = [
    "reorganizator.planning.migration",
    "reorganizator.planning.migration_lab",
]
# Ferramentas de build presentes no ambiente de empacotamento, sem uso em execução.
FERRAMENTAS = ["setuptools", "_distutils_hack", "distutils", "pkg_resources", "packaging"]
EXCLUIDOS = SEM_MIGRACAO + FERRAMENTAS + ["tkinter", "_tkinter", "PySide6.QtNetwork"]


def _numero_windows(versao):
    """0.1.0rc1 -> (0, 1, 0, 0). O Windows aceita só quatro números."""
    partes = [int(re.match(r"\d*", parte).group() or 0) for parte in versao.split(".")]
    return tuple((partes[:3] + [0, 0, 0])[:3]) + (0,)


def _versao(descricao, arquivo):
    numero = _numero_windows(__version__)
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=numero, prodvers=numero),
        kids=[
            StringFileInfo(
                [
                    StringTable(
                        "041604B0",
                        [
                            StringStruct("ProductName", NOME),
                            StringStruct("FileDescription", descricao),
                            StringStruct("FileVersion", __version__),
                            StringStruct("ProductVersion", __version__),
                            StringStruct("OriginalFilename", arquivo),
                            StringStruct("InternalName", arquivo[:-4]),
                        ],
                    )
                ]
            ),
            VarFileInfo([VarStruct("Translation", [0x0416, 1200])]),
        ],
    )


PACOTE = os.path.join(SPECPATH, "..", "src", "reorganizator")
# Migrações e regras padrão, lidas por importlib.resources.
DADOS = [
    (os.path.join(PACOTE, "migrations", "*.sql"), "reorganizator/migrations"),
    (os.path.join(PACOTE, "ui", "*.svg"), "reorganizator/ui"),
    (os.path.join(PACOTE, "config", "*.yaml"), "reorganizator/config"),
]


def _analise(script):
    analise = Analysis(
        [os.path.join(SPECPATH, script)],
        pathex=[os.path.join(SPECPATH, "..", "src")],
        datas=DADOS,
        # O pywintypes importa este módulo em C ao converter datas do Windows.
        hiddenimports=["win32timezone"],
        excludes=EXCLUIDOS,
        noarchive=False,
        optimize=0,
    )
    # O hook do setuptools traz um texto de exemplo que o aplicativo não usa.
    analise.datas = [
        item for item in analise.datas if not item[0].startswith("setuptools")
    ]
    vazados = {nome for nome, _, _ in analise.pure}.intersection(SEM_MIGRACAO)
    if vazados:
        raise SystemExit(f"Módulos de migração no pacote: {sorted(vazados)}")
    return analise


cli = _analise("entrada_cli.py")
interface = _analise("entrada_interface.py")

cli_exe = EXE(
    PYZ(cli.pure),
    cli.scripts,
    [],
    exclude_binaries=True,
    name="reorganizator",
    console=True,
    version=_versao("Reorganizator Pro — linha de comando", "reorganizator.exe"),
    upx=False,
)
interface_exe = EXE(
    PYZ(interface.pure),
    interface.scripts,
    [],
    exclude_binaries=True,
    name="reorganizator-interface",
    icon=os.path.join(SPECPATH, "reorganizator.ico"),
    console=False,
    version=_versao("Reorganizator Pro", "reorganizator-interface.exe"),
    upx=False,
)
COLLECT(
    cli_exe,
    interface_exe,
    cli.binaries + interface.binaries,
    cli.datas + interface.datas,
    name=PASTA,
    upx=False,
)

# Inventário de origem de cada componente, para a conferência de licenças.
componentes = sorted(
    {
        (tipo, nome, origem)
        for analise in (cli, interface)
        for tipo, lista in (
            ("modulo", analise.pure),
            ("binario", analise.binaries),
            ("dado", analise.datas),
        )
        for nome, origem, _ in lista
        if origem
    }
)
with open(os.path.join(workpath, "componentes.json"), "w", encoding="utf-8") as saida:
    json.dump(
        {
            "versao": __version__,
            "python": sys.version.split()[0],
            "prefixo_python": sys.base_prefix,
            "componentes": [
                {"tipo": tipo, "nome": nome, "origem": origem}
                for tipo, nome, origem in componentes
            ],
        },
        saida,
        ensure_ascii=False,
        indent=1,
    )
