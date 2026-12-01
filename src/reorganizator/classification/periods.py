import re
from dataclasses import dataclass, field
from datetime import date
from itertools import pairwise

_YEAR = r"(?:19|20|21)[0-9]{2}"
_SEP = r"[-_. ]"
_MONTH_NAMES = {
    name: number
    for number, names in enumerate(
        (
            "jan janeiro",
            "fev fevereiro",
            "mar marco",
            "abr abril",
            "mai maio",
            "jun junho",
            "jul julho",
            "ago agosto",
            "set setembro",
            "out outubro",
            "nov novembro",
            "dez dezembro",
        ),
        1,
    )
    for name in names.split()
}
_MONTH_PATTERN = "|".join(sorted(_MONTH_NAMES, key=len, reverse=True))
_YEAR_FOLDER = re.compile(rf"(?:exerc[íi]cio\s+|ano\s+)?({_YEAR})", re.IGNORECASE)
_PERIOD = re.compile(
    rf"(?<![A-Za-z0-9])(?:"
    rf"(?P<iso>(?P<iy>{_YEAR}){_SEP}(?P<im>[0-9]{{1,2}}){_SEP}(?P<iday>[0-9]{{1,2}}))"
    rf"|(?P<br>(?P<bday>[0-9]{{1,2}}){_SEP}(?P<bm>[0-9]{{1,2}}){_SEP}(?P<by>{_YEAR}))"
    rf"|(?P<ym>(?P<yy>{_YEAR}){_SEP}(?P<mm>[0-9]{{1,2}}))"
    rf"|(?P<my>(?P<m>[0-9]{{1,2}}){_SEP}(?P<y>{_YEAR}))"
    rf"|(?P<word>(?P<month_name>{_MONTH_PATTERN}|março){_SEP}(?P<wy>{_YEAR}))"
    rf"|(?P<year>{_YEAR}))(?![A-Za-z0-9])",
    re.IGNORECASE,
)
_INSTALLMENTS = {
    "primeira": re.compile(r"\b(?:1\s*[ao]?|primeira|adiantamento)\s+parcela\b"),
    "segunda": re.compile(r"\b(?:2\s*[ao]?|segunda)\s+parcela\b"),
    "encargos": re.compile(r"\bencargos\b"),
}
DESCRIPTOR_SEPARATOR = re.compile(r"\s+[-–—]\s+")


@dataclass
class Period:
    year: int | None = None
    competence: str | None = None
    document_date: str | None = None
    installment: str | None = None
    issues: list[str] = field(default_factory=list)
    filename_match: tuple[int, int] | None = None


def _pieces(match):
    if match["iso"]:
        return int(match["iy"]), int(match["im"]), int(match["iday"])
    if match["br"]:
        return int(match["by"]), int(match["bm"]), int(match["bday"])
    if match["ym"]:
        return int(match["yy"]), int(match["mm"]), None
    if match["my"]:
        return int(match["y"]), int(match["m"]), None
    if match["word"]:
        month = match["month_name"].lower().replace("ç", "c")
        return int(match["wy"]), _MONTH_NAMES[month], None
    return int(match["year"]), None, None


def _period_hints(stem, parents, include_leaf_month):
    for position, segment in enumerate([stem, *parents]):
        for match in _PERIOD.finditer(segment):
            if (
                position
                and match["year"]
                and not re.fullmatch(
                    r"(?:exerc[íi]cio\s+|ano\s+|compet[êe]ncia\s+)?"
                    + re.escape(match.group())
                    + r"(?:\s+-\s+.*)?",
                    segment.strip(),
                    re.IGNORECASE,
                )
            ):
                continue
            year, month, day = _pieces(match)
            yield year, month, day, None if position else match.span()
    folders = [*parents, stem] if include_leaf_month else parents
    for previous, current in pairwise(folders):
        anchor = _YEAR_FOLDER.fullmatch(previous.strip())
        if not anchor:
            continue
        value = current.strip().lower().replace("ç", "c")
        month = (
            int(value)
            if re.fullmatch(r"[0-9]{1,2}", value)
            else _MONTH_NAMES.get(value)
        )
        if month is not None:
            yield int(anchor[1]), month, None, None


def document_descriptors(value):
    text = _PERIOD.sub(" ", value)
    return (part.strip(" -–—_.") for part in DESCRIPTOR_SEPARATOR.split(text))


def find_period(stem, parents, normalized_parts, mode, *, include_leaf_month=False):
    result = Period()
    years, months, dates = set(), set(), set()
    filename_matches = []
    for year, month, day, span in _period_hints(stem, parents, include_leaf_month):
        if month == 13 and day is None:
            if mode != "decimo":
                result.issues.append("mes_13_sem_contexto_de_decimo_terceiro")
                continue
            month = None
        if month is not None:
            try:
                actual = date(year, month, day if day is not None else 1)
            except ValueError:
                result.issues.append("data_invalida")
                continue
            months.add(actual.strftime("%Y-%m"))
            if day is not None and span is not None:
                dates.add(actual.isoformat())
        years.add(year)
        if span is not None:
            filename_matches.append(span)

    if len(years) > 1 or len(months) > 1 or len(dates) > 1:
        result.issues.append("periodos_divergentes")
    result.year = next(iter(years)) if len(years) == 1 else None
    if mode == "anual" and months:
        result.issues.append("periodo_mensal_em_regra_anual")
    if mode == "decimo" and months:
        result.issues.append("periodo_mensal_em_decimo_terceiro")
    if mode in ("mensal", "opcional"):
        result.competence = next(iter(months)) if len(months) == 1 else None
        result.document_date = next(iter(dates)) if len(dates) == 1 else None
    if mode == "mensal" and not result.competence:
        result.issues.append("competencia_nao_confirmada")
    if mode in ("anual", "decimo") and not result.year:
        result.issues.append("exercicio_nao_confirmado")
    if mode == "decimo":
        installments = {
            part
            for part, pattern in _INSTALLMENTS.items()
            if any(pattern.search(segment) for segment in normalized_parts)
        }
        if len(installments) == 1:
            result.installment = next(iter(installments))
        elif len(installments) > 1:
            result.issues.append("parcelas_divergentes")
        else:
            result.issues.append("parcela_nao_confirmada")
    if len(filename_matches) == 1:
        result.filename_match = filename_matches[0]
    return result


def suggested_name(name, stem, suffix, period, *, file_match):
    token = period.document_date or period.competence or period.year
    if not file_match or token is None:
        return name
    descriptor = stem
    if period.filename_match:
        start, end = period.filename_match
        if start == 0:
            descriptor = stem[end:].strip(" -–_.")
        elif end == len(stem):
            descriptor = stem[:start].strip(" -–_.")
        else:
            return name
    return f"{token} - {descriptor}{suffix}" if descriptor else name
