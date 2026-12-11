"""Conferência de transferência (SPEC §8.8, EXE-06).

Responde se tudo o que estava na origem chegou ao destino. Nenhuma função deste
módulo cria, move, altera ou exclui itens. A comparação usa varreduras
encerradas do catálogo e só lê conteúdo para o SHA-256, sob demanda, com
orçamento, e apenas de arquivos com conteúdo local cuja impressão digital ainda
é a da varredura.

Dois modos:

- ``pastas``: o operador escolhe origem e destino, por exemplo uma cópia feita
  à mão. Os arquivos são emparelhados pelo caminho relativo e, para o que não
  emparelhar, por tamanho e SHA-256 em qualquer lugar do destino. "Presente
  igual" exige o SHA-256 igual dos dois lados.
- ``lote``: depois de um lote, novas varreduras das raízes do plano conferem,
  para cada escrita confirmada no journal, o item no destino com a mesma
  identidade ou o mesmo SHA-256 e a ausência na origem. Itens que continuam nas
  pastas de onde o lote tirou algo aparecem como "ficou para trás".

Quando falta evidência (orçamento de leitura, arquivo sem conteúdo local,
listagem que falhou), o item fica ``nao_conferido``. A conferência nunca deduz
"presente igual" de nome, tamanho ou data.
"""

import json
from collections import Counter, defaultdict
from hashlib import sha256

import win32file

from .catalog import transaction
from .inventory import POLICY_VERSION, protection_reason, resume_scan, start_scan
from .planning.migration_windows import is_absent, stable_identity
from .windows import (
    UnsafePathError,
    local_ntfs,
    local_path,
    valid_component,
    verified_file,
    windows_key,
)

MODES = ("pastas", "lote")
RESULTS = (
    "presente_igual",
    "presente_diferente",
    "ausente_no_destino",
    "so_no_destino",
    "ficou_para_tras",
    "origem_ainda_presente",
    "na_lixeira",
    "nao_conferido",
)
# Resultados que exigem atenção do operador.
PROBLEMS = (
    "presente_diferente",
    "ausente_no_destino",
    "ficou_para_tras",
    "origem_ainda_presente",
)
DEFAULT_BYTES = 4 * 1024**3
DEFAULT_FILES = 5000
NOTICE = (
    "Conferência somente leitura: nenhum arquivo ou pasta foi criado, movido, "
    "alterado ou excluído."
)
_CHUNK = 1024 * 1024
_MOVES = ("mover_arquivo", "mover_pasta", "transferir_arquivo")
_DELETES = ("excluir_arquivo", "excluir_pasta_vazia")


# Caminhos -----------------------------------------------------------------------


def relative_to(path, root):
    """Caminho relativo com ``/`` se ``path`` está em ``root``, senão ``None``.

    A comparação não diferencia caixa, como o Windows. ``windows_key`` mantém o
    comprimento de cada caractere, então o corte vale para o texto original.
    """
    path = str(local_path(path)).rstrip("\\")
    base = windows_key(str(local_path(root))).rstrip("\\")
    key = windows_key(path)
    if key == base:
        return ""
    if key.startswith(base + "\\"):
        return path[len(base) + 1 :].replace("\\", "/")
    return None


def _join(prefix, relative):
    return f"{prefix}/{relative}" if prefix and relative else prefix or relative


def _parent(relative):
    return relative.rpartition("/")[0]


def _checked_path(root, relative):
    parts = relative.split("/")
    if any(
        not valid_component(part)
        or protection_reason(part, directory=index < len(parts) - 1)
        for index, part in enumerate(parts)
    ):
        raise UnsafePathError("O caminho não é elegível pela política de exclusões.")
    return root.joinpath(*parts)


# Varreduras ---------------------------------------------------------------------


def _run(db, run_id):
    run = db.execute("SELECT * FROM scan_runs WHERE id = ?", (run_id,)).fetchone()
    if run is None or run["kind"] != "varredura":
        raise ValueError(f"A varredura {run_id} não existe.")
    if run["status"] not in ("completo", "parcial") or not run["root_identity"]:
        raise ValueError(f"A varredura {run_id} ainda não terminou.")
    if run["policy_version"] != POLICY_VERSION:
        raise ValueError(
            f"A varredura {run_id} usa uma política de exclusões anterior. "
            "Varra de novo."
        )
    return run


class _Tree:
    """Itens de uma varredura indexados pela chave do Windows."""

    def __init__(self, db, run):
        self.run = run
        self.items = db.execute(
            """
            SELECT path, parent, name, kind, size, fingerprint, availability, empty
            FROM items WHERE run_id = ? ORDER BY path
            """,
            (run["id"],),
        ).fetchall()
        self.by_key = {windows_key(item["path"]): item for item in self.items}
        self.listed = {
            windows_key(row["path"])
            for row in db.execute(
                "SELECT path FROM scan_listings WHERE run_id = ?", (run["id"],)
            )
        }
        self._children = None

    def get(self, relative):
        return self.by_key.get(windows_key(relative))

    def absent(self, relative):
        """Ausência confirmada: a pasta mãe foi listada e o item não estava nela."""
        return (
            self.get(relative) is None and windows_key(_parent(relative)) in self.listed
        )

    def children(self, relative):
        if self._children is None:
            self._children = defaultdict(list)
            for item in self.items:
                self._children[windows_key(item["parent"])].append(item)
        return self._children.get(windows_key(relative), [])


def _coverage(db, run):
    counts = {"exclusoes": {}, "erros": {}}
    for row in db.execute(
        "SELECT category, reason, total FROM scan_counts WHERE run_id = ? ORDER BY reason",
        (run["id"],),
    ):
        counts[row["category"]][row["reason"]] = row["total"]
    return {
        "varredura_id": run["id"],
        "raiz": run["source"],
        "estado": run["status"],
        "iniciada_em": run["started_at"],
        "fora_da_conferencia": counts["exclusoes"],
        "erros_de_leitura": counts["erros"],
    }


# Hash sob demanda ---------------------------------------------------------------


class _Hasher:
    """SHA-256 com orçamento, reaproveitando o hash da mesma impressão digital."""

    def __init__(self, db, byte_limit, file_limit):
        if byte_limit < 0 or file_limit < 0:
            raise ValueError("Use limites de leitura não negativos.")
        self.db = db
        self.byte_limit = byte_limit
        self.file_limit = file_limit
        self.reading = {
            "limite_bytes": byte_limit,
            "limite_arquivos": file_limit,
            "bytes_lidos": 0,
            "arquivos_lidos": 0,
            "reaproveitados": 0,
            "sem_conteudo_local": 0,
            "alterados_ou_inacessiveis": 0,
            "fora_do_limite": 0,
        }
        self._cache = {}
        self._local = {}
        self._writes = []

    def known(self, fingerprint):
        """Hash já calculado para esta impressão digital, sem ler o disco."""
        if not fingerprint:
            return None
        row = self.db.execute(
            """
            SELECT digest FROM file_hashes
            WHERE fingerprint = ? AND algorithm = 'sha256' LIMIT 1
            """,
            (fingerprint,),
        ).fetchone()
        return row["digest"] if row else None

    def digest(self, run, item):
        """Devolve ``(sha256, None)`` ou ``(None, motivo)``."""
        key = (run["id"], item["path"])
        if key not in self._cache:
            self._cache[key] = self._compute(run, item)
        return self._cache[key]

    def _is_local(self, run):
        if run["id"] not in self._local:
            self._local[run["id"]] = local_ntfs(local_path(run["source"]))
        return self._local[run["id"]]

    def _compute(self, run, item):
        if (
            item["kind"] != "arquivo"
            or not item["fingerprint"]
            or item["availability"] != "disponivel_local"
            or not self._is_local(run)
        ):
            self.reading["sem_conteudo_local"] += 1
            return None, "sem_conteudo_local"
        cached = self.known(item["fingerprint"])
        if cached is not None:
            self.reading["reaproveitados"] += 1
            self._writes.append((run["id"], item["path"], cached, item["fingerprint"]))
            return cached, None
        size = item["size"] or 0
        if (
            self.reading["arquivos_lidos"] >= self.file_limit
            or self.reading["bytes_lidos"] + size > self.byte_limit
        ):
            self.reading["fora_do_limite"] += 1
            return None, "fora_do_limite"
        root = local_path(run["source"])
        self.reading["arquivos_lidos"] += 1
        try:
            path = _checked_path(root, item["path"])
            with verified_file(
                path, root, run["root_identity"], item["fingerprint"], read_content=True
            ) as handle:
                hasher = sha256()
                left = size
                while left:
                    status, data = win32file.ReadFile(handle, min(left, _CHUNK))
                    self.reading["bytes_lidos"] += len(data)
                    if status or not data:
                        raise OSError("Leitura incompleta durante o hash.")
                    hasher.update(data)
                    left -= len(data)
                digest = hasher.hexdigest()
        except OSError:
            self.reading["alterados_ou_inacessiveis"] += 1
            return None, "alterado_ou_inacessivel"
        self._writes.append((run["id"], item["path"], digest, item["fingerprint"]))
        return digest, None

    def save(self):
        self.db.executemany(
            """
            INSERT INTO file_hashes (inventory_id, path, algorithm, digest, fingerprint)
            VALUES (?, ?, 'sha256', ?, ?)
            ON CONFLICT (inventory_id, path, algorithm) DO UPDATE SET
              digest = excluded.digest, fingerprint = excluded.fingerprint,
              checked_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            """,
            self._writes,
        )
        self._writes = []


def _row(result, reason, kind, *, source=None, destination=None, **fields):
    return {
        "result": result,
        "reason": reason,
        "kind": kind,
        "source": source,
        "destination": destination,
        "bytes": fields.get("bytes"),
        "sha256": fields.get("sha256"),
        "source_fingerprint": fields.get("source_fingerprint"),
        "destination_fingerprint": fields.get("destination_fingerprint"),
        "operation_id": fields.get("operation_id"),
        "deletion_id": fields.get("deletion_id"),
        "journal_id": fields.get("journal_id"),
    }


# Entre duas pastas --------------------------------------------------------------


class _FolderComparison:
    def __init__(self, source, destination, hasher):
        self.source = source
        self.destination = destination
        self.hasher = hasher
        self.claimed = set()
        self.by_size = defaultdict(list)
        for item in destination.items:
            if item["kind"] == "arquivo" and item["size"] is not None:
                self.by_size[item["size"]].append(item)
        self.destination_complete = destination.run["status"] == "completo"

    def _missing(self, item, reason):
        if self.destination_complete:
            return _row(
                "ausente_no_destino",
                reason,
                item["kind"],
                source=item["path"],
                bytes=item["size"],
                source_fingerprint=item["fingerprint"],
            )
        return _row(
            "nao_conferido",
            "destino_incompleto",
            item["kind"],
            source=item["path"],
            bytes=item["size"],
            source_fingerprint=item["fingerprint"],
        )

    def folder(self, item):
        match = self.destination.get(item["path"])
        if match is None:
            return self._missing(item, "pasta_vazia_ausente")
        self.claimed.add(windows_key(match["path"]))
        result, reason = (
            ("presente_igual", "pasta_vazia")
            if match["kind"] == "diretorio"
            else ("presente_diferente", "tipo_diferente")
        )
        return _row(
            result, reason, item["kind"], source=item["path"], destination=match["path"]
        )

    def file(self, item):
        match = self.destination.get(item["path"])
        if match is not None and match["kind"] != "diretorio":
            self.claimed.add(windows_key(match["path"]))
            return self._pair(item, match)
        if item["kind"] != "arquivo":
            # Atalhos, referências nativas e pontos de nova análise não têm
            # conteúdo comparável: sem o mesmo caminho, contam como ausentes.
            return self._missing(item, "sem_conteudo_comparavel")
        candidates = self.by_size.get(item["size"], [])
        if not candidates:
            return self._missing(item, "sem_copia_do_mesmo_tamanho")
        digest, reason = self.hasher.digest(self.source.run, item)
        if digest is None:
            return _row(
                "nao_conferido",
                reason,
                item["kind"],
                source=item["path"],
                bytes=item["size"],
                source_fingerprint=item["fingerprint"],
            )
        pending = None
        for candidate in candidates:
            found, problem = self.hasher.digest(self.destination.run, candidate)
            if found is None:
                pending = pending or problem
                continue
            if found == digest:
                self.claimed.add(windows_key(candidate["path"]))
                return _row(
                    "presente_igual",
                    "sha256_em_outro_caminho",
                    item["kind"],
                    source=item["path"],
                    destination=candidate["path"],
                    bytes=item["size"],
                    sha256=digest,
                    source_fingerprint=item["fingerprint"],
                    destination_fingerprint=candidate["fingerprint"],
                )
        if pending is not None:
            return _row(
                "nao_conferido",
                "hash_pendente_no_destino",
                item["kind"],
                source=item["path"],
                bytes=item["size"],
                sha256=digest,
                source_fingerprint=item["fingerprint"],
            )
        return self._missing(item, "sem_copia_com_o_mesmo_conteudo")

    def _pair(self, item, match):
        fields = {
            "source": item["path"],
            "destination": match["path"],
            "bytes": item["size"],
            "source_fingerprint": item["fingerprint"],
            "destination_fingerprint": match["fingerprint"],
        }
        if item["kind"] != "arquivo" or match["kind"] != "arquivo":
            if item["kind"] == match["kind"]:
                return _row(
                    "nao_conferido", "sem_conteudo_comparavel", item["kind"], **fields
                )
            return _row("presente_diferente", "tipo_diferente", item["kind"], **fields)
        if item["size"] != match["size"]:
            return _row(
                "presente_diferente", "tamanho_diferente", item["kind"], **fields
            )
        mine, reason = self.hasher.digest(self.source.run, item)
        if mine is None:
            return _row("nao_conferido", reason, item["kind"], **fields)
        theirs, reason = self.hasher.digest(self.destination.run, match)
        if theirs is None:
            return _row("nao_conferido", reason, item["kind"], sha256=mine, **fields)
        if mine == theirs:
            return _row("presente_igual", "sha256", item["kind"], sha256=mine, **fields)
        return _row("presente_diferente", "sha256_diferente", item["kind"], **fields)

    def only_in_destination(self):
        for item in self.destination.items:
            if item["kind"] == "diretorio" or windows_key(item["path"]) in self.claimed:
                continue
            yield _row(
                "so_no_destino",
                None,
                item["kind"],
                destination=item["path"],
                bytes=item["size"],
                destination_fingerprint=item["fingerprint"],
            )


def compare_folders(
    db,
    source_run_id,
    destination_run_id,
    *,
    byte_limit=DEFAULT_BYTES,
    file_limit=DEFAULT_FILES,
):
    """Confere duas varreduras encerradas de pastas diferentes."""
    with transaction(db):
        source_run = _run(db, source_run_id)
        destination_run = _run(db, destination_run_id)
        if source_run_id == destination_run_id:
            raise ValueError("Escolha varreduras diferentes para origem e destino.")
        if (
            relative_to(source_run["source"], destination_run["source"]) is not None
            or relative_to(destination_run["source"], source_run["source"]) is not None
        ):
            raise ValueError("Origem e destino não podem estar uma dentro da outra.")
        source = _Tree(db, source_run)
        destination = _Tree(db, destination_run)
        hasher = _Hasher(db, byte_limit, file_limit)
        comparison = _FolderComparison(source, destination, hasher)
        rows = []
        for item in source.items:
            if item["kind"] == "diretorio":
                # Pastas com conteúdo são conferidas pelos arquivos. Só a pasta
                # vazia não teria outra evidência.
                if item["empty"] == 1:
                    rows.append(comparison.folder(item))
                continue
            rows.append(comparison.file(item))
        rows.extend(comparison.only_in_destination())
        hasher.save()
        check_id = _store(
            db, "pastas", source_run, destination_run, None, rows, hasher.reading
        )
    return check_summary(db, check_id)


def check_folders(db, source, destination, **limits):
    """Varre as duas pastas agora e confere. A varredura não altera nada."""
    runs = []
    for path in (source, destination):
        run_id = start_scan(db, path)
        resume_scan(db, run_id)
        runs.append(run_id)
    return compare_folders(db, *runs, **limits)


# Depois de um lote --------------------------------------------------------------


def _execution(db, execution_id):
    execution = db.execute(
        """
        SELECT e.*, p.source_root, p.destination_root, p.inventory_id,
               inv.root_identity AS plan_root_identity
        FROM executions AS e
        JOIN plans AS p ON p.id = e.plan_id
        JOIN scan_runs AS inv ON inv.id = p.inventory_id
        WHERE e.id = ?
        """,
        (execution_id,),
    ).fetchone()
    if execution is None:
        raise ValueError("ID de lote inexistente.")
    return execution


def _last_write(db, execution):
    row = db.execute(
        "SELECT max(coalesce(checked_at, started_at)) FROM journal WHERE execution_id = ?",
        (execution["id"],),
    ).fetchone()
    return row[0] or execution["started_at"]


def _execution_runs(db, execution, source_run_id, destination_run_id):
    if db.execute(
        "SELECT 1 FROM journal WHERE execution_id = ? AND state = 'pendente' LIMIT 1",
        (execution["id"],),
    ).fetchone():
        raise ValueError(
            "O lote tem tentativas em aberto. Use execucao recuperar antes de conferir."
        )
    same_root = windows_key(execution["source_root"].rstrip("\\")) == windows_key(
        execution["destination_root"].rstrip("\\")
    )
    if destination_run_id is None:
        if not same_root:
            raise ValueError("Informe também a varredura da raiz de destino.")
        destination_run_id = source_run_id
    source_run = _run(db, source_run_id)
    destination_run = _run(db, destination_run_id)
    last = _last_write(db, execution)
    for run, root, label in (
        (source_run, execution["source_root"], "origem"),
        (destination_run, execution["destination_root"], "destino"),
    ):
        if relative_to(run["source"], root) != "":
            raise ValueError(
                f"A varredura {run['id']} não é da raiz de {label} do plano."
            )
        if run["started_at"] < last:
            raise ValueError(
                f"A varredura {run['id']} começou antes da última escrita do lote. "
                "Varra de novo."
            )
    if source_run["root_identity"] != execution["plan_root_identity"]:
        raise ValueError(
            "A raiz de origem mudou de identidade desde a varredura do plano."
        )
    return source_run, destination_run


class _BatchComparison:
    def __init__(self, db, execution, source, destination, hasher):
        self.db = db
        self.execution = execution
        self.source = source
        self.destination = destination
        self.hasher = hasher
        self.same_root = source.run["id"] == destination.run["id"]
        self.rows = []
        # Chaves relativas à raiz de origem.
        self.emptied_from = set()
        self.handled = set()
        self.arrived = set()

    def _source_rel(self, absolute):
        return relative_to(absolute, self.execution["source_root"])

    def _destination_rel(self, absolute):
        return relative_to(absolute, self.execution["destination_root"])

    def _arrive(self, relative):
        if relative is None or not self.same_root:
            return
        parts = relative.split("/")
        for end in range(1, len(parts) + 1):
            self.arrived.add(windows_key("/".join(parts[:end])))

    def _file_at_destination(
        self,
        entry,
        relative,
        expected,
        kind="arquivo",
        size=None,
        hashed=None,
        digest=None,
    ):
        """Confere um arquivo no destino pela identidade ou pelo SHA-256.

        ``expected`` é a impressão digital esperada no destino. ``hashed`` é a
        da origem antes do lote, que a varredura do plano pode ter hasheado.
        """
        fields = {
            "destination": relative,
            "bytes": size,
            "source_fingerprint": expected,
            "operation_id": entry["operation_id"],
            "journal_id": entry["id"],
        }
        found = self.destination.get(relative)
        if found is None:
            if self.destination.absent(relative):
                return "ausente_no_destino", None, fields
            return "nao_conferido", "destino_incompleto", fields
        fields["destination_fingerprint"] = found["fingerprint"]
        fields["bytes"] = found["size"]
        if found["kind"] != kind:
            return "presente_diferente", "tipo_diferente", fields
        if (
            found["fingerprint"]
            and expected
            and stable_identity(found["fingerprint"]) == stable_identity(expected)
        ):
            return "presente_igual", "identidade", fields
        # A transferência grava no journal o SHA-256 conferido da origem.
        before = digest or self.hasher.known(hashed or expected)
        if before is None:
            return "nao_conferido", "identidade_diferente_sem_hash", fields
        after, reason = self.hasher.digest(self.destination.run, found)
        if after is None:
            return "nao_conferido", reason, fields
        fields["sha256"] = after
        if after == before:
            return "presente_igual", "sha256", fields
        return "presente_diferente", "sha256_diferente", fields

    def _left_at_source(self, source_rel, result, reason):
        """Origem ainda presente quando o destino estava certo."""
        if source_rel is None or result != "presente_igual":
            return result, reason
        if self.source.get(source_rel) is not None:
            return "origem_ainda_presente", reason
        if not self.source.absent(source_rel):
            return "nao_conferido", "origem_incompleta"
        return result, reason

    def create_folder(self, entry):
        relative = self._destination_rel(entry["destination"])
        self._arrive(relative)
        found = self.destination.get(relative)
        if found is not None and found["kind"] == "diretorio":
            result = ("presente_igual", "pasta_criada")
        elif found is not None:
            result = ("presente_diferente", "tipo_diferente")
        elif self.destination.absent(relative):
            result = ("ausente_no_destino", "pasta_criada_ausente")
        else:
            result = ("nao_conferido", "destino_incompleto")
        self.rows.append(
            _row(
                *result,
                "diretorio",
                destination=relative,
                operation_id=entry["operation_id"],
                journal_id=entry["id"],
            )
        )

    def move_file(self, entry):
        source_rel = self._source_rel(entry["source"])
        relative = self._destination_rel(entry["destination"])
        self._mark_source(source_rel)
        self._arrive(relative)
        result, reason, fields = self._file_at_destination(
            entry,
            relative,
            entry["destination_fingerprint"],
            hashed=entry["source_fingerprint"],
            digest=entry["sha256"],
        )
        fields["source_fingerprint"] = entry["source_fingerprint"]
        result, reason = self._left_at_source(source_rel, result, reason)
        self.rows.append(_row(result, reason, "arquivo", source=source_rel, **fields))

    def move_folder(self, entry):
        source_rel = self._source_rel(entry["source"])
        relative = self._destination_rel(entry["destination"])
        self._mark_source(source_rel)
        self._arrive(relative)
        found = self.destination.get(relative)
        if found is not None and found["kind"] == "diretorio":
            result, reason = "presente_igual", "pasta_movida"
        elif found is not None:
            result, reason = "presente_diferente", "tipo_diferente"
        elif self.destination.absent(relative):
            result, reason = "ausente_no_destino", None
        else:
            result, reason = "nao_conferido", "destino_incompleto"
        result, reason = self._left_at_source(source_rel, result, reason)
        self.rows.append(
            _row(
                result,
                reason,
                "diretorio",
                source=source_rel,
                destination=relative,
                operation_id=entry["operation_id"],
                journal_id=entry["id"],
            )
        )
        # Cada arquivo da subárvore, como estava na varredura do plano. A raiz
        # dessa varredura é a raiz de origem do plano.
        prefix = len(source_rel) + 1
        for item in self.db.execute(
            """
            SELECT path, kind, size, fingerprint FROM items
            WHERE run_id = ? AND substr(path, 1, ?) = ?
            ORDER BY path
            """,
            (self.execution["inventory_id"], prefix, source_rel + "/"),
        ):
            if item["kind"] == "diretorio":
                continue
            target = _join(relative, item["path"][prefix:])
            result, reason, fields = self._file_at_destination(
                entry, target, item["fingerprint"], item["kind"], item["size"]
            )
            self.rows.append(
                _row(result, reason, item["kind"], source=item["path"], **fields)
            )

    def deletion(self, entry):
        source_rel = self._source_rel(entry["source"])
        self._mark_source(source_rel)
        kind = "arquivo" if entry["kind"] == "excluir_arquivo" else "diretorio"
        if self.source.get(source_rel) is not None:
            result, reason = "origem_ainda_presente", None
        elif not self.source.absent(source_rel):
            result, reason = "nao_conferido", "origem_incompleta"
        else:
            result, reason = "na_lixeira", _recycle_entry(entry["recycle_entry"])
        self.rows.append(
            _row(
                result,
                reason,
                kind,
                source=source_rel,
                source_fingerprint=entry["source_fingerprint"],
                deletion_id=entry["deletion_id"],
                journal_id=entry["id"],
            )
        )

    def _mark_source(self, source_rel):
        if source_rel is None:
            return
        self.handled.add(windows_key(source_rel))
        self.emptied_from.add(windows_key(_parent(source_rel)))

    def left_behind(self):
        plan_id = self.execution["plan_id"]
        planned = {}
        for row in self.db.execute(
            "SELECT id, source FROM operations WHERE plan_id = ?", (plan_id,)
        ):
            planned[windows_key(row["source"])] = ("operation_id", row["id"])
        for row in self.db.execute(
            "SELECT id, path FROM deletions WHERE plan_id = ?", (plan_id,)
        ):
            planned.setdefault(windows_key(row["path"]), ("deletion_id", row["id"]))
        reversed_ = self._reversed()
        for folder in sorted(self.emptied_from):
            if folder not in self.source.listed:
                if self.source.by_key.get(folder) is not None:
                    self.rows.append(
                        _row(
                            "nao_conferido",
                            "listagem_ausente",
                            "diretorio",
                            source=self.source.by_key[folder]["path"],
                        )
                    )
                continue
            for item in self.source.children(folder):
                key = windows_key(item["path"])
                if key in self.handled or key in self.arrived:
                    continue
                link = planned.get(key)
                if link is None:
                    reason = "sem_operacao_no_plano"
                elif link in reversed_:
                    reason = "operacao_revertida"
                else:
                    reason = "operacao_nao_executada"
                self.rows.append(
                    _row(
                        "ficou_para_tras",
                        reason,
                        item["kind"],
                        source=item["path"],
                        bytes=item["size"],
                        source_fingerprint=item["fingerprint"],
                        **({link[0]: link[1]} if link else {}),
                    )
                )

    def _reversed(self):
        found = set()
        for row in self.db.execute(
            """
            SELECT j.operation_id, j.deletion_id FROM journal AS j
            WHERE j.execution_id = ? AND j.action = 'executar'
              AND EXISTS (
                  SELECT 1 FROM journal AS r
                  WHERE r.reverses = j.id AND r.state IN ('confirmada', 'recuperada')
              )
            """,
            (self.execution["id"],),
        ):
            if row["operation_id"] is not None:
                found.add(("operation_id", row["operation_id"]))
            if row["deletion_id"] is not None:
                found.add(("deletion_id", row["deletion_id"]))
        return found


def _recycle_entry(entry_path):
    """Só metadados: a entrada da Lixeira gravada no journal ainda existe?"""
    if not entry_path:
        return "entrada_fora_da_lixeira"
    try:
        absent = is_absent(local_path(entry_path))
    except OSError, ValueError:
        return "entrada_nao_conferida"
    return "entrada_fora_da_lixeira" if absent else "entrada_conferida"


_DONE = """
    SELECT j.* FROM journal AS j
    WHERE j.execution_id = ? AND j.action = 'executar'
      AND j.state IN ('confirmada', 'recuperada', 'ja_existia')
      AND NOT EXISTS (
          SELECT 1 FROM journal AS r
          WHERE r.reverses = j.id AND r.state IN ('confirmada', 'recuperada')
      )
    ORDER BY j.position, j.seq
"""


def compare_execution(
    db,
    execution_id,
    source_run_id,
    destination_run_id=None,
    *,
    byte_limit=DEFAULT_BYTES,
    file_limit=DEFAULT_FILES,
):
    """Confere um lote contra varreduras feitas depois da última escrita."""
    with transaction(db):
        execution = _execution(db, execution_id)
        source_run, destination_run = _execution_runs(
            db, execution, source_run_id, destination_run_id
        )
        source = _Tree(db, source_run)
        destination = (
            source
            if destination_run["id"] == source_run["id"]
            else _Tree(db, destination_run)
        )
        hasher = _Hasher(db, byte_limit, file_limit)
        comparison = _BatchComparison(db, execution, source, destination, hasher)
        for entry in db.execute(_DONE, (execution_id,)).fetchall():
            if entry["kind"] == "criar_pasta":
                comparison.create_folder(entry)
            elif entry["kind"] == "mover_pasta":
                comparison.move_folder(entry)
            elif entry["kind"] in _DELETES:
                comparison.deletion(entry)
            else:
                comparison.move_file(entry)
        comparison.left_behind()
        hasher.save()
        check_id = _store(
            db,
            "lote",
            source_run,
            destination_run,
            execution_id,
            comparison.rows,
            hasher.reading,
        )
    return check_summary(db, check_id)


def check_execution(db, execution_id, **limits):
    """Varre de novo as raízes do lote e confere."""
    with transaction(db, write=False):
        execution = _execution(db, execution_id)
    runs = []
    roots = [execution["source_root"]]
    if windows_key(execution["destination_root"].rstrip("\\")) != windows_key(
        execution["source_root"].rstrip("\\")
    ):
        roots.append(execution["destination_root"])
    for root in roots:
        run_id = start_scan(db, root)
        resume_scan(db, run_id)
        runs.append(run_id)
    return compare_execution(db, execution_id, *runs, **limits)


# Registro e consulta ------------------------------------------------------------


def _store(db, mode, source_run, destination_run, execution_id, rows, reading):
    unchecked = sum(1 for row in rows if row["result"] == "nao_conferido")
    complete = (
        source_run["status"] == "completo"
        and destination_run["status"] == "completo"
        and not unchecked
    )
    check_id = db.execute(
        """
        INSERT INTO transfer_checks (mode, source_run_id, destination_run_id,
                                     execution_id, complete, reading)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            mode,
            source_run["id"],
            destination_run["id"],
            execution_id,
            int(complete),
            json.dumps(reading),
        ),
    ).lastrowid
    db.executemany(
        """
        INSERT INTO transfer_check_items (
            check_id, position, kind, result, reason, source, destination, bytes,
            sha256, source_fingerprint, destination_fingerprint, operation_id,
            deletion_id, journal_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            (
                check_id,
                position,
                row["kind"],
                row["result"],
                row["reason"],
                row["source"],
                row["destination"],
                row["bytes"],
                row["sha256"],
                row["source_fingerprint"],
                row["destination_fingerprint"],
                row["operation_id"],
                row["deletion_id"],
                row["journal_id"],
            )
            for position, row in enumerate(rows, 1)
        ),
    )
    return check_id


def _check(db, check_id):
    check = db.execute(
        """
        SELECT c.*, s.source AS source_root, d.source AS destination_root,
               d.root_identity AS destination_identity
        FROM transfer_checks AS c
        JOIN scan_runs AS s ON s.id = c.source_run_id
        JOIN scan_runs AS d ON d.id = c.destination_run_id
        WHERE c.id = ?
        """,
        (check_id,),
    ).fetchone()
    if check is None:
        raise ValueError("ID de conferência inexistente.")
    return check


def get_check(db, check_id):
    with transaction(db, write=False):
        return _check(db, check_id)


def _summary(db, check_id):
    check = _check(db, check_id)
    results = {result: {"itens": 0, "bytes": 0} for result in RESULTS}
    reasons = defaultdict(dict)
    for row in db.execute(
        """
        SELECT result, reason, count(*) AS total, coalesce(sum(bytes), 0) AS volume
        FROM transfer_check_items WHERE check_id = ?
        GROUP BY result, reason ORDER BY result, reason
        """,
        (check_id,),
    ):
        results[row["result"]]["itens"] += row["total"]
        results[row["result"]]["bytes"] += row["volume"]
        reasons[row["result"]][row["reason"] or "sem_detalhe"] = row["total"]
    runs = {
        row["id"]: row
        for row in db.execute(
            "SELECT * FROM scan_runs WHERE id IN (?, ?)",
            (check["source_run_id"], check["destination_run_id"]),
        )
    }
    pending = []
    for label, run_id in (
        ("origem_parcial", check["source_run_id"]),
        ("destino_parcial", check["destination_run_id"]),
    ):
        if runs[run_id]["status"] != "completo":
            pending.append(label)
    if results["nao_conferido"]["itens"]:
        pending.append("itens_nao_conferidos")
    return {
        "conferencia_id": check["id"],
        "modo": check["mode"],
        "execucao_id": check["execution_id"],
        "criada_em": check["created_at"],
        "origem": _coverage(db, runs[check["source_run_id"]]),
        "destino": _coverage(db, runs[check["destination_run_id"]]),
        "conclusao": "completa" if check["complete"] else "incompleta",
        "pendencias": pending,
        "problemas": sum(results[result]["itens"] for result in PROBLEMS),
        "resultados": results,
        "detalhes": dict(reasons),
        "leitura": json.loads(check["reading"]),
        "aviso": NOTICE,
    }


def check_summary(db, check_id):
    with transaction(db, write=False):
        return _summary(db, check_id)


def _view(row):
    return {
        "posicao": row["position"],
        "resultado": row["result"],
        "motivo": row["reason"],
        "tipo": row["kind"],
        "origem": row["source"],
        "destino": row["destination"],
        "bytes": row["bytes"],
        "sha256": row["sha256"],
        "operacao": row["operation_id"],
        "exclusao": row["deletion_id"],
        "journal": row["journal_id"],
    }


def item_rows(db, check_id, *, after=0, limit=500, result=None):
    if result is not None and result not in RESULTS:
        raise ValueError("Resultado de conferência inválido.")
    where = "AND result = ?" if result else ""
    return [
        _view(row)
        for row in db.execute(
            f"""
            SELECT * FROM transfer_check_items
            WHERE check_id = ? AND position > ? {where}
            ORDER BY position LIMIT ?
            """,
            (check_id, after, *([result] if result else []), limit),
        )
    ]


def check_page(db, check_id, *, after=0, limit=50, result=None):
    if not 1 <= limit <= 500:
        raise ValueError("Use um limite de 1 a 500 itens por página.")
    with transaction(db, write=False):
        summary = _summary(db, check_id)
        rows = item_rows(db, check_id, after=after, limit=limit + 1, result=result)
    return {
        **summary,
        "itens": rows[:limit],
        "proximo_cursor": rows[limit - 1]["posicao"] if len(rows) > limit else None,
    }


def list_checks(db, execution_id=None):
    where = "WHERE execution_id = ?" if execution_id else ""
    with transaction(db, write=False):
        rows = db.execute(
            f"SELECT id FROM transfer_checks {where} ORDER BY id",
            (execution_id,) if execution_id else (),
        ).fetchall()
        return [
            {
                key: summary[key]
                for key in (
                    "conferencia_id",
                    "modo",
                    "execucao_id",
                    "criada_em",
                    "conclusao",
                    "problemas",
                )
            }
            | {
                "raiz_origem": summary["origem"]["raiz"],
                "raiz_destino": summary["destino"]["raiz"],
            }
            for summary in (_summary(db, row["id"]) for row in rows)
        ]


def result_counts(db, check_id):
    """Contagem por resultado, para testes e para a interface."""
    with transaction(db, write=False):
        return Counter(
            {
                row["result"]: row["total"]
                for row in db.execute(
                    """
                    SELECT result, count(*) AS total FROM transfer_check_items
                    WHERE check_id = ? GROUP BY result
                    """,
                    (check_id,),
                )
            }
        )
