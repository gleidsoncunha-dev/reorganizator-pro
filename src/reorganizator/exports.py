"""Exportação local do plano simulado em CSV, JSON e XLSX."""

import csv
import json
import os
from contextlib import suppress

import win32con

from .catalog import transaction
from .inventory import protection_reason
from .planning.paths import is_protected
from .planning.simulation import _summary, catalog_directory, operation_rows
from .windows import (
    create_private_directory,
    current_user_sid,
    directory_handle,
    local_path,
    path_handle,
    verify_private_permissions,
    windows_key,
)

FORMATS = ("csv", "json", "xlsx")
COLUMNS = (
    "plano_id",
    "revisao_plano",
    "fonte",
    "verificacao",
    "revisao_regras",
    "operacao",
    "origem",
    "destino",
    "destino_proposto",
    "ajustado",
    "tipo",
    "bytes",
    "situacao",
    "decisao",
    "bloqueios",
    "riscos",
    "dependencias",
    "categoria",
    "cliente",
    "codigo_cliente",
    "funcionario",
    "departamento",
    "exercicio",
    "competencia",
    "confianca",
    "estado_sugestao",
    "revisao_proposta",
    "evidencias",
)
PROTECTED = "[protegido]"
UNKNOWN = "desconhecido"
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n")
_XLSX_CELL_LIMIT = 32767
_BATCH = 1000


def neutralize(value):
    """Impede que planilhas interpretem texto como fórmula."""
    if isinstance(value, str) and value.startswith(_FORMULA_PREFIXES):
        return "'" + value
    return value


def _redact(path):
    if path is None:
        return None
    parts = path.split("/")
    return "/".join(
        PROTECTED if protection_reason(part, directory=index < len(parts) - 1) else part
        for index, part in enumerate(parts)
    )


def _records(db, plan_id, summary):
    after = 0
    while True:
        rows = operation_rows(db, plan_id, after=after, limit=_BATCH)
        if not rows:
            return
        for row in rows:
            yield {
                "plano_id": plan_id,
                "revisao_plano": summary["revisao_plano"],
                "fonte": summary["fonte"],
                "verificacao": summary["verificacao"],
                "revisao_regras": summary["revisao_regras"],
                **row,
                "origem": _redact(row["origem"]),
                "destino": _redact(row["destino"]),
                "destino_proposto": _redact(row["destino_proposto"]),
                "dependencias": [_redact(item) for item in row["dependencias"]],
            }
        after = rows[-1]["operacao"]


def _flat(record):
    values = []
    for column in COLUMNS:
        value = record[column]
        if column == "bytes" and value is None and record["tipo"] == "arquivo":
            value = UNKNOWN
        elif column in ("bloqueios", "riscos"):
            value = "; ".join(
                entry["motivo"]
                + (
                    f" (operação {entry['operacao_relacionada']})"
                    if "operacao_relacionada" in entry
                    else ""
                )
                for entry in value
            )
        elif column == "dependencias":
            value = "; ".join(value)
        elif column == "evidencias":
            value = json.dumps(value, ensure_ascii=False)
        elif isinstance(value, bool):
            value = "sim" if value else "nao"
        values.append(neutralize(value))
    return values


def _write_csv(stream, records):
    writer = csv.writer(stream, lineterminator="\r\n")
    writer.writerow(COLUMNS)
    count = 0
    for record in records:
        writer.writerow("" if value is None else value for value in _flat(record))
        count += 1
    return count


def _write_json(stream, summary, records):
    stream.write('{\n"plano": ')
    json.dump(summary, stream, ensure_ascii=False)
    stream.write(',\n"operacoes": [')
    count = 0
    for record in records:
        stream.write(",\n" if count else "\n")
        json.dump(record, stream, ensure_ascii=False)
        count += 1
    stream.write("\n]\n}\n")
    return count


def _write_xlsx(stream, summary, records):
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

    def cell(value):
        if not isinstance(value, str):
            return value
        value = ILLEGAL_CHARACTERS_RE.sub("", value)
        if len(value) > _XLSX_CELL_LIMIT:
            value = value[: _XLSX_CELL_LIMIT - 12] + " [truncado]"
        return neutralize(value)

    workbook = Workbook(write_only=True)
    overview = workbook.create_sheet("Resumo")
    overview.append(["campo", "valor"])
    for field, value in summary.items():
        if isinstance(value, dict):
            value = json.dumps(value, ensure_ascii=False)
        overview.append([field, cell("" if value is None else value)])
    sheet = workbook.create_sheet("Operacoes")
    sheet.append(list(COLUMNS))
    count = 0
    for record in records:
        sheet.append([cell(value) for value in _flat(record)])
        count += 1
    workbook.save(stream)
    return count


def _output_path(db, plan, kind, output):
    catalog = catalog_directory(db)
    if output is None:
        directory = catalog / "exportacoes"
        token = plan["revisao_plano"]
        name = f"plano-{plan['plano_id']}-{token}.{kind}"
    else:
        path = local_path(output)
        directory, name = path.parent, path.name
        if path.suffix.casefold() != f".{kind}":
            raise ValueError("A extensão do arquivo de saída não confere com o tipo.")
    directory = local_path(directory)
    if any((parent / ".git").exists() for parent in (directory, *directory.parents)):
        raise ValueError("Escolha uma pasta de exportação fora de repositórios Git.")
    if any(is_protected(part) for part in directory.parts[1:]) or is_protected(name):
        raise ValueError("A saída escolhida está em um caminho protegido.")
    folded = windows_key(str(directory)).rstrip("\\") + "\\"
    for root in (plan["raiz_origem"], plan["raiz_destino"]):
        root_key = windows_key(root).rstrip("\\") + "\\"
        if folded.startswith(root_key) or root_key.startswith(folded):
            raise ValueError("Grave a exportação fora das raízes de origem e destino.")
    return directory, name


def export_plan(db, plan_id, kind, output=None):
    if kind not in FORMATS:
        raise ValueError("Tipo de exportação inválido.")
    with transaction(db, write=False):
        summary = _summary(db, plan_id)
    directory, name = _output_path(db, summary, kind, output)
    user_sid = current_user_sid()
    create_private_directory(directory, user_sid)
    final = directory / name
    temporary = directory / f".{name}.{os.getpid()}.parcial"
    created = False
    try:
        with directory_handle(directory, win32con.READ_CONTROL) as (handle, _):
            try:
                verify_private_permissions(handle, user_sid, directory=True)
            except PermissionError:
                raise ValueError(
                    "Use uma pasta de exportação com permissões privadas, "
                    "como a pasta padrão do catálogo."
                ) from None
            if final.exists():
                raise FileExistsError(
                    "O arquivo de saída já existe e não será substituído."
                )
            with (
                open(temporary, "xb") as raw,
                path_handle(temporary, win32con.READ_CONTROL) as (file_handle, _),
            ):
                created = True
                verify_private_permissions(file_handle, user_sid)
                with transaction(db, write=False):
                    summary = _summary(db, plan_id)
                    records = _records(db, plan_id, summary)
                    if kind == "xlsx":
                        count = _write_xlsx(raw, summary, records)
                    else:
                        with open(
                            raw.fileno(),
                            "w",
                            encoding="utf-8-sig" if kind == "csv" else "utf-8",
                            newline="",
                            closefd=False,
                        ) as text:
                            count = (
                                _write_csv(text, records)
                                if kind == "csv"
                                else _write_json(text, summary, records)
                            )
        # O handle da pasta nega escrita compartilhada e precisa estar fechado.
        # Renomear não substitui um arquivo criado durante a exportação.
        os.rename(temporary, final)
    except BaseException:
        if created:
            with suppress(OSError):
                temporary.unlink()
        raise
    return {
        "plano_id": plan_id,
        "revisao_plano": summary["revisao_plano"],
        "formato": kind,
        "arquivo": str(final),
        "operacoes": count,
        "aviso": "Exportação local. Os caminhos destinam-se à revisão interna.",
    }
