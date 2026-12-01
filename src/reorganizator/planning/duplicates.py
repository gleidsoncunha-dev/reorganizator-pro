import re
from collections import Counter, defaultdict, deque
from difflib import SequenceMatcher
from fnmatch import fnmatchcase
from hashlib import sha256
from pathlib import PurePosixPath

import win32file

from ..catalog import transaction
from ..classification.config import Revision, lookup
from ..classification.periods import find_period
from ..classification.service import classification_run
from ..inventory import POLICY_VERSION, protection_reason
from ..windows import local_ntfs, local_path, valid_component, verified_file

_GROUPS = (
    "exata",
    "homonimos_divergentes",
    "nomes_semelhantes",
    "versoes",
    "pastas_possiveis",
    "residuos",
)
_CHUNK = 1024 * 1024
_MAX_BYTES = 4 * 1024**3
_MAX_FILES = 1000


def _checked_path(root, relative):
    parts = relative.split("/")
    if any(
        not valid_component(part)
        or protection_reason(part, directory=index < len(parts) - 1)
        for index, part in enumerate(parts)
    ):
        raise OSError("O caminho não é elegível pela política de exclusões.")
    return root.joinpath(*parts)


def _hashes(db, run, *, calculate, byte_limit, file_limit):
    reading = {
        "bytes": 0,
        "arquivos_tentados": 0,
        "calculados": 0,
        "revalidados": 0,
        "invalidos_ou_indisponiveis": 0,
        "fora_do_limite": 0,
    }
    if run["kind"] != "varredura" or run["policy_version"] != POLICY_VERSION:
        if calculate:
            raise ValueError("O hash exige uma varredura Windows com a política atual.")
        return {}, reading
    root = local_path(run["source"])
    if not local_ntfs(root):
        if calculate:
            raise ValueError("O hash exige uma origem em unidade NTFS local.")
        return {}, reading
    inventory_id = run["inventory_id"]
    verified = {}
    pending_writes = []
    with transaction(db):
        rows = db.execute(
            """
            WITH candidate_sizes AS (
                SELECT size FROM items
                WHERE run_id = ? AND kind = 'arquivo' AND fingerprint IS NOT NULL
                GROUP BY size HAVING count(*) > 1
            )
            SELECT i.path, i.size, i.fingerprint, h.digest, h.fingerprint AS previous
            FROM items AS i
            JOIN candidate_sizes AS candidate ON candidate.size = i.size
            LEFT JOIN file_hashes AS h ON h.inventory_id = i.run_id AND h.path = i.path
            WHERE i.run_id = ? AND i.kind = 'arquivo' AND i.fingerprint IS NOT NULL
                AND i.availability = 'disponivel_local'
                AND (? OR h.digest IS NOT NULL)
            ORDER BY i.size, i.path
            """,
            (inventory_id, inventory_id, calculate),
        )
        for item in rows:
            relative, size, fingerprint, digest, previous = item
            cached = digest is not None and previous == fingerprint
            needs_read = calculate and not cached
            if not (cached or needs_read):
                continue
            if needs_read and (
                reading["arquivos_tentados"] >= file_limit
                or reading["bytes"] + size > byte_limit
            ):
                reading["fora_do_limite"] += 1
                continue
            try:
                path = _checked_path(root, relative)
                with verified_file(
                    path,
                    root,
                    run["root_identity"],
                    fingerprint,
                    read_content=needs_read,
                ) as handle:
                    if needs_read:
                        reading["arquivos_tentados"] += 1
                        hasher = sha256()
                        left = size
                        while left:
                            status, data = win32file.ReadFile(handle, min(left, _CHUNK))
                            reading["bytes"] += len(data)
                            if status or not data:
                                raise OSError("Leitura incompleta durante o hash.")
                            hasher.update(data)
                            left -= len(data)
                        digest = hasher.hexdigest()
            except OSError:
                reading["invalidos_ou_indisponiveis"] += 1
                if previous is not None:
                    pending_writes.append((relative, None, fingerprint))
                continue
            verified[relative] = digest
            if needs_read:
                reading["calculados"] += 1
                pending_writes.append((relative, digest, fingerprint))
            else:
                reading["revalidados"] += 1

        for path, digest, fingerprint in pending_writes:
            if digest is None:
                db.execute(
                    "DELETE FROM file_hashes WHERE inventory_id = ? AND path = ?",
                    (inventory_id, path),
                )
            else:
                db.execute(
                    """
                    INSERT INTO file_hashes (inventory_id, path, algorithm, digest, fingerprint)
                    VALUES (?, ?, 'sha256', ?, ?)
                    ON CONFLICT (inventory_id, path, algorithm) DO UPDATE SET
                      digest = excluded.digest, fingerprint = excluded.fingerprint,
                      checked_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                    """,
                    (inventory_id, path, digest, fingerprint),
                )
    return verified, reading


def _members(rows):
    return [
        {
            "origem": item["path"],
            "cliente": item["client_id"],
            "funcionario": item["employee_id"],
            "bytes": item["size"],
        }
        for item in rows
    ]


def _key(row):
    client = row["client_id"]
    # Itens sem vínculo ficam no próprio ramo ou pasta, sem associação inferida.
    context = client or ("sem-vinculo", row["parent"].partition("/")[0])
    return (
        context,
        row["employee_id"],
        row["department"],
        row["category"],
        row["year"],
        row["competence"],
    )


def _version_pattern(markers):
    terms = [lookup(marker) for marker in markers if lookup(marker)]
    alternatives = [
        *(re.escape(term) for term in sorted(terms, key=len, reverse=True)),
        r"(?:v(?:ersao)?|rev(?:isao)?)\s*[0-9]+",
        r"copia(?:\s+[0-9]+)?",
    ]
    return re.compile(r"\b(?:" + "|".join(alternatives) + r")\b")


def _file_groups(rows, hashes, naming):
    exact, names, families, folders = (defaultdict(list) for _ in range(4))
    recent = defaultdict(lambda: deque(maxlen=24))
    version = _version_pattern(naming.marcadores)
    for row in rows:
        name = row["name"]
        context = _key(row)
        if row["kind"] == "diretorio":
            folders[context, lookup(name)].append(row)
            continue
        suffix = PurePosixPath(name).suffix
        extension = suffix.casefold()
        original_stem = name.removesuffix(suffix) if suffix else name
        stem = lookup(original_stem)
        digest = hashes.get(row["path"])
        if digest is not None:
            exact[row["size"], digest].append(row)
        names[context, name.casefold()].append(row)
        if any(
            fnmatchcase(name.casefold(), pattern.casefold())
            for pattern in naming.residuos
        ):
            yield "residuos", {"itens": _members([row])}

        canonical = stem
        if row["year"] is not None:
            period = find_period(original_stem, [], [stem], "opcional")
            if (
                not period.issues
                and period.filename_match
                and period.year == row["year"]
            ):
                start, end = period.filename_match
                canonical = lookup(f"{original_stem[:start]} {original_stem[end:]}")
        base = " ".join(version.sub(" ", canonical).split())
        if base:
            families[context, extension, row["document_date"], base].append(
                (row, canonical != base)
            )
        # Duas chaves permitem achar pequenas diferenças no começo ou no fim do nome.
        if len(stem) >= 7:
            seen_pairs = set()
            for key in (
                (context, extension, "inicio", stem[:4]),
                (context, extension, "fim", stem[-4:]),
            ):
                for other, other_stem, other_base in recent[key]:
                    if (
                        stem == other_stem
                        or base == other_base
                        or SequenceMatcher(
                            None, stem, other_stem, autojunk=False
                        ).ratio()
                        < 0.86
                    ):
                        continue
                    pair = (other["path"], row["path"])
                    if pair not in seen_pairs:
                        seen_pairs.add(pair)
                        yield "nomes_semelhantes", {"itens": _members([other, row])}
                recent[key].append((row, stem, base))

    for (size, digest), members in exact.items():
        if len(members) > 1:
            clients = {
                item["client_id"] for item in members if item["client_id"] is not None
            }
            yield (
                "exata",
                {
                    "bytes": size,
                    "sha256": digest,
                    "entre_clientes": len(clients) > 1,
                    "itens": _members(members),
                },
            )
    for members in names.values():
        sizes = {item["size"] for item in members if item["size"] is not None}
        digests = {hashes[item["path"]] for item in members if item["path"] in hashes}
        if len(sizes) > 1 or len(digests) > 1:
            reason = "tamanhos_diferentes" if len(sizes) > 1 else "sha256_diferentes"
            yield (
                "homonimos_divergentes",
                {"evidencia": reason, "itens": _members(members)},
            )
        elif len(members) > 1 and any(item["path"] not in hashes for item in members):
            yield (
                "nomes_semelhantes",
                {
                    "evidencia": "mesmo_nome_sem_prova_de_conteudo",
                    "itens": _members(members),
                },
            )
    for candidates in families.values():
        if len(candidates) > 1 and any(marked for _, marked in candidates):
            yield "versoes", {"itens": _members([item for item, _ in candidates])}
    for (_, name), members in folders.items():
        if name and len(members) > 1:
            yield (
                "pastas_possiveis",
                {"evidencia": "nome_no_mesmo_contexto", "itens": _members(members)},
            )


def duplicate_report(
    db,
    classification_id,
    *,
    calculate=False,
    byte_limit=None,
    file_limit=None,
    limit=50,
    page=1,
):
    if not 1 <= limit <= 500 or page < 1:
        raise ValueError("Use uma página positiva e um limite entre 1 e 500 grupos.")
    if calculate:
        byte_limit = 64 * 1024**2 if byte_limit is None else byte_limit
        file_limit = 100 if file_limit is None else file_limit
        if not 1 <= byte_limit <= _MAX_BYTES or not 1 <= file_limit <= _MAX_FILES:
            raise ValueError("Use até 4 GiB e 1.000 arquivos por solicitação de hash.")
    elif byte_limit is not None or file_limit is not None:
        raise ValueError("Informe os limites de leitura com --calcular-hash.")

    run = classification_run(db, classification_id)
    hashes, reading = _hashes(
        db, run, calculate=calculate, byte_limit=byte_limit, file_limit=file_limit
    )
    naming = Revision.model_validate_json(run["snapshot"]).nomenclatura
    rows = db.execute(
        """
        SELECT i.path, i.parent, i.name, i.kind, i.size, s.client_id, s.employee_id, s.category,
               s.department, s.year, s.competence, s.document_date
        FROM suggestions AS s
        JOIN items AS i ON i.run_id = s.inventory_id AND i.path = s.path
        WHERE s.classification_id = ? AND i.kind IN ('arquivo', 'diretorio')
        ORDER BY i.path
        """,
        (classification_id,),
    )
    totals = Counter()
    groups = {kind: [] for kind in _GROUPS}
    first = (page - 1) * limit
    for kind, group in _file_groups(rows, hashes, naming):
        if first <= totals[kind] < first + limit:
            groups[kind].append(group)
        totals[kind] += 1
    return {
        "classificacao_id": classification_id,
        "revisao": run["revision"],
        "leitura": reading,
        "pagina": page,
        "totais": {kind: totals[kind] for kind in _GROUPS},
        "grupos": groups,
    }
