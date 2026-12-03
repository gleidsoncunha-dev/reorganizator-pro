import re
import sqlite3
import unicodedata
from collections import Counter
from datetime import UTC
from pathlib import Path, PurePosixPath

from .catalog import transaction
from .roots import DRIVE_TEMPORARY, detect_profile, register_root
from .windows import (
    DIRECTORY,
    NONLOCAL_ATTRIBUTES,
    OFFLINE_ATTRIBUTES,
    REPARSE_POINT,
    UnsafePathError,
    directory_entries,
    directory_handle,
    directory_identity,
    drive_fs_label,
    drive_fs_volume,
    file_fingerprint,
    local_ntfs,
    local_path,
    path_handle,
    readable_map,
    valid_component,
)

# Versão 2: as pastas temporárias do Drive ficam fora da varredura do espelho.
POLICY_VERSION = 2
_PROTECTED_EXTENSIONS = {".bak", ".key", ".kdbx", ".p12", ".pem", ".pfx"}
_PROTECTED_NAMES = {
    ".aws",
    ".gnupg",
    ".kube",
    ".ssh",
    "id_dsa",
    "id_ecdsa",
    "id_ecdsa_sk",
    "id_ed25519",
    "id_ed25519_sk",
    "id_rsa",
}
_PROTECTED_WORDS = {
    "backup",
    "backups",
    "credencial",
    "credenciais",
    "credentials",
    "cofre",
    "cofres",
    "password",
    "passwords",
    "senha",
    "senhas",
    "token",
    "tokens",
}
_PROTECTED_LABELS = {"acessos restritos", "chaves privadas", "private keys"}
_NATIVE = {".gdoc", ".gdraw", ".gform", ".gsheet", ".gsite", ".gslides"}
_SHORTCUTS = {".gshortcut", ".lnk", ".url"}
_MAP_ENTRY = re.compile(r"((?:\| {3}| {4})*)(?:\+---|\\---)(.+)")
_MAP_ROOT = re.compile(r"[a-z]:(?:\.|\\[^\r\n]*)", re.IGNORECASE)
_MAP_TITLE = ("folder path listing", "listagem de caminhos de pasta")
_MAP_EMPTY = {"no subfolders exist", "não existem subpastas"}
_MAP_VOLUME = (
    "volume serial number",
    "número de série do volume",
    "o número de série do volume",
)


class ScanPaused(Exception):
    """Pausa solicitada. A pasta em leitura é revertida e volta para a fila."""


_INSERT_ITEM = """
    INSERT INTO items (run_id, path, parent, name, depth, kind, availability, size,
                       created_at, modified_at, attributes, fingerprint)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""


def protection_reason(name, *, directory):
    folded_name = name.casefold()
    normalized = unicodedata.normalize("NFKD", folded_name)
    words = re.findall(
        r"[a-z0-9]+", "".join(c for c in normalized if not unicodedata.combining(c))
    )
    if (
        folded_name in _PROTECTED_NAMES
        or PurePosixPath(folded_name).suffix in _PROTECTED_EXTENSIONS
        or _PROTECTED_WORDS.intersection(words)
        or any(label in " ".join(words) for label in _PROTECTED_LABELS)
        or folded_name == ".env"
        or folded_name.startswith(".env.")
    ):
        return "diretorio_protegido" if directory else "arquivo_protegido"
    return None


def _start(
    db,
    kind,
    source,
    root_identity=None,
    volume_profile="padrao",
    root_volume=None,
    root=None,
):
    return db.execute(
        """
        INSERT INTO scan_runs
            (source, kind, status, policy_version, root_identity, volume_profile,
             root_volume, root_id, root_profile)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            str(source),
            kind,
            "em_andamento",
            POLICY_VERSION,
            root_identity,
            volume_profile,
            root_volume,
            None if root is None else root["id"],
            None if root is None else root["profile"],
        ),
    ).lastrowid


def _record_counts(db, run_id, category, counts):
    db.executemany(
        """
        INSERT INTO scan_counts (run_id, category, reason, total) VALUES (?, ?, ?, ?)
        ON CONFLICT (run_id, category, reason) DO UPDATE SET total = total + excluded.total
        """,
        ((run_id, category, reason, amount) for reason, amount in counts.items()),
    )


def _finish(db, run_id):
    db.execute(
        """
        UPDATE scan_runs SET status = CASE WHEN EXISTS (
          SELECT 1 FROM scan_counts WHERE run_id = ? AND category = 'erros'
        ) THEN 'parcial' ELSE 'completo' END,
        finished_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
        WHERE id = ?
        """,
        (run_id, run_id),
    )


def _map_encoding(source):
    with source.open("rb") as data:
        prefix = data.read(3)
    if prefix.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    if prefix.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise ValueError("Codificação do mapa incompatível. Use UTF-8 ou Windows-1252.")
    try:
        with source.open(encoding="utf-8") as data:
            while data.read(65536):
                pass
    except UnicodeDecodeError:
        with source.open("rb") as data:
            data.readline()
            header = data.readline()
        legacy_label = header.decode("cp1252", errors="replace").strip().casefold()
        oem_label = header.decode("oem", errors="replace").strip().casefold()
        if not legacy_label.startswith(_MAP_VOLUME) and oem_label.startswith(
            _MAP_VOLUME
        ):
            return "oem"
        return "cp1252"
    return "utf-8"


def _map_root(lines):
    title = next(lines, "").strip().casefold()
    label = next(lines, "").strip().casefold()
    root = next(lines, "").strip()
    if (
        not title.startswith(_MAP_TITLE)
        or not label.startswith(_MAP_VOLUME)
        or not _MAP_ROOT.fullmatch(root)
    ):
        raise ValueError("Cabeçalho do mapa inválido nas linhas 1 a 3.")
    if any(not valid_component(part) for part in root[3:].split("\\") if part):
        raise ValueError("Raiz do mapa inválida na linha 3.")
    if any(
        protection_reason(part, directory=True) for part in root[3:].split("\\") if part
    ):
        raise ValueError("O mapa declara uma raiz protegida.")
    return root


def import_map(db, source, *, encoding=None):
    with readable_map(source) as path:
        return _import_map(db, path, encoding or _map_encoding(path))


def _import_map(db, source, encoding):
    try:
        with source.open(encoding=encoding) as lines, transaction(db):
            run_id = _start(db, "mapa_txt", _map_root(lines))
            counts = Counter()
            parents = []
            empty_map = False
            for line_number, line in enumerate(lines, start=4):
                line = line.rstrip("\r\n")
                if not line.strip("| "):
                    continue
                if (
                    not parents
                    and not empty_map
                    and line.strip().casefold() in _MAP_EMPTY
                ):
                    empty_map = True
                    continue
                match = _MAP_ENTRY.fullmatch(line)
                if empty_map or match is None or not valid_component(match[2]):
                    raise ValueError(
                        f"Entrada inválida no mapa na linha {line_number}."
                    )
                depth = len(match[1]) // 4
                if depth > len(parents):
                    raise ValueError(f"Recuo inválido no mapa na linha {line_number}.")
                del parents[depth:]
                name = match[2]
                if parents and parents[-1] is None:
                    counts["ramo_protegido"] += 1
                    parents.append(None)
                    continue
                reason = protection_reason(name, directory=True)
                if reason:
                    counts[reason] += 1
                    parents.append(None)
                    continue
                parent = parents[-1] if parents else ""
                path = f"{parent}/{name}" if parent else name
                try:
                    db.execute(
                        _INSERT_ITEM,
                        (
                            run_id,
                            path,
                            parent,
                            name,
                            depth + 1,
                            "diretorio",
                            "somente_mapa",
                            None,
                            None,
                            None,
                            None,
                            None,
                        ),
                    )
                except sqlite3.IntegrityError:
                    raise ValueError(
                        f"Diretório repetido no mapa na linha {line_number}."
                    ) from None
                parents.append(path)
            _record_counts(db, run_id, "exclusoes", counts)
            _finish(db, run_id)
    except UnicodeDecodeError:
        raise ValueError(
            "O mapa contém texto inválido para a codificação selecionada."
        ) from None
    return run_id


def check_scan_placement(root, catalog_directory):
    root = local_path(root)
    catalog_directory = local_path(catalog_directory)
    if root.is_relative_to(catalog_directory) or catalog_directory.is_relative_to(root):
        raise ValueError("Escolha origens e catálogo em pastas separadas.")
    if any(protection_reason(part, directory=True) for part in root.parts[1:]):
        raise ValueError("A origem escolhida está em um caminho protegido.")
    with directory_handle(root) as (_, info):
        return root, directory_identity(info)


def start_scan(db, root, *, volume_profile="padrao"):
    """Inicia uma varredura. O perfil do Drive é reservado ao laboratório."""
    catalog = Path(db.execute("PRAGMA database_list").fetchone()[2]).parent
    root, identity = check_scan_placement(root, catalog)
    if volume_profile not in ("padrao", "laboratorio_drive") or (
        volume_profile == "laboratorio_drive" and not drive_fs_volume(root)
    ):
        raise ValueError("O perfil de volume não corresponde à origem.")
    root_volume = drive_fs_label(root)
    detection = detect_profile(root)
    with transaction(db):
        active = db.execute(
            "SELECT id FROM scan_runs WHERE status = 'em_andamento'"
        ).fetchone()
        if active:
            raise ValueError(
                f"Já existe uma varredura em andamento (ID {active['id']}). Use retomar."
            )
        root_id = register_root(db, root, identity, detection)
        registered = db.execute(
            "SELECT id, profile FROM roots WHERE id = ?", (root_id,)
        ).fetchone()
        run_id = _start(
            db,
            "varredura",
            root,
            identity,
            volume_profile,
            root_volume,
            registered,
        )
        db.execute(
            "INSERT INTO scan_queue (run_id, path, identity) VALUES (?, '', ?)",
            (run_id, identity),
        )
    return run_id


def register_root_path(db, path):
    """Registra uma raiz escolhida pelo operador, com as mesmas conferências da
    varredura, e retorna o ID."""
    catalog = Path(db.execute("PRAGMA database_list").fetchone()[2]).parent
    root, identity = check_scan_placement(path, catalog)
    detection = detect_profile(root)
    with transaction(db):
        return register_root(db, root, identity, detection)


def _entry_kind(name, attributes, tag):
    suffix = PurePosixPath(name).suffix.casefold()
    if attributes & REPARSE_POINT:
        return {0xA0000003: "juncao", 0xA000000C: "link_simbolico"}.get(
            tag, "ponto_reanalise"
        )
    if attributes & DIRECTORY:
        return "diretorio"
    if suffix in _NATIVE:
        return "referencia_nativa"
    if suffix in _SHORTCUTS:
        return "atalho"
    return "arquivo"


def _enumerate(db, run, relative_path, expected_identity, should_stop=None):
    run_id = run["id"]
    excluded = Counter()
    errors = Counter()
    children = 0
    root = local_path(run["source"])
    # No Drive virtual, só o laboratório grava impressão digital: ele mesmo criou
    # os arquivos fictícios e os mantém disponíveis localmente.
    fingerprints = local_ntfs(root) or (
        run["volume_profile"] == "laboratorio_drive" and drive_fs_volume(root)
    )
    with directory_entries(
        root / relative_path, root, run["root_identity"], expected_identity
    ) as entries:
        for attributes, created, _, modified, high, low, tag, _, name, _ in entries:
            if name in (".", ".."):
                continue
            if should_stop is not None and should_stop():
                raise ScanPaused
            children += 1
            if not valid_component(name):
                errors["nome_incompativel"] += 1
                continue
            reason = protection_reason(name, directory=bool(attributes & DIRECTORY))
            if (
                run["root_profile"] == "drive_espelho"
                and name.casefold() in DRIVE_TEMPORARY
            ):
                reason = "temporario_do_drive"
            if reason:
                excluded[reason] += 1
                continue
            kind = _entry_kind(name, attributes, tag)
            if attributes & REPARSE_POINT and attributes & DIRECTORY:
                excluded["ponto_reanalise"] += 1
            path = f"{relative_path}/{name}" if relative_path else name
            identity = None
            if kind == "diretorio":
                try:
                    with path_handle(root / path) as (_, info):
                        if not info[0] & DIRECTORY:
                            raise UnsafePathError(
                                "O tipo da pasta mudou durante a leitura."
                            )
                        attributes, created, _, modified = info[:4]
                        identity = directory_identity(info)
                except OSError as error:
                    errors[_error_reason(error)] += 1
            size = (high << 32) + low if kind == "arquivo" else None
            availability = (
                "indisponivel" if attributes & OFFLINE_ATTRIBUTES else "desconhecida"
            )
            fingerprint = None
            if (
                fingerprints
                and kind == "arquivo"
                and not attributes & NONLOCAL_ATTRIBUTES
            ):
                try:
                    with path_handle(
                        root / path, share_write=False, no_recall=True
                    ) as (handle, info):
                        observed, metadata = file_fingerprint(handle, info)
                    if metadata == (
                        size,
                        modified.astimezone(UTC).isoformat(),
                        attributes,
                    ):
                        fingerprint = observed
                        availability = "disponivel_local"
                except OSError:
                    # A enumeração continua útil, mas o item não pode ser lido para hash.
                    pass
            db.execute(
                _INSERT_ITEM,
                (
                    run_id,
                    path,
                    relative_path,
                    name,
                    path.count("/") + 1,
                    kind,
                    availability,
                    size,
                    created.astimezone(UTC).isoformat(),
                    modified.astimezone(UTC).isoformat(),
                    attributes,
                    fingerprint,
                ),
            )
            if identity is not None:
                db.execute(
                    "INSERT INTO scan_queue (run_id, path, identity) VALUES (?, ?, ?)",
                    (run_id, path, identity),
                )
    if relative_path:
        db.execute(
            "UPDATE items SET empty = ? WHERE run_id = ? AND path = ?",
            (int(children == 0), run_id, relative_path),
        )
    db.execute(
        "INSERT INTO scan_listings (run_id, path) VALUES (?, ?)",
        (run_id, relative_path),
    )
    _record_counts(db, run_id, "exclusoes", excluded)
    _record_counts(db, run_id, "erros", errors)


def _error_reason(error):
    if isinstance(error, PermissionError):
        return "acesso_negado"
    if isinstance(error, (FileNotFoundError, NotADirectoryError)):
        return "indisponivel"
    if isinstance(error, UnsafePathError):
        return "caminho_alterado_ou_inseguro"
    return "falha_de_leitura"


def resume_scan(db, run_id, *, directory_limit=None, should_stop=None):
    """Processa a fila da varredura.

    ``should_stop`` é consultado antes de cada pasta e a cada entrada lida. Quando
    retorna verdadeiro, a pasta em andamento é revertida e a função retorna
    ``"pausada"``. A varredura continua em andamento e pode ser retomada.
    """
    completed = 0
    while directory_limit is None or completed < directory_limit:
        if should_stop is not None and should_stop():
            return "pausada"
        try:
            finished = _resume_one(db, run_id, should_stop)
        except ScanPaused:
            return "pausada"
        if finished:
            return None
        completed += 1
    return None


def _resume_one(db, run_id, should_stop):
    """Lê uma pasta da fila. Retorna verdadeiro quando não há mais trabalho."""
    with transaction(db):
        run = db.execute("SELECT * FROM scan_runs WHERE id = ?", (run_id,)).fetchone()
        if run is None or run["kind"] != "varredura":
            raise ValueError("ID de varredura inexistente.")
        if run["status"] != "em_andamento":
            return True
        if run["policy_version"] != POLICY_VERSION:
            raise ValueError(
                "A política de exclusões desta varredura não está mais disponível."
            )
        pending = db.execute(
            "SELECT id, path, identity FROM scan_queue WHERE run_id = ? ORDER BY id LIMIT 1",
            (run_id,),
        ).fetchone()
        if pending is None:
            _finish(db, run_id)
            return True
        db.execute("SAVEPOINT listing")
        try:
            _enumerate(db, run, pending["path"], pending["identity"], should_stop)
        except OSError as error:
            db.execute("ROLLBACK TO listing")
            _record_counts(db, run_id, "erros", {_error_reason(error): 1})
        db.execute("RELEASE listing")
        db.execute("DELETE FROM scan_queue WHERE id = ?", (pending["id"],))
        if not db.execute(
            "SELECT 1 FROM scan_queue WHERE run_id = ? LIMIT 1", (run_id,)
        ).fetchone():
            _finish(db, run_id)
            return True
    return False
