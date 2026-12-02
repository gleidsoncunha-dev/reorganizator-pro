"""Regras de caminho do Windows usadas pela simulação, sem acesso ao disco."""

import os
import re
import unicodedata

from ..inventory import protection_reason

# Política inicial conservadora: MAX_PATH sem o terminador nulo e o limite de
# componente do NTFS, ambos medidos em unidades UTF-16.
MAX_PATH_UNITS = 259
MAX_SEGMENT_UNITS = 255

_ABSOLUTE = re.compile(r"^(?:[\\/]|[A-Za-z]:)")
_INVALID = re.compile(r'[<>"/\\|?*\x00-\x1f]')


def utf16_units(text):
    return len(text.encode("utf-16-le")) // 2


def windows_key(path):
    """Chave de comparação sem diferenciar caixa, como o Win32 em nomes NTFS.

    O Windows converte cada unidade para maiúscula, sem normalização Unicode e
    sem expandir caracteres como ``ß``.
    """
    return "".join(upper if len(upper := char.upper()) == 1 else char for char in path)


def loose_key(path):
    """Chave tolerante usada apenas como alerta complementar."""
    return unicodedata.normalize("NFKC", path).casefold()


def join(root, relative):
    return root.rstrip("\\") + "\\" + relative.replace("/", "\\")


def ancestors(relative):
    parts = relative.split("/")
    return ["/".join(parts[:end]) for end in range(1, len(parts))]


def component_problem(part, *, directory):
    if part == "..":
        return "travessia_fora_da_raiz"
    if part in ("", "."):
        return "componente_vazio"
    if ":" in part:
        return "fluxo_alternativo_ntfs"
    if _INVALID.search(part):
        return "caractere_invalido"
    if os.path.isreserved(part):
        return "nome_reservado_windows"
    if utf16_units(part) > MAX_SEGMENT_UNITS:
        return "segmento_longo"
    if protection_reason(part, directory=directory):
        return "politica_de_exclusao"
    return None


def target_problems(target):
    if _ABSOLUTE.match(target):
        return ["caminho_absoluto_ou_dispositivo"]
    parts = target.split("/")
    problems = (
        component_problem(part, directory=index < len(parts) - 1)
        for index, part in enumerate(parts)
    )
    return list(dict.fromkeys(problem for problem in problems if problem))


def is_protected(relative):
    parts = relative.split("/")
    return any(
        protection_reason(part, directory=index < len(parts) - 1)
        for index, part in enumerate(parts)
    )
