"""Envio à Lixeira do Windows e leitura das entradas (SPEC §8.5).

O envio usa ``IFileOperation`` com ``FOFX_RECYCLEONDELETE``, chamado por
``ctypes`` porque o pywin32 não permite implementar o receptor de progresso. O
receptor é a trava contra exclusão definitiva. Antes de cada exclusão o
Windows informa se pretende reciclar o item, mas ``TSF_DELETE_RECYCLE_IF_POSSIBLE``
vem marcado mesmo para um item maior que a Lixeira, e o Windows, sem
confirmação, o apaga em definitivo (reproduzido num volume NTFS de teste com
Lixeira de 1 MB). Por isso o receptor também confere, imediatamente antes da
exclusão, o tamanho do item contra a capacidade da Lixeira do volume, e cancela
se não couber. Sem configuração própria do volume, vale uma estimativa
conservadora. O mesmo receptor roda a última conferência do executor e devolve
a entrada criada na Lixeira (``$R...``).

Cada entrada tem um índice ``$I...`` com o caminho original, o tamanho e a hora
da exclusão. A restauração devolve a entrada ``$R`` pelo handle, sem
substituir, e só então descarta o índice, como faz o Explorer.
"""

import struct
import threading
import time
import uuid
import winreg
from ctypes import (
    POINTER,
    WINFUNCTYPE,
    Structure,
    WinDLL,
    byref,
    c_int,
    c_long,
    c_ubyte,
    c_uint,
    c_ulong,
    c_ushort,
    c_void_p,
    cast,
    pointer,
    wstring_at,
)
from ctypes.wintypes import BOOL, DWORD, LPCWSTR
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pywintypes
import win32con
import win32file

from .windows import windows_key

_FOF_NO_UI = (
    0x0614  # FOF_SILENT | FOF_NOCONFIRMATION | FOF_NOERRORUI | FOF_NOCONFIRMMKDIR
)
_FOF_ALLOWUNDO = 0x0040
_FOFX_EARLYFAILURE = 0x00100000
_FOFX_RECYCLEONDELETE = 0x00080000
_TSF_DELETE_RECYCLE_IF_POSSIBLE = 0x0080
_SIGDN_FILESYSPATH = 0x80058000 - (1 << 32)
_S_OK = 0
_E_NOINTERFACE = 0x80004002 - (1 << 32)
_E_ABORT = 0x80004004 - (1 << 32)
_COINIT_APARTMENTTHREADED = 0x2
_CLSCTX_INPROC_SERVER = 0x1
_BIN = "$Recycle.Bin"
_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\BitBucket\Volume"
_EPOCH = datetime(1601, 1, 1, tzinfo=UTC)
_INDEX_WAIT = 2.0


class RecycleRefused(OSError):
    """O item não foi para a Lixeira e continua no lugar."""

    def __init__(self, code):
        self.code = code
        super().__init__(code)


class _Guid(Structure):
    _fields_ = [
        ("data1", c_ulong),
        ("data2", c_ushort),
        ("data3", c_ushort),
        ("data4", c_ubyte * 8),
    ]


def _guid(text):
    return _Guid.from_buffer_copy(uuid.UUID(text).bytes_le)


def _same(left, right):
    return bytes(left) == bytes(right)


_CLSID_FILE_OPERATION = _guid("3ad05575-8857-4850-9277-11b85bdb8e09")
_IID_FILE_OPERATION = _guid("947aab5f-0a5c-4c13-b4d6-4bf7836fc9f8")
_IID_SHELL_ITEM = _guid("43826d1e-e718-42ee-bc55-a1e261c37bfe")
_IID_SINK = _guid("04b0f1a7-9490-44bc-96e1-4296a31252e2")
_IID_UNKNOWN = _guid("00000000-0000-0000-c000-000000000046")

_ole32 = WinDLL("ole32")
_ole32.CoInitializeEx.argtypes = (c_void_p, DWORD)
_ole32.CoInitializeEx.restype = c_long
_ole32.CoUninitialize.argtypes = ()
_ole32.CoUninitialize.restype = None
_ole32.CoCreateInstance.argtypes = (
    POINTER(_Guid),
    c_void_p,
    DWORD,
    POINTER(_Guid),
    POINTER(c_void_p),
)
_ole32.CoCreateInstance.restype = c_long
_ole32.CoTaskMemFree.argtypes = (c_void_p,)
_ole32.CoTaskMemFree.restype = None
_shell32 = WinDLL("shell32")
_shell32.SHCreateItemFromParsingName.argtypes = (
    LPCWSTR,
    c_void_p,
    POINTER(_Guid),
    POINTER(c_void_p),
)
_shell32.SHCreateItemFromParsingName.restype = c_long


def _call(pointer_value, index, *argtypes):
    """Método ``index`` da tabela virtual de uma interface COM."""
    table = cast(pointer_value, POINTER(POINTER(c_void_p)))[0]
    return WINFUNCTYPE(c_long, c_void_p, *argtypes)(table[index])


def _check(result, code="lixeira_indisponivel"):
    if result < 0:
        raise RecycleRefused(code)


def _release(pointer_value):
    if pointer_value:
        table = cast(pointer_value, POINTER(POINTER(c_void_p)))[0]
        WINFUNCTYPE(c_ulong, c_void_p)(table[2])(pointer_value)


def _item_path(item):
    # IShellItem::GetDisplayName é o sexto método da tabela.
    if not item:
        return None
    name = c_void_p()
    if _call(item, 5, c_int, POINTER(c_void_p))(item, _SIGDN_FILESYSPATH, byref(name)):
        return None
    try:
        return wstring_at(name.value)
    finally:
        _ole32.CoTaskMemFree(name)


# Receptor IFileOperationProgressSink ------------------------------------------

_UNKNOWN = (
    WINFUNCTYPE(c_long, c_void_p, POINTER(_Guid), POINTER(c_void_p)),
    WINFUNCTYPE(c_ulong, c_void_p),
    WINFUNCTYPE(c_ulong, c_void_p),
)
_PLAIN = WINFUNCTYPE(c_long, c_void_p)
_SINK_METHODS = (
    ("StartOperations", _PLAIN),
    ("FinishOperations", WINFUNCTYPE(c_long, c_void_p, c_long)),
    ("PreRenameItem", WINFUNCTYPE(c_long, c_void_p, DWORD, c_void_p, LPCWSTR)),
    (
        "PostRenameItem",
        WINFUNCTYPE(c_long, c_void_p, DWORD, c_void_p, LPCWSTR, c_long, c_void_p),
    ),
    ("PreMoveItem", WINFUNCTYPE(c_long, c_void_p, DWORD, c_void_p, c_void_p, LPCWSTR)),
    (
        "PostMoveItem",
        WINFUNCTYPE(
            c_long, c_void_p, DWORD, c_void_p, c_void_p, LPCWSTR, c_long, c_void_p
        ),
    ),
    ("PreCopyItem", WINFUNCTYPE(c_long, c_void_p, DWORD, c_void_p, c_void_p, LPCWSTR)),
    (
        "PostCopyItem",
        WINFUNCTYPE(
            c_long, c_void_p, DWORD, c_void_p, c_void_p, LPCWSTR, c_long, c_void_p
        ),
    ),
    ("PreDeleteItem", WINFUNCTYPE(c_long, c_void_p, DWORD, c_void_p)),
    (
        "PostDeleteItem",
        WINFUNCTYPE(c_long, c_void_p, DWORD, c_void_p, c_long, c_void_p),
    ),
    ("PreNewItem", WINFUNCTYPE(c_long, c_void_p, DWORD, c_void_p, LPCWSTR)),
    (
        "PostNewItem",
        WINFUNCTYPE(
            c_long,
            c_void_p,
            DWORD,
            c_void_p,
            LPCWSTR,
            LPCWSTR,
            DWORD,
            c_long,
            c_void_p,
        ),
    ),
    ("UpdateProgress", WINFUNCTYPE(c_long, c_void_p, c_uint, c_uint)),
    ("ResetTimer", _PLAIN),
    ("PauseTimer", _PLAIN),
    ("ResumeTimer", _PLAIN),
)


class _SinkTable(Structure):
    _fields_ = [
        ("QueryInterface", _UNKNOWN[0]),
        ("AddRef", _UNKNOWN[1]),
        ("Release", _UNKNOWN[2]),
        *_SINK_METHODS,
    ]


class _SinkObject(Structure):
    _fields_ = [("table", POINTER(_SinkTable))]


class _Sink:
    """Receptor de um único envio. Guarda o resultado para a thread que chamou."""

    def __init__(self, expected, before_delete):
        self.expected = windows_key(str(expected))
        self.before_delete = before_delete
        self.refused = None
        self.entry = None
        self.deleted = None

        def ignore(*_):
            return _S_OK

        callbacks = {name: prototype(ignore) for name, prototype in _SINK_METHODS}
        callbacks["PreDeleteItem"] = _SINK_METHODS[8][1](self._pre_delete)
        callbacks["PostDeleteItem"] = _SINK_METHODS[9][1](self._post_delete)
        self._callbacks = [
            _UNKNOWN[0](self._query),
            _UNKNOWN[1](lambda _: 1),
            _UNKNOWN[2](lambda _: 1),
            *(callbacks[name] for name, _ in _SINK_METHODS),
        ]
        self._table = _SinkTable(*self._callbacks)
        self._object = _SinkObject(pointer(self._table))

    @property
    def pointer(self):
        return cast(byref(self._object), c_void_p)

    def _query(self, this, iid, result):
        if _same(iid.contents, _IID_SINK) or _same(iid.contents, _IID_UNKNOWN):
            result[0] = this
            return _S_OK
        result[0] = None
        return _E_NOINTERFACE

    def _pre_delete(self, _, flags, item):
        # Qualquer falha aqui cancela a exclusão: o retorno padrão de um
        # callback com exceção seria S_OK, e o item iria embora.
        try:
            path = _item_path(item)
            if path is None or windows_key(path) != self.expected:
                self.refused = "item_divergente"
                return _E_ABORT
            if not flags & _TSF_DELETE_RECYCLE_IF_POSSIBLE:
                self.refused = "lixeira_indisponivel"
                return _E_ABORT
            # O indicador acima não basta: um item maior que a Lixeira vem com
            # ele marcado e seria apagado em definitivo.
            size = _item_size(path)
            problem = "item_ausente" if size is None else fit_problem(path, size)
            if problem is not None:
                self.refused = problem
                return _E_ABORT
            if self.before_delete is not None:
                self.before_delete()
            return _S_OK
        except Exception as error:  # noqa: BLE001 - qualquer falha cancela a exclusão
            self.refused = getattr(error, "code", None) or "verificacao_recusada"
            return _E_ABORT

    def _post_delete(self, _, flags, item, result, created):
        try:
            self.deleted = result
            if result >= 0:
                self.entry = _item_path(created)
        except Exception:  # noqa: BLE001 - a recuperação procura a entrada pelo índice
            self.entry = None
        return _S_OK


def _send(path, before_delete):
    if _ole32.CoInitializeEx(None, _COINIT_APARTMENTTHREADED) < 0:
        raise RecycleRefused("lixeira_indisponivel")
    operation, item = c_void_p(), c_void_p()
    sink = _Sink(path, before_delete)
    try:
        _check(
            _ole32.CoCreateInstance(
                byref(_CLSID_FILE_OPERATION),
                None,
                _CLSCTX_INPROC_SERVER,
                byref(_IID_FILE_OPERATION),
                byref(operation),
            )
        )
        # SetOperationFlags (5), DeleteItem (18), PerformOperations (21) e
        # GetAnyOperationsAborted (22) na tabela de IFileOperation.
        _check(
            _call(operation, 5, DWORD)(
                operation,
                _FOF_NO_UI
                | _FOF_ALLOWUNDO
                | _FOFX_RECYCLEONDELETE
                | _FOFX_EARLYFAILURE,
            )
        )
        _check(
            _shell32.SHCreateItemFromParsingName(
                str(path), None, byref(_IID_SHELL_ITEM), byref(item)
            ),
            "caminho_ausente",
        )
        _check(_call(operation, 18, c_void_p, c_void_p)(operation, item, sink.pointer))
        performed = _call(operation, 21)(operation)
        aborted = BOOL()
        _call(operation, 22, POINTER(BOOL))(operation, byref(aborted))
        if sink.refused is not None:
            raise RecycleRefused(sink.refused)
        if performed < 0 or aborted or sink.deleted is None or sink.deleted < 0:
            code = (sink.deleted if sink.deleted is not None else performed) & 0xFFFF
            raise RecycleRefused(
                {5: "acesso_negado", 32: "arquivo_em_uso", 33: "arquivo_em_uso"}.get(
                    code, "lixeira_recusou"
                )
            )
        if not sink.entry:
            raise RecycleRefused("entrada_da_lixeira_ausente")
        return sink.entry
    finally:
        _release(item.value)
        _release(operation.value)
        _ole32.CoUninitialize()


def send_to_recycle_bin(path, before_delete=None):
    """Envia um arquivo ou uma pasta à Lixeira e devolve a entrada ``$R`` criada.

    ``before_delete`` roda dentro do receptor, imediatamente antes da exclusão.
    Se levantar uma exceção, a exclusão é cancelada. A operação roda numa thread
    própria, em apartamento STA, como o ``IFileOperation`` exige.
    """
    outcome = {}

    def run():
        try:
            outcome["entry"] = _send(Path(path), before_delete)
        except Exception as error:  # noqa: BLE001 - devolvida à thread chamadora
            outcome["error"] = error

    worker = threading.Thread(target=run, name="lixeira")
    worker.start()
    worker.join()
    if "error" in outcome:
        raise outcome["error"]
    return outcome["entry"]


# Capacidade e entradas --------------------------------------------------------


def capacity(path):
    """Configuração da Lixeira no volume do caminho, lida do registro do usuário.

    Retorna ``{"ativa": bool, "maximo_bytes": int | None}``. Sem configuração
    própria do volume, a capacidade fica ``None`` e só o receptor protege.
    """
    try:
        volume = win32file.GetVolumeNameForVolumeMountPoint(Path(path).anchor)
    except pywintypes.error:
        return {"ativa": False, "maximo_bytes": None}
    guid = volume[volume.find("{") : volume.find("}") + 1]
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, f"{_KEY}\\{guid}") as key:
            values = {}
            for name in ("NukeOnDelete", "MaxCapacity"):
                try:
                    values[name] = winreg.QueryValueEx(key, name)[0]
                except FileNotFoundError:
                    values[name] = None
    except FileNotFoundError:
        return {"ativa": True, "maximo_bytes": None}
    maximum = values["MaxCapacity"]
    return {
        "ativa": not values["NukeOnDelete"],
        "maximo_bytes": None if maximum is None else int(maximum) * 1024 * 1024,
    }


# Sem MaxCapacity no registro, o Windows usa um padrão que depende do volume.
# A estimativa fica abaixo dele: 5% do tamanho do volume.
_DEFAULT_SHARE = 0.05


def maximum_bytes(path):
    """Maior item que a Lixeira do volume aceita, configurado ou estimado."""
    settings = capacity(path)
    if settings["maximo_bytes"] is not None:
        return settings["maximo_bytes"]
    try:
        total = win32file.GetDiskFreeSpaceEx(Path(path).anchor)[1]
    except pywintypes.error:
        return 0
    return int(total * _DEFAULT_SHARE)


def fit_problem(path, size):
    """Motivo para não enviar um item deste tamanho, ou ``None`` se ele cabe."""
    if not capacity(path)["ativa"]:
        return "lixeira_desativada"
    if (size or 0) > maximum_bytes(path):
        return "maior_que_a_lixeira"
    return None


def _item_size(path):
    try:
        data = win32file.GetFileAttributesEx(str(path))
    except pywintypes.error:
        return None
    if data[0] & win32con.FILE_ATTRIBUTE_DIRECTORY:
        return 0
    return data[4]


def bin_folder(path, user_sid):
    """Pasta da Lixeira do usuário no volume do caminho."""
    return Path(Path(path).anchor) / _BIN / user_sid


def index_path(entry):
    entry = Path(entry)
    if not entry.name.startswith("$R"):
        raise ValueError("Entrada da Lixeira inválida.")
    return entry.with_name("$I" + entry.name[2:])


def _index_bytes(index):
    # O shell termina de gravar o índice logo depois de devolver a entrada e o
    # mantém aberto sem compartilhamento por alguns milissegundos.
    deadline = time.monotonic() + _INDEX_WAIT
    while True:
        try:
            handle = win32file.CreateFile(
                str(index),
                win32con.GENERIC_READ,
                win32con.FILE_SHARE_READ
                | win32con.FILE_SHARE_WRITE
                | win32con.FILE_SHARE_DELETE,
                None,
                win32con.OPEN_EXISTING,
                win32file.FILE_FLAG_OPEN_REPARSE_POINT,
                None,
            )
        except pywintypes.error as error:
            if error.winerror in (2, 3):
                raise FileNotFoundError(str(index)) from None
            if error.winerror == 32 and time.monotonic() < deadline:
                time.sleep(0.01)
                continue
            raise OSError("O índice da Lixeira não pôde ser lido.") from None
        try:
            _, data = win32file.ReadFile(handle, 4096)
            return data
        finally:
            handle.Close()


def read_index(index):
    """Caminho original, tamanho e hora da exclusão gravados no índice ``$I``."""
    data = _index_bytes(index)
    version, size, stamp = struct.unpack_from("<qqq", data)
    if version == 2:
        length = struct.unpack_from("<i", data, 24)[0]
        raw = data[28 : 28 + 2 * length]
    elif version == 1:
        raw = data[24 : 24 + 520]
    else:
        raise ValueError("Índice da Lixeira em formato desconhecido.")
    original = raw.decode("utf-16-le").split("\0", 1)[0]
    deleted = _EPOCH + timedelta(microseconds=stamp // 10)
    return {"original": original, "bytes": size, "excluido_em": deleted}


def find_entries(folder, original):
    """Entradas ``$R`` da pasta da Lixeira cujo índice aponta para ``original``."""
    found = []
    try:
        listing = list(win32file.FindFilesIterator(str(Path(folder) / "$I*")))
    except pywintypes.error:
        return found
    key = windows_key(str(original))
    for *_, name, _ in listing:
        index = Path(folder) / name
        try:
            if windows_key(read_index(index)["original"]) != key:
                continue
        except OSError, ValueError, struct.error:
            continue
        found.append(index.with_name("$R" + name[2:]))
    return found


def discard_index(entry, original):
    """Remove o índice ``$I`` de uma entrada já devolvida ao lugar original.

    O índice só guarda metadados da Lixeira, nunca conteúdo do operador. Sem
    ele, a Lixeira deixaria de mostrar uma entrada que não existe mais.
    """
    index = index_path(entry)
    if windows_key(read_index(index)["original"]) != windows_key(str(original)):
        raise ValueError("O índice da Lixeira não corresponde ao item restaurado.")
    deadline = time.monotonic() + _INDEX_WAIT
    while True:
        try:
            win32file.DeleteFile(str(index))
            return
        except pywintypes.error as error:
            if error.winerror == 32 and time.monotonic() < deadline:
                time.sleep(0.01)
                continue
            raise OSError("O índice da Lixeira não pôde ser descartado.") from None
