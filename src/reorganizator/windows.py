import errno
import os
import re
import stat
from contextlib import ExitStack, contextmanager
from ctypes import (
    POINTER,
    Structure,
    WinDLL,
    byref,
    c_longlong,
    create_unicode_buffer,
    sizeof,
)
from ctypes.wintypes import BOOL, DWORD, HANDLE, LPWSTR
from datetime import UTC
from pathlib import Path

import ntsecuritycon
import pywintypes
import win32api
import win32con
import win32file
import win32security

REPARSE_POINT = stat.FILE_ATTRIBUTE_REPARSE_POINT
DIRECTORY = stat.FILE_ATTRIBUTE_DIRECTORY
OFFLINE_ATTRIBUTES = stat.FILE_ATTRIBUTE_OFFLINE | 0x40000 | 0x400000
NONLOCAL_ATTRIBUTES = OFFLINE_ATTRIBUTES | 0x10000 | 0x100000
_OPEN_NO_RECALL = 0x00100000
_INVALID_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def valid_component(name):
    return name not in ("", ".", "..") and not (
        _INVALID_NAME.search(name) or os.path.isreserved(name)
    )


def windows_key(path):
    """Chave de comparação sem diferenciar caixa, como o Win32 em nomes NTFS.

    O Windows converte cada unidade para maiúscula, sem normalização Unicode e
    sem expandir caracteres como ``ß``.
    """
    return "".join(upper if len(upper := char.upper()) == 1 else char for char in path)


def local_path(value):
    path = Path(value).absolute()
    if not re.fullmatch(r"[A-Za-z]:\\", path.anchor) or not all(
        valid_component(part) for part in path.parts[1:]
    ):
        raise ValueError("Informe um caminho de unidade Windows válido.")
    return path


def _error_from_windows(error, *, strict_missing=False):
    code = error.winerror
    if code in (2, 3) or (not strict_missing and code in (15, 21, 53, 55, 64, 1167)):
        result = FileNotFoundError(errno.ENOENT, "Caminho indisponível.")
    elif code == 5:
        result = PermissionError(errno.EACCES, "Acesso negado.")
    else:
        result = OSError(errno.EIO, "Falha no acesso aos metadados do Windows.")
    # O executor registra o código original, por exemplo 32 para arquivo em uso.
    result.windows_code = code
    return result


@contextmanager
def path_handle(
    path,
    extra_access=0,
    *,
    share_write=True,
    share_read=True,
    no_recall=False,
    strict_missing=False,
):
    try:
        handle = win32file.CreateFile(
            str(path),
            ntsecuritycon.FILE_READ_ATTRIBUTES | extra_access,
            (win32con.FILE_SHARE_READ if share_read else 0)
            | (win32con.FILE_SHARE_WRITE if share_write else 0),
            None,
            win32con.OPEN_EXISTING,
            win32file.FILE_FLAG_OPEN_REPARSE_POINT
            | win32con.FILE_FLAG_BACKUP_SEMANTICS
            | (_OPEN_NO_RECALL if no_recall else 0),
            None,
        )
        try:
            info = win32file.GetFileInformationByHandle(handle)
            if info[0] & REPARSE_POINT:
                raise UnsafePathError("O caminho contém um ponto de nova análise.")
            yield handle, info
        finally:
            handle.Close()
    except pywintypes.error as error:
        raise _error_from_windows(error, strict_missing=strict_missing) from None


class UnsafePathError(OSError):
    pass


def directory_identity(info):
    _, _, _, _, volume, _, _, _, index_high, index_low = info
    return f"{volume}:{index_high}:{index_low}"


@contextmanager
def directory_handle(
    path,
    extra_access=0,
    *,
    expected_root=None,
    require_local=False,
    share_final_write=False,
):
    with ExitStack() as stack:
        for component in (*reversed(path.parents), path):
            access = (
                ntsecuritycon.FILE_LIST_DIRECTORY | extra_access
                if component == path
                else ntsecuritycon.FILE_TRAVERSE
            )
            handle, info = stack.enter_context(
                path_handle(
                    component,
                    access,
                    share_write=share_final_write and component == path,
                    no_recall=require_local,
                )
            )
            if not info[0] & DIRECTORY:
                raise NotADirectoryError("Um componente do caminho não é diretório.")
            if require_local and info[0] & NONLOCAL_ATTRIBUTES:
                raise UnsafePathError("Uma pasta do caminho tem localidade incerta.")
            if (
                expected_root
                and component == expected_root[0]
                and directory_identity(info) != expected_root[1]
            ):
                raise UnsafePathError("A identidade da raiz da varredura mudou.")
        final_path = win32file.GetFinalPathNameByHandle(handle, 0)
        if (
            final_path.removeprefix("\\\\?\\").rstrip("\\").casefold()
            != str(path).rstrip("\\").casefold()
        ):
            raise UnsafePathError("Use o caminho completo do diretório, sem aliases.")
        yield handle, info


class _FileBasicInfo(Structure):
    _fields_ = [
        ("created", c_longlong),
        ("accessed", c_longlong),
        ("written", c_longlong),
        ("changed", c_longlong),
        ("attributes", DWORD),
    ]


_kernel32 = WinDLL("kernel32", use_last_error=True)
_get_file_information = _kernel32.GetFileInformationByHandleEx
_get_file_information.argtypes = (HANDLE, DWORD, POINTER(_FileBasicInfo), DWORD)
_get_file_information.restype = BOOL
_set_file_information = _kernel32.SetFileInformationByHandle
_set_file_information.argtypes = (HANDLE, DWORD, POINTER(_FileBasicInfo), DWORD)
_set_file_information.restype = BOOL
_get_volume_by_handle = _kernel32.GetVolumeInformationByHandleW
_get_volume_by_handle.argtypes = (
    HANDLE,
    LPWSTR,
    DWORD,
    POINTER(DWORD),
    POINTER(DWORD),
    POINTER(DWORD),
    LPWSTR,
    DWORD,
)
_get_volume_by_handle.restype = BOOL

# O Google Drive para computador apresenta uma unidade virtual como FAT32 com
# armazenamento remoto. Esse volume não oferece vínculos físicos e informa zero.
_REMOTE_STORAGE = 0x00000100
_HARD_LINKS = 0x00400000


def local_ntfs(path):
    try:
        return (
            win32file.GetDriveType(path.anchor) == win32con.DRIVE_FIXED
            and bool(win32file.GetVolumeNameForVolumeMountPoint(path.anchor))
            and win32api.GetVolumeInformation(path.anchor)[4] == "NTFS"
        )
    except pywintypes.error:
        return False


def _drive_fs(file_system, flags):
    return (
        file_system == "FAT32"
        and bool(flags & _REMOTE_STORAGE)
        and not flags & _HARD_LINKS
    )


def drive_fs_volume(path):
    """Unidade virtual do Google Drive para computador, conferida pelo volume."""
    try:
        _, _, _, flags, file_system = win32api.GetVolumeInformation(path.anchor)
        return (
            win32file.GetDriveType(path.anchor) == win32con.DRIVE_FIXED
            and bool(win32file.GetVolumeNameForVolumeMountPoint(path.anchor))
            and _drive_fs(file_system, flags)
        )
    except pywintypes.error:
        return False


def drive_fs_label(path):
    """Rótulo do volume do Drive para computador, que traz a conta, ou ``None``.

    O cliente dá o mesmo número de série a todas as contas e troca o índice dos
    arquivos a cada reinício. O rótulo é o que distingue uma conta da outra.
    """
    if not drive_fs_volume(path):
        return None
    try:
        label = win32api.GetVolumeInformation(path.anchor)[0]
    except pywintypes.error:
        return None
    return f"drivefs:{label}" if label else None


_DRIVE_TYPES = {
    win32con.DRIVE_FIXED: "fixa",
    win32con.DRIVE_REMOTE: "rede",
    win32con.DRIVE_REMOVABLE: "removivel",
}


def volume_facts(path):
    """Fatos do volume que determinam o perfil da raiz, sem abrir arquivos.

    Retorna o tipo da unidade, o sistema de arquivos, os indicadores, o rótulo e
    o nome do volume (``\\\\?\\Volume{GUID}\\``). Campos que o Windows não
    informa ficam ``None``. Unidades criadas por ``SUBST`` não têm nome de volume.
    """
    anchor = path.anchor
    facts = {
        "tipo_unidade": _DRIVE_TYPES.get(win32file.GetDriveType(anchor), "outra"),
        "sistema_arquivos": None,
        "indicadores": 0,
        "rotulo": None,
        "volume": None,
    }
    try:
        label, _, _, flags, file_system = win32api.GetVolumeInformation(anchor)
    except pywintypes.error:
        return facts
    facts.update(sistema_arquivos=file_system, indicadores=flags, rotulo=label or None)
    try:
        facts["volume"] = win32file.GetVolumeNameForVolumeMountPoint(anchor) or None
    except pywintypes.error:
        pass
    return facts


def is_drive_fs(file_system, flags):
    return _drive_fs(file_system, flags)


def drive_fs_handle(handle):
    flags = DWORD()
    file_system = create_unicode_buffer(32)
    if not _get_volume_by_handle(
        int(handle), None, 0, None, None, byref(flags), file_system, 32
    ):
        return False
    return _drive_fs(file_system.value, flags.value)


def file_fingerprint(handle, info):
    attributes, _, _, modified, _, high, low, links, _, _ = info
    if (
        attributes & (DIRECTORY | NONLOCAL_ATTRIBUTES | REPARSE_POINT)
        # Zero vínculos só é aceito no volume sem suporte a vínculos físicos.
        or not (links == 1 or (links == 0 and drive_fs_handle(handle)))
        or win32file.GetFileType(handle) != win32file.FILE_TYPE_DISK
    ):
        raise UnsafePathError("A localidade ou a identidade do arquivo é incerta.")
    data = _FileBasicInfo()
    if not _get_file_information(
        int(handle), win32file.FileBasicInfo, byref(data), sizeof(data)
    ):
        raise OSError("Não foi possível conferir os metadados de precisão do arquivo.")
    if attributes != data.attributes or not (
        data.created and data.written and data.changed
    ):
        raise UnsafePathError("Os metadados do arquivo são incompletos ou divergentes.")
    size = (high << 32) + low
    fingerprint = f"{directory_identity(info)}:{data.created}:{data.written}:{data.changed}:{attributes}:{size}"
    return fingerprint, (size, modified.astimezone(UTC).isoformat(), attributes)


def copy_file_times(source_handle, copy_handle):
    """Leva à cópia as datas de criação e de modificação exatas da origem.

    ``SetFileTime`` do pywin32 passa por ``pywintypes.Time`` e perde a fração
    abaixo do milissegundo. Aqui os valores vão em unidades de 100 ns; zero nos
    demais campos significa "não alterar".
    """
    data = _FileBasicInfo()
    if not _get_file_information(
        int(source_handle), win32file.FileBasicInfo, byref(data), sizeof(data)
    ):
        raise OSError("Não foi possível ler as datas da origem.")
    times = _FileBasicInfo(created=data.created, written=data.written)
    if not _set_file_information(
        int(copy_handle), win32file.FileBasicInfo, byref(times), sizeof(times)
    ):
        raise OSError("Não foi possível gravar as datas da cópia.")


@contextmanager
def verified_file(path, root, root_identity, fingerprint, *, read_content=False):
    with (
        directory_handle(
            path.parent, expected_root=(root, root_identity), require_local=True
        ),
        path_handle(path, share_write=False, no_recall=True) as (metadata_handle, info),
    ):
        observed, _ = file_fingerprint(metadata_handle, info)
        if observed != fingerprint:
            raise UnsafePathError("O arquivo mudou após a varredura.")
        if not read_content:
            yield None
            return
        with path_handle(
            path, ntsecuritycon.FILE_READ_DATA, share_write=False, no_recall=True
        ) as (handle, info):
            before, _ = file_fingerprint(handle, info)
            if before != fingerprint:
                raise UnsafePathError("O arquivo mudou antes da leitura.")
            yield handle
            after, _ = file_fingerprint(
                handle, win32file.GetFileInformationByHandle(handle)
            )
            if after != before:
                raise UnsafePathError("O arquivo mudou durante a leitura.")


@contextmanager
def directory_entries(path, root, root_identity, expected_identity):
    with directory_handle(path, expected_root=(root, root_identity)) as (_, info):
        if directory_identity(info) != expected_identity:
            raise UnsafePathError("A identidade da pasta enfileirada mudou.")
        try:
            yield win32file.FindFilesIterator(str(path / "*"))
        except pywintypes.error as error:
            raise _error_from_windows(error) from None


@contextmanager
def readable_map(path):
    path = local_path(path)
    with (
        directory_handle(path.parent),
        path_handle(path, ntsecuritycon.FILE_READ_DATA, share_write=False) as (_, info),
    ):
        if info[0] & (DIRECTORY | OFFLINE_ATTRIBUTES):
            raise UnsafePathError(
                "Escolha um arquivo TXT regular e disponível localmente."
            )
        yield path


def current_user_sid():
    token = win32security.OpenProcessToken(
        win32api.GetCurrentProcess(), win32con.TOKEN_QUERY
    )
    try:
        user, _ = win32security.GetTokenInformation(token, win32security.TokenUser)
        return win32security.ConvertSidToStringSid(user)
    finally:
        token.Close()


def create_private_directory(path, user_sid, *, exist_ok=True):
    if win32file.GetDriveType(path.anchor) != win32con.DRIVE_FIXED:
        raise PermissionError("Use um volume local fixo para o catálogo.")
    if (
        not win32api.GetVolumeInformation(path.anchor)[3]
        & win32con.FILE_PERSISTENT_ACLS
    ):
        raise PermissionError(
            "O volume do catálogo precisa preservar permissões do Windows."
        )
    with directory_handle(path.parent):
        attributes = pywintypes.SECURITY_ATTRIBUTES()
        acl = f"D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;{user_sid})"
        attributes.SECURITY_DESCRIPTOR = (
            win32security.ConvertStringSecurityDescriptorToSecurityDescriptor(
                acl, win32security.SDDL_REVISION_1
            )
        )
        try:
            win32file.CreateDirectory(str(path), attributes)
        except pywintypes.error as error:
            if error.winerror != 183:
                raise _error_from_windows(error) from None
            if not exist_ok:
                raise FileExistsError("A pasta protegida já existe.") from None


def verify_private_permissions(handle, user_sid, *, directory=False):
    descriptor = win32security.GetSecurityInfo(
        handle,
        win32security.SE_FILE_OBJECT,
        win32security.OWNER_SECURITY_INFORMATION
        | win32security.DACL_SECURITY_INFORMATION,
    )
    owner = win32security.ConvertSidToStringSid(descriptor.GetSecurityDescriptorOwner())
    acl = descriptor.GetSecurityDescriptorDacl()
    sids = {user_sid, "S-1-5-18", "S-1-5-32-544"}
    if owner not in sids or acl is None:
        raise PermissionError("Permissões inseguras para o catálogo.")
    control, _ = descriptor.GetSecurityDescriptorControl()
    if directory and not control & win32security.SE_DACL_PROTECTED:
        raise PermissionError("A pasta do catálogo precisa de permissões próprias.")
    inherits_user_access = False
    for index in range(acl.GetAceCount()):
        (ace_type, flags), mask, *_, sid = acl.GetAce(index)
        sid_string = win32security.ConvertSidToStringSid(sid)
        if ace_type != win32security.ACCESS_ALLOWED_ACE_TYPE or sid_string not in sids:
            raise PermissionError("Permissões inseguras para o catálogo.")
        if (
            sid_string == user_sid
            and flags & win32con.OBJECT_INHERIT_ACE
            and mask & ntsecuritycon.FILE_ALL_ACCESS == ntsecuritycon.FILE_ALL_ACCESS
        ):
            inherits_user_access = True
    if directory and not inherits_user_access:
        raise PermissionError(
            "A proteção do catálogo precisa ser herdada pelos arquivos auxiliares."
        )
