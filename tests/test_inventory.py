import csv
import io
import json
import sqlite3
import subprocess
import sys
from contextlib import closing, contextmanager
from pathlib import Path

import ntsecuritycon
import pytest
import win32api
import win32con
import win32security

from reorganizator import inventory
from reorganizator.catalog import open_catalog
from reorganizator.inventory import import_map, resume_scan, start_scan
from reorganizator.reports import inventory_report, write_report


@pytest.mark.parametrize(
    ("encoding", "root"),
    [("cp1252", "Z:\\"), ("utf-8", "Z:\\"), ("utf-8-sig", "Z:\\"), ("oem", "Z:.")],
)
def test_map_reads_only_txt_and_omits_protected_branches(tmp_path, encoding, root):
    source = tmp_path / "mapa.txt"
    source.write_text(
        f"Listagem de caminhos de pasta\nNúmero de série do volume: 0000-0000\n{root}\n"
        "+---Relatórios\n|   \\---Relatório\n+---Tokens-secretos\n|   \\---NomeSigiloso\n"
        "+---Ramo 01\n"
        + "".join(
            "|   " * (level - 1) + f"\\---Ramo {level:02d}\n" for level in range(2, 15)
        )
        + "\\---Arquivo administrativo\n",
        encoding=encoding,
    )

    with open_catalog(tmp_path / "catalogo") as db:
        run_id = import_map(db, source)
        report = inventory_report(db, run_id)
        items = db.execute("SELECT path, size, availability FROM items").fetchall()
        names = {item["path"] for item in items}
        assert "Relatórios/Relatório" in names
        assert len(max(names, key=len).split("/")) == 14
        assert not any("Sigiloso" in name or "secretos" in name for name in names)
        assert all(
            item["size"] is None and item["availability"] == "somente_mapa"
            for item in items
        )
        assert report["estado"] == "completo"
        assert report["itens"] == {"diretorio": 17}
        assert report["exclusoes"] == {"diretorio_protegido": 1, "ramo_protegido": 1}


def test_can_select_oem_explicitly_for_an_english_header(tmp_path):
    source = tmp_path / "mapa.txt"
    source.write_text(
        "Folder PATH listing\nVolume serial number is 0000-0000\nZ:\\\n+---Relatórios\n",
        encoding="oem",
    )
    with open_catalog(tmp_path / "catalogo") as db:
        import_map(db, source, encoding="oem")
        assert db.execute("SELECT path FROM items").fetchone()[0] == "Relatórios"


def test_imports_the_empty_map_produced_by_windows_tree(tmp_path):
    root = tmp_path / "origem"
    root.mkdir()
    source = tmp_path / "mapa.txt"
    source.write_bytes(subprocess.check_output(["tree.com", "/A"], cwd=root))
    with open_catalog(tmp_path / "catalogo") as db:
        report = inventory_report(db, import_map(db, source))
    assert report["estado"] == "completo"
    assert report["total_itens"] == 0
    assert report["pastas_vazias_confirmadas"] is None


def test_protection_omits_ssh_key_names_from_scan_and_map(tmp_path):
    root = tmp_path / "origem"
    (root / ".ssh" / "privado").mkdir(parents=True)
    (root / "id_rsa").write_text("ficticio", encoding="utf-8")
    source = tmp_path / "mapa.txt"
    source.write_bytes(subprocess.check_output(["tree.com", "/A"], cwd=root))
    with open_catalog(tmp_path / "catalogo") as db:
        scan_id = start_scan(db, root)
        resume_scan(db, scan_id)
        scan = inventory_report(db, scan_id)
        report = inventory_report(db, import_map(db, source))
        assert scan["exclusoes"] == {"arquivo_protegido": 1, "diretorio_protegido": 1}
        assert report["exclusoes"] == {"diretorio_protegido": 1, "ramo_protegido": 1}
        assert db.execute("SELECT count(*) FROM items").fetchone()[0] == 0


def test_invalid_indentation_rolls_back_a_map_and_exposes_only_line_number(tmp_path):
    source = tmp_path / "mapa.txt"
    source.write_text(
        "Folder PATH listing\nVolume serial number is 0000-0000\nZ:\\\n"
        "+---Raiz\n|   |   \\---NomePrivado\n",
        encoding="utf-8",
    )
    with open_catalog(tmp_path / "catalogo") as db:
        with pytest.raises(ValueError, match=r"linha 5") as error:
            import_map(db, source)
        assert "NomePrivado" not in str(error.value)
        assert db.execute("SELECT count(*) FROM scan_runs").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM items").fetchone()[0] == 0


def test_scan_resumes_after_reopening_catalog_and_preserves_source(tmp_path):
    root = tmp_path / "origem"
    folder = root / "Documentos"
    folder.mkdir(parents=True)
    filename = folder / "amostra.dat"
    filename.write_bytes(b"dado ficticio")
    (root / "Pasta sem arquivos").mkdir()
    (root / "CertificadoSigiloso.pfx").write_bytes(b"ignorado")
    (root / "referencia.gdoc").write_bytes(b"ignorado")
    before = {
        p.relative_to(root): (p.stat().st_size, p.stat().st_mtime_ns)
        for p in root.rglob("*")
    }

    with open_catalog(tmp_path / "catalogo") as db:
        run_id = start_scan(db, root)
        resume_scan(db, run_id, directory_limit=1)
        assert inventory_report(db, run_id)["estado"] == "em_andamento"

    with open_catalog(tmp_path / "catalogo") as db:
        resume_scan(db, run_id)
        resume_scan(db, run_id)
        report = inventory_report(db, run_id)
        assert report["estado"] == "completo"
        assert report["itens"] == {"arquivo": 1, "diretorio": 2, "referencia_nativa": 1}
        assert report["bytes_conhecidos"] == 13
        assert report["exclusoes"] == {"arquivo_protegido": 1}
        assert report["pastas_vazias_confirmadas"] == 1
        assert report["erros"] == {}
        assert not any("Sigiloso" in s for s in db.iterdump())

    after = {
        p.relative_to(root): (p.stat().st_size, p.stat().st_mtime_ns)
        for p in root.rglob("*")
    }
    assert before == after
    assert filename.read_bytes() == b"dado ficticio"


def test_missing_directory_is_partial_and_reports_generic_counts(tmp_path):
    root = tmp_path / "origem"
    unavailable = root / "PastaRemovida"
    unavailable.mkdir(parents=True)
    with open_catalog(tmp_path / "catalogo") as db:
        run_id = start_scan(db, root)
        resume_scan(db, run_id, directory_limit=1)
        unavailable.rmdir()
        resume_scan(db, run_id)
        report = inventory_report(db, run_id)

    assert report["estado"] == "parcial"
    assert report["itens"] == {"diretorio": 1}
    assert report["erros"] == {"indisponivel": 1}
    assert report["pastas_vazias_confirmadas"] == 0
    for format_name in ("json", "csv"):
        output = io.StringIO()
        write_report(report, output, format_name)
        assert "PastaRemovida" not in output.getvalue()
        assert str(root) not in output.getvalue()
        if format_name == "json":
            assert json.loads(output.getvalue()) == report
        else:
            rows = list(csv.DictReader(io.StringIO(output.getvalue())))
            assert {"secao": "erros", "campo": "indisponivel", "valor": "1"} in rows
            assert {
                "secao": "inventario",
                "campo": "estado",
                "valor": "parcial",
            } in rows


def test_resume_rejects_the_root_replaced_on_the_same_volume(tmp_path):
    root = tmp_path / "origem"
    root.mkdir()
    with open_catalog(tmp_path / "catalogo") as db:
        run_id = start_scan(db, root)
    root.rename(tmp_path / "origem_anterior")
    root.mkdir()
    (root / "outra_origem.txt").write_text("ficticio", encoding="utf-8")
    with open_catalog(tmp_path / "catalogo") as db:
        resume_scan(db, run_id)
        report = inventory_report(db, run_id)
    assert report["estado"] == "parcial"
    assert report["erros"] == {"caminho_alterado_ou_inseguro": 1}
    assert report["total_itens"] == 0


def test_resume_does_not_inventorize_a_replacement_for_a_queued_directory(tmp_path):
    root = tmp_path / "origem"
    original = root / "Documentos"
    original.mkdir(parents=True)
    with open_catalog(tmp_path / "catalogo") as db:
        run_id = start_scan(db, root)
        resume_scan(db, run_id, directory_limit=1)
    original.rename(tmp_path / "pasta_anterior")
    original.mkdir()
    (original / "outro_arquivo.txt").write_text("ficticio", encoding="utf-8")
    with open_catalog(tmp_path / "catalogo") as db:
        resume_scan(db, run_id)
        report = inventory_report(db, run_id)
    assert report["estado"] == "parcial"
    assert report["erros"] == {"caminho_alterado_ou_inseguro": 1}
    assert report["itens"] == {"diretorio": 1}
    assert report["pastas_vazias_confirmadas"] == 0


def test_interrupt_rolls_back_unfinished_directory_before_retry(tmp_path, monkeypatch):
    root = tmp_path / "origem"
    root.mkdir()
    for name in ("a.txt", "b.txt"):
        (root / name).write_text("abc", encoding="utf-8")
    original = inventory._entry_kind
    visited = 0

    def interrupt_on_second_item(*args):
        nonlocal visited
        visited += 1
        if visited == 2:
            raise KeyboardInterrupt
        return original(*args)

    with open_catalog(tmp_path / "catalogo") as db:
        run_id = start_scan(db, root)
        monkeypatch.setattr(inventory, "_entry_kind", interrupt_on_second_item)
        with pytest.raises(KeyboardInterrupt):
            resume_scan(db, run_id)
        report = inventory_report(db, run_id)
        assert report["estado"] == "em_andamento"
        assert report["diretorios_pendentes"] == 1
        assert report["total_itens"] == 0
        monkeypatch.setattr(inventory, "_entry_kind", original)
        resume_scan(db, run_id)
        assert inventory_report(db, run_id)["itens"] == {"arquivo": 2}


def test_directory_junction_is_not_traversed(tmp_path):
    root = tmp_path / "origem"
    root.mkdir()
    elsewhere = tmp_path / "destino"
    elsewhere.mkdir()
    (elsewhere / "fora.txt").write_text("ficticio", encoding="utf-8")
    junction = root / "atalho"
    subprocess.run(
        ["cmd", "/d", "/c", "mklink", "/J", str(junction), str(elsewhere)],
        check=True,
        capture_output=True,
    )
    with open_catalog(tmp_path / "catalogo") as db:
        run_id = start_scan(db, root)
        resume_scan(db, run_id)
        report = inventory_report(db, run_id)
    assert report["itens"] == {"juncao": 1}
    assert report["exclusoes"] == {"ponto_reanalise": 1}
    assert report["pastas_vazias_confirmadas"] == 0


def test_catalog_rejects_an_existing_directory_open_to_everyone(tmp_path):
    directory = tmp_path / "catalogo"
    directory.mkdir()
    descriptor = win32security.ConvertStringSecurityDescriptorToSecurityDescriptor(
        "D:P(A;OICI;FA;;;WD)", win32security.SDDL_REVISION_1
    )
    win32security.SetNamedSecurityInfo(
        str(directory),
        win32security.SE_FILE_OBJECT,
        win32security.DACL_SECURITY_INFORMATION
        | win32security.PROTECTED_DACL_SECURITY_INFORMATION,
        None,
        None,
        descriptor.GetSecurityDescriptorDacl(),
        None,
    )
    with pytest.raises(PermissionError), open_catalog(directory):
        pytest.fail("catálogo aberto com DACL pública")
    assert not (directory / "catalog.sqlite3").exists()


def test_catalog_rejects_a_public_journal_before_opening(tmp_path):
    directory = tmp_path / "catalogo"
    with open_catalog(directory):
        pass
    journal = directory / "catalog.sqlite3-journal"
    journal.write_bytes(b"journal ficticio")
    descriptor = win32security.ConvertStringSecurityDescriptorToSecurityDescriptor(
        "D:P(A;;FA;;;WD)", win32security.SDDL_REVISION_1
    )
    win32security.SetNamedSecurityInfo(
        str(journal),
        win32security.SE_FILE_OBJECT,
        win32security.DACL_SECURITY_INFORMATION
        | win32security.PROTECTED_DACL_SECURITY_INFORMATION,
        None,
        None,
        descriptor.GetSecurityDescriptorDacl(),
        None,
    )
    with pytest.raises(PermissionError), open_catalog(directory):
        pytest.fail("abriu o catálogo com journal público")
    assert journal.read_bytes() == b"journal ficticio"


def test_catalog_requires_private_permissions_inherited_by_new_files(tmp_path):
    directory = tmp_path / "catalogo"
    directory.mkdir()
    token = win32security.OpenProcessToken(
        win32api.GetCurrentProcess(), win32con.TOKEN_QUERY
    )
    try:
        user, _ = win32security.GetTokenInformation(token, win32security.TokenUser)
    finally:
        token.Close()
    sid = win32security.ConvertSidToStringSid(user)
    descriptor = win32security.ConvertStringSecurityDescriptorToSecurityDescriptor(
        f"D:P(A;;FA;;;{sid})", win32security.SDDL_REVISION_1
    )
    win32security.SetNamedSecurityInfo(
        str(directory),
        win32security.SE_FILE_OBJECT,
        win32security.DACL_SECURITY_INFORMATION
        | win32security.PROTECTED_DACL_SECURITY_INFORMATION,
        None,
        None,
        descriptor.GetSecurityDescriptorDacl(),
        None,
    )
    with pytest.raises(PermissionError), open_catalog(directory):
        pytest.fail("abriu catálogo sem herança para arquivos auxiliares")
    assert not (directory / "catalog.sqlite3").exists()


@contextmanager
def deny_directory_listing(denied):
    token = win32security.OpenProcessToken(
        win32api.GetCurrentProcess(), win32con.TOKEN_QUERY
    )
    try:
        user, _ = win32security.GetTokenInformation(token, win32security.TokenUser)
    finally:
        token.Close()
    default_acl = win32security.GetNamedSecurityInfo(
        str(denied),
        win32security.SE_FILE_OBJECT,
        win32security.DACL_SECURITY_INFORMATION,
    ).GetSecurityDescriptorDacl()
    acl = win32security.ACL()
    acl.AddAccessDeniedAce(
        win32security.ACL_REVISION, ntsecuritycon.FILE_LIST_DIRECTORY, user
    )
    acl.AddAccessAllowedAceEx(
        win32security.ACL_REVISION,
        win32con.CONTAINER_INHERIT_ACE | win32con.OBJECT_INHERIT_ACE,
        ntsecuritycon.FILE_ALL_ACCESS,
        user,
    )
    win32security.SetNamedSecurityInfo(
        str(denied),
        win32security.SE_FILE_OBJECT,
        win32security.DACL_SECURITY_INFORMATION
        | win32security.PROTECTED_DACL_SECURITY_INFORMATION,
        None,
        None,
        acl,
        None,
    )
    try:
        yield
    finally:
        win32security.SetNamedSecurityInfo(
            str(denied),
            win32security.SE_FILE_OBJECT,
            win32security.DACL_SECURITY_INFORMATION
            | win32security.UNPROTECTED_DACL_SECURITY_INFORMATION,
            None,
            None,
            default_acl,
            None,
        )


def test_access_denied_is_partial_and_does_not_mark_folder_empty(tmp_path):
    root = tmp_path / "origem"
    denied = root / "PastaRestritaFicticia"
    denied.mkdir(parents=True)
    (denied / "arquivo_ficticio.txt").write_text("exemplo", encoding="utf-8")
    with deny_directory_listing(denied), open_catalog(tmp_path / "catalogo") as db:
        run_id = start_scan(db, root)
        resume_scan(db, run_id)
        report = inventory_report(db, run_id)
    assert report["estado"] == "parcial"
    assert report["erros"] == {"acesso_negado": 1}
    assert report["pastas_vazias_confirmadas"] == 0
    assert report["itens"] == {"diretorio": 1}


def test_scan_can_enter_an_authorized_root_without_listing_its_parent(tmp_path):
    parent = tmp_path / "pasta_pai"
    root = parent / "origem"
    root.mkdir(parents=True)
    (root / "ficticio.txt").write_text("exemplo", encoding="utf-8")
    with deny_directory_listing(parent), open_catalog(tmp_path / "catalogo") as db:
        assert len(list(root.iterdir())) == 1
        with pytest.raises(PermissionError):
            list(parent.iterdir())
        run_id = start_scan(db, root)
        resume_scan(db, run_id)
        report = inventory_report(db, run_id)
    assert report["estado"] == "completo"
    assert report["itens"] == {"arquivo": 1}


def test_map_rejects_a_junction_before_reading_the_explicit_txt(tmp_path):
    source = tmp_path / "origem"
    source.mkdir()
    (source / "mapa.txt").write_text(
        "Folder PATH listing\nVolume serial number is 0000-0000\nZ:\\\n+---Exemplo\n",
        encoding="utf-8",
    )
    junction = tmp_path / "atalho"
    subprocess.run(
        ["cmd", "/d", "/c", "mklink", "/J", str(junction), str(source)],
        check=True,
        capture_output=True,
    )
    with open_catalog(tmp_path / "catalogo") as db:
        with pytest.raises(OSError):
            import_map(db, junction / "mapa.txt")
        assert db.execute("SELECT count(*) FROM scan_runs").fetchone()[0] == 0


def test_cli_returns_report_and_rejects_catalog_inside_source(tmp_path):
    root = tmp_path / "origem"
    root.mkdir()
    (root / "exemplo.txt").write_text("abc", encoding="utf-8")
    cmd = [sys.executable, "-m", "reorganizator", "--catalogo"]
    src = Path(__file__).resolve().parents[1] / "src"
    unsafe = root / "catalogo"
    rejected = subprocess.run(
        cmd + [str(unsafe), "varrer", str(root)],
        capture_output=True,
        cwd=src,
        check=False,
    )
    assert rejected.returncode != 0
    assert not unsafe.exists()
    result = subprocess.run(
        cmd + [str(tmp_path / "catalogo"), "varrer", str(root)],
        capture_output=True,
        check=True,
        cwd=src,
    )
    assert json.loads(result.stdout)["itens"] == {"arquivo": 1}


def test_catalog_rejects_wal_before_reading_rows(tmp_path):
    directory = tmp_path / "catalogo"
    with open_catalog(directory) as db:
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    with closing(sqlite3.connect(directory / "catalog.sqlite3", autocommit=True)) as db:
        db.execute("PRAGMA journal_mode=WAL")
    with pytest.raises(ValueError, match="WAL"), open_catalog(directory):
        pytest.fail("abriu catálogo em WAL")


def test_catalog_rejects_a_database_with_unrecognized_application_id(tmp_path):
    directory = tmp_path / "catalogo"
    with open_catalog(directory):
        pass
    with closing(sqlite3.connect(directory / "catalog.sqlite3", autocommit=True)) as db:
        db.execute("PRAGMA application_id = 123")
    with pytest.raises(ValueError, match="incompatível"), open_catalog(directory):
        pytest.fail("abriu catálogo de outro aplicativo")


def test_scan_does_not_open_online_only_files_or_provider_references(
    tmp_path, monkeypatch
):
    source = tmp_path / "origem"
    source.mkdir()
    entries = {
        "local.pdf": ("arquivo", "disponivel_local"),
        "remoto.pdf": ("arquivo", "indisponivel"),
        "sob-demanda.pdf": ("arquivo", "indisponivel"),
        "incompleto.pdf": ("arquivo", "desconhecida"),
        "documento.gdoc": ("referencia_nativa", "desconhecida"),
        "planilha.gsheet": ("referencia_nativa", "desconhecida"),
        "atalho.gshortcut": ("atalho", "desconhecida"),
        "atalho.lnk": ("atalho", "desconhecida"),
    }
    for name in entries:
        (source / name).write_bytes(b"conteudo ficticio")

    # Simula apenas os atributos retornados pelo provedor na enumeração.
    attributes = {
        "remoto.pdf": 0x1000,  # FILE_ATTRIBUTE_OFFLINE
        "sob-demanda.pdf": 0x00400000,  # FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS
        "incompleto.pdf": 0x00010000,  # FILE_ATTRIBUTE_VIRTUAL
    }
    directory_entries, path_handle = inventory.directory_entries, inventory.path_handle

    @contextmanager
    def provider_listing(*args):
        with directory_entries(*args) as rows:
            yield ((row[0] | attributes.get(row[8], 0), *row[1:]) for row in rows)

    def protect_remote_items(path, *args, **kwargs):
        if path.parent == source and path.name != "local.pdf":
            pytest.fail("A varredura abriu diretamente um item especial ou remoto.")
        return path_handle(path, *args, **kwargs)

    monkeypatch.setattr(inventory, "directory_entries", provider_listing)
    monkeypatch.setattr(inventory, "path_handle", protect_remote_items)
    with open_catalog(tmp_path / "catalogo") as db:
        run_id = start_scan(db, source)
        resume_scan(db, run_id)
        assert inventory_report(db, run_id)["estado"] == "completo"
        rows = db.execute(
            "SELECT name, kind, availability, fingerprint FROM items WHERE run_id = ?",
            (run_id,),
        ).fetchall()

    assert {row["name"]: (row["kind"], row["availability"]) for row in rows} == entries
    assert [row["name"] for row in rows if row["fingerprint"]] == ["local.pdf"]
