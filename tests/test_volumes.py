"""Transferência entre volumes (SPEC §8.4, EXE-07) e Lixeira pequena (EXE-03).

Precisam de um segundo volume NTFS fictício, por exemplo um VHDX montado, cuja
raiz é informada em ``REORGANIZATOR_VOLUME_TESTE``. Sem a variável, os testes
são pulados. Cada teste usa uma pasta própria em ``rp-testes`` nesse volume e a
apaga ao final. As entradas que os testes mandam à Lixeira, nos dois volumes,
também são apagadas, depois de conferir que o índice aponta para uma pasta do
teste.
"""

import os
import shutil
import winreg
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest
import win32file
from test_execution import FILES, FOLDERS, _prepare, _tree

from reorganizator import execution, recycle, roots, transfer
from reorganizator.catalog import open_catalog
from reorganizator.inventory import register_root_path

VOLUME = os.environ.get("REORGANIZATOR_VOLUME_TESTE")
pytestmark = pytest.mark.skipif(
    not VOLUME,
    reason="Defina REORGANIZATOR_VOLUME_TESTE com a raiz de um segundo volume NTFS.",
)


@pytest.fixture(autouse=True)
def no_drive_client(monkeypatch):
    monkeypatch.setattr(roots, "drive_mirrors", lambda config_directory=None: [])


@pytest.fixture
def volume():
    base = Path(VOLUME) / "rp-testes" / uuid4().hex[:12]
    base.mkdir(parents=True)
    if win32file.GetVolumeNameForVolumeMountPoint(
        base.anchor
    ) == win32file.GetVolumeNameForVolumeMountPoint(Path.cwd().anchor):
        pytest.skip("REORGANIZATOR_VOLUME_TESTE está no mesmo volume dos testes.")
    yield base
    shutil.rmtree(base, ignore_errors=True)


@pytest.fixture(autouse=True)
def bin_entries(monkeypatch, tmp_path):
    """Registra e, ao final, apaga as entradas da Lixeira criadas pelo teste."""
    sent = []
    real = recycle.send_to_recycle_bin

    def recording(path, before_delete=None):
        entry = real(path, before_delete)
        sent.append(Path(entry))
        return entry

    monkeypatch.setattr(recycle, "send_to_recycle_bin", recording)
    yield sent
    allowed = [tmp_path, *([Path(VOLUME) / "rp-testes"] if VOLUME else [])]
    for entry in sent:
        if not os.path.lexists(entry):
            continue
        index = recycle.index_path(entry)
        original = Path(recycle.read_index(index)["original"])
        assert any(original.is_relative_to(base) for base in allowed)
        entry.unlink()
        index.unlink(missing_ok=True)


def _plan(db, tmp_path, volume):
    destination = volume / "destino"
    destination.mkdir()
    source, plan_id, _ = _prepare(db, tmp_path, destination=str(destination))
    target_id = register_root_path(db, destination)
    roots.authorize_execution(
        db, target_id, recovery="backup_independente", operator="ana"
    )
    targets = {
        row["source"]: destination / row["target"]
        for row in db.execute(
            "SELECT source, target FROM operations WHERE plan_id = ?", (plan_id,)
        )
    }
    return source, destination, plan_id, targets


def _execute(db, plan_id, **options):
    shown = execution.preview(db, plan_id)
    return shown, execution.execute(
        db, plan_id, confirm=shown["confirmacao"], operator="ana", **options
    )


def _journal(db, kind="transferir_arquivo", action="executar"):
    return db.execute(
        "SELECT * FROM journal WHERE kind = ? AND action = ? ORDER BY seq",
        (kind, action),
    ).fetchall()


def test_transfer_copies_checks_and_only_then_recycles_the_source(
    tmp_path, volume, bin_entries
):
    with open_catalog(tmp_path / "catalogo") as db:
        source, destination, plan_id, targets = _plan(db, tmp_path, volume)
        before = _tree(source)
        times = {path: (source / path).stat().st_mtime_ns for path in FILES}

        shown, result = _execute(db, plan_id)
        assert shown["operacoes"]["transferir_arquivo"] == 3
        assert shown["operacoes"]["mover_arquivo"] == 0
        assert shown["operacoes"]["criar_pasta"] == FOLDERS
        assert shown["transferencias"]["arquivos"] == 3
        assert shown["transferencias"]["bytes"] == 7
        assert shown["bloqueadas"] == {}
        assert result["estado"] == "concluida"
        assert result["problemas"] == []

        for origin, target in targets.items():
            assert not (source / origin).exists()
            assert target.read_bytes() == FILES[origin]
            assert target.stat().st_mtime_ns == times[origin]
        entries = _journal(db)
        assert len(entries) == 3
        for entry in entries:
            assert entry["state"] == "confirmada"
            origin = Path(entry["source"]).relative_to(source).as_posix()
            assert entry["sha256"] == sha256(FILES[origin]).hexdigest()
            assert entry["copy_identity"] is not None
            # A origem está na Lixeira do volume de origem.
            assert Path(entry["recycle_entry"]).anchor == source.anchor
            assert Path(entry["recycle_entry"]).read_bytes() == FILES[origin]

        # A conferência de lote confirma cada cópia e a ausência na origem.
        summary = transfer.check_execution(db, result["execucao"])
        assert summary["resultados"]["presente_igual"]["itens"] == 3 + FOLDERS
        assert summary["problemas"] == 0

        # A reversão devolve a origem pela Lixeira e manda a cópia para ela.
        shown = execution.reverse(db, result["execucao"], operator="ana")
        assert shown["transferencias"] == 3
        reverted = execution.reverse(
            db, result["execucao"], confirm=shown["confirmacao"], operator="ana"
        )
        assert {item["estado"] for item in reverted["itens"]} == {"confirmada"}
        assert _tree(source) == before
        assert not any(target.exists() for target in targets.values())
        assert not any((destination / "01 - CLIENTES").exists() for _ in [0])


def test_failed_copy_keeps_the_source_and_discards_the_partial_copy(
    tmp_path, volume, monkeypatch
):
    real = execution._copy_content

    def partial(source_handle, copy_handle, size):
        win32file.WriteFile(copy_handle, b"x")
        raise OSError(28, "falha injetada: disco cheio")

    with open_catalog(tmp_path / "catalogo") as db:
        source, destination, plan_id, targets = _plan(db, tmp_path, volume)
        before = _tree(source)
        monkeypatch.setattr(execution, "_copy_content", partial)
        _, result = _execute(db, plan_id)
        monkeypatch.setattr(execution, "_copy_content", real)
        assert _tree(source) == before
        assert not any(target.exists() for target in targets.values())
        reasons = {problem["tipo"] for problem in result["problemas"]}
        assert reasons == {"transferir_arquivo"}
        for entry in _journal(db):
            assert entry["state"] == "nao_executada"
            assert entry["sha256"] is None
            # A cópia parcial foi para a Lixeira do volume de destino.
            assert Path(entry["recycle_entry"]).anchor == destination.anchor


def test_copy_corrupted_before_the_check_never_recycles_the_source(
    tmp_path, volume, monkeypatch
):
    def corrupt(path):
        # Mesmo tamanho e mesma data de modificação; só o conteúdo muda.
        stamp = path.stat()
        path.write_bytes(b"#" * stamp.st_size)
        os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))

    with open_catalog(tmp_path / "catalogo") as db:
        source, _, plan_id, targets = _plan(db, tmp_path, volume)
        before = _tree(source)
        monkeypatch.setattr(execution, "_after_copy", corrupt)
        _, result = _execute(db, plan_id)
        assert _tree(source) == before
        assert not any(target.exists() for target in targets.values())
        assert {problem["motivo"] for problem in result["problemas"]} == {
            "copia_divergente"
        }
        assert {entry["state"] for entry in _journal(db)} == {"nao_executada"}


@pytest.mark.parametrize("after_recycle", [False, True])
def test_interrupted_transfer_is_recovered_without_loss(
    tmp_path, volume, monkeypatch, after_recycle
):
    real = recycle.send_to_recycle_bin
    calls = []

    def crash(path, before_delete=None):
        # Interrompe na primeira transferência: antes ou depois do envio.
        calls.append(path)
        if len(calls) == 1 and not after_recycle:
            raise KeyboardInterrupt
        entry = real(path, before_delete)
        if len(calls) == 1:
            raise KeyboardInterrupt
        return entry

    with open_catalog(tmp_path / "catalogo") as db:
        source, _, plan_id, targets = _plan(db, tmp_path, volume)
        monkeypatch.setattr(recycle, "send_to_recycle_bin", crash)
        shown = execution.preview(db, plan_id)
        with pytest.raises(KeyboardInterrupt):
            execution.execute(db, plan_id, confirm=shown["confirmacao"], operator="ana")
        [open_entry] = [entry for entry in _journal(db) if entry["state"] == "pendente"]
        assert open_entry["sha256"] is not None
        execution_id = open_entry["execution_id"]

        recovered = execution.recover(db, execution_id)
        [item] = recovered["itens"]
        if after_recycle:
            # Origem na Lixeira e cópia conferida: a transferência terminou.
            assert item["estado"] == "recuperada"
        else:
            # Origem intacta: a cópia conferida vai para a Lixeira e volta à fila.
            assert item["estado"] == "nao_executada"
        result = execution.resume(db, execution_id, operator="ana")
        assert result["estado"] == "concluida"
        assert result["problemas"] == []
        for origin, target in targets.items():
            assert not (source / origin).exists()
            assert target.read_bytes() == FILES[origin]
        done = [
            entry
            for entry in _journal(db)
            if entry["state"] in ("confirmada", "recuperada")
        ]
        assert len(done) == 3


def test_revalidation_blocks_transfers_without_copying(tmp_path, volume):
    with open_catalog(tmp_path / "catalogo") as db:
        source, _, plan_id, targets = _plan(db, tmp_path, volume)
        pairs = list(targets.items())
        held = []
        calls = []

        def tamper():
            calls.append(None)
            if len(calls) != FOLDERS + 1:
                return
            changed, opened, occupied = pairs
            with (source / changed[0]).open("ab") as output:
                output.write(b"!")
            held.append((source / opened[0]).open("rb"))
            occupied[1].write_bytes(b"outro")
            return

        try:
            _, result = _execute(db, plan_id, control=tamper)
        finally:
            for handle in held:
                handle.close()
        assert [item["motivo"] for item in result["problemas"]] == [
            "origem_alterada",
            "arquivo_em_uso",
            "destino_ocupado",
        ]
        for origin, target in pairs[:2]:
            assert (source / origin).exists()
            assert not target.exists()
        assert pairs[2][1].read_bytes() == b"outro"
        assert _journal(db) == []


def _bin_key(path):
    name = win32file.GetVolumeNameForVolumeMountPoint(Path(path).anchor)
    return recycle._KEY + "\\" + name[name.find("{") : name.find("}") + 1]


@pytest.fixture
def small_bin(volume):
    """Lixeira de 1 MB no volume de teste, com a configuração anterior restaurada."""
    key = _bin_key(volume)
    with winreg.CreateKeyEx(
        winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_ALL_ACCESS
    ) as k:
        try:
            previous = winreg.QueryValueEx(k, "MaxCapacity")
        except FileNotFoundError:
            previous = None
        winreg.SetValueEx(k, "MaxCapacity", 0, winreg.REG_DWORD, 1)
    yield volume
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_ALL_ACCESS) as k:
        if previous is None:
            winreg.DeleteValue(k, "MaxCapacity")
        else:
            winreg.SetValueEx(k, "MaxCapacity", 0, previous[1], previous[0])


def test_item_larger_than_the_bin_is_refused_by_the_sink_and_stays(small_bin):
    # Sem a conferência do receptor, o Windows apagaria em definitivo, sem
    # entrada na Lixeira (reproduzido neste volume com a mesma configuração).
    big = small_bin / "grande.bin"
    body = os.urandom(2 * 1024 * 1024)
    big.write_bytes(body)
    with pytest.raises(recycle.RecycleRefused) as refused:
        recycle.send_to_recycle_bin(big)
    assert refused.value.code == "maior_que_a_lixeira"
    assert big.read_bytes() == body

    small = small_bin / "pequeno.bin"
    small.write_bytes(b"cabe")
    entry = Path(recycle.send_to_recycle_bin(small))
    assert not small.exists()
    assert entry.read_bytes() == b"cabe"
    assert entry.anchor == small_bin.anchor
