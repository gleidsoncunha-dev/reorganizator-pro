"""Operações de disco para a homologação local da migração."""

from ctypes import (
    Structure,
    WinDLL,
    addressof,
    byref,
    c_long,
    c_size_t,
    c_void_p,
    create_string_buffer,
    memmove,
    sizeof,
)
from ctypes.wintypes import DWORD, HANDLE, WCHAR
from hashlib import sha256

import win32file

from ..windows import (
    DIRECTORY,
    NONLOCAL_ATTRIBUTES,
    REPARSE_POINT,
    UnsafePathError,
    directory_identity,
    file_fingerprint,
    path_handle,
    windows_key,
)

_MAX_BYTES = 64 * 1024 * 1024


class _FileRenameInfo(Structure):
    _fields_ = [
        ("flags", DWORD),
        ("root", HANDLE),
        ("length", DWORD),
        ("name", WCHAR * 1),
    ]


class _IoStatusBlock(Structure):
    _fields_ = [("status", c_void_p), ("information", c_size_t)]


_ntdll = WinDLL("ntdll")
_set_file_information = _ntdll.NtSetInformationFile
_set_file_information.argtypes = (HANDLE, c_void_p, c_void_p, DWORD, DWORD)
_set_file_information.restype = c_long
_to_win32_error = _ntdll.RtlNtStatusToDosError
_to_win32_error.argtypes = (c_long,)
_to_win32_error.restype = DWORD


class RenameError(OSError):
    def __init__(self, winerror):
        self.code = f"win32_{winerror}"
        self.windows_code = winerror
        super().__init__("O Windows recusou a renomeação ou a exclusão.")


def rename_without_replacement(handle, destination, destination_parent):
    # O nome é resolvido no próprio diretório de destino que foi conferido.
    encoded = destination.name.encode("utf-16-le")
    length = max(
        sizeof(_FileRenameInfo), _FileRenameInfo.name.offset + len(encoded) + 2
    )
    buffer = create_string_buffer(length)
    header = _FileRenameInfo.from_buffer(buffer)
    header.root = int(destination_parent)
    header.length = len(encoded)
    memmove(addressof(buffer) + _FileRenameInfo.name.offset, encoded, len(encoded))
    # flags = 0: não substituir. A API renomeia o próprio handle e não copia.
    status_block = _IoStatusBlock()
    file_rename_information = 10
    status = _set_file_information(
        int(handle), byref(status_block), buffer, length, file_rename_information
    )
    if status != 0:
        raise RenameError(_to_win32_error(status))


class _FileDispositionInfo(Structure):
    _fields_ = [("delete", c_long)]


def delete_empty_directory(handle):
    """Marca para exclusão a pasta aberta com acesso DELETE.

    O sistema de arquivos recusa a marcação se a pasta tiver qualquer filho, então
    a conferência de vazio e a exclusão são uma única chamada. A pasta some quando
    o último handle for fechado.
    """
    information = _FileDispositionInfo(1)
    status_block = _IoStatusBlock()
    file_disposition_information = 13
    status = _set_file_information(
        int(handle),
        byref(status_block),
        byref(information),
        sizeof(information),
        file_disposition_information,
    )
    if status != 0:
        raise RenameError(_to_win32_error(status))


def is_absent(path):
    try:
        with path_handle(path, no_recall=True, strict_missing=True):
            return False
    except FileNotFoundError:
        return True


def verify_name(handle, path):
    actual = win32file.GetFinalPathNameByHandle(handle, 0).removeprefix("\\\\?\\")
    if windows_key(actual) != windows_key(str(path)):
        raise UnsafePathError("A localização do arquivo diverge do caminho conferido.")


def verify_directory(handle, path, identity):
    info = win32file.GetFileInformationByHandle(handle)
    if (
        not info[0] & DIRECTORY
        or info[0] & (NONLOCAL_ATTRIBUTES | REPARSE_POINT)
        or directory_identity(info) != identity
    ):
        raise UnsafePathError("A pasta de destino mudou desde a conferência.")
    verify_name(handle, path)


def evidence(handle, *, expected=None, allow_rename=False):
    before, (size, _, _) = file_fingerprint(
        handle, win32file.GetFileInformationByHandle(handle)
    )
    if expected is not None:
        same = (
            stable_identity(before) == stable_identity(expected)
            if allow_rename
            else before == expected
        )
        if not same:
            raise UnsafePathError("A impressão digital do arquivo mudou.")
    if size > _MAX_BYTES:
        raise UnsafePathError("O arquivo excede o limite do laboratório.")
    digest = sha256()
    win32file.SetFilePointer(handle, 0, 0)
    remaining = size
    while remaining:
        status, chunk = win32file.ReadFile(handle, min(remaining, 1024 * 1024))
        if status or not chunk:
            raise UnsafePathError("A leitura de integridade ficou incompleta.")
        digest.update(chunk)
        remaining -= len(chunk)
    after, _ = file_fingerprint(handle, win32file.GetFileInformationByHandle(handle))
    if before != after:
        raise UnsafePathError("O arquivo mudou durante a conferência.")
    return before, digest.hexdigest()


def stable_identity(fingerprint):
    # A renomeação altera ChangeTime. Os demais campos e o hash devem coincidir.
    return tuple(
        value for index, value in enumerate(fingerprint.split(":")) if index != 5
    )
