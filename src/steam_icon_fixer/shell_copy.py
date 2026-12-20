"""Windows Shell authorization for new Steam shortcuts, without elevating the app."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def copy_shortcuts_with_consent(files: dict[Path, bytes]) -> dict[Path, str]:
    """Return errors by destination. Windows handles any required consent prompt."""
    if not files:
        return {}
    if sys.platform != "win32":
        return {p: "Permission denied" for p in files}
    errors: dict[Path, str] = {}
    destination = next(iter(files)).parent
    with TemporaryDirectory(prefix="SteamIconFixer-") as temp:
        staged = []
        for target, data in files.items():
            if target.parent != destination or target.suffix.lower() != ".url":
                errors[target] = "Unexpected shortcut destination"
                continue
            if os.path.lexists(target):
                errors[target] = "Shortcut already exists"
                continue
            src = Path(temp) / target.name
            src.write_bytes(data)
            staged.append(src)
        if not staged:
            return errors

        problem = "Windows denied the operation or it was cancelled"
        try:
            _shell_copy(staged, destination.absolute())
        except OSError as exc:
            problem = str(exc)
        # A cancelled batch can have completed some copies. Back up only verified files.
        for src in staged:
            target = destination / src.name
            try:
                if target.is_symlink() or target.read_bytes() != files[target]:
                    errors[target] = "Could not verify the new shortcut"
            except OSError:
                errors[target] = problem
    return errors


def _shell_copy(sources: list[Path], destination: Path) -> None:
    """IFileOperation on the calling worker's STA. No overwrite auto-confirmation."""
    import ctypes as c
    from uuid import UUID

    ole = c.OleDLL("ole32")
    shell = c.OleDLL("shell32")
    ptr = c.c_void_p
    objects: list[c.c_void_p] = []

    def guid(value: str):
        return (c.c_ubyte * 16).from_buffer_copy(UUID(value).bytes_le)

    def method(obj, index, *types):
        vtable = c.cast(obj, c.POINTER(c.POINTER(ptr))).contents
        return c.WINFUNCTYPE(c.HRESULT, ptr, *types)(vtable[index])

    def item(path: Path):
        obj = ptr()
        shell.SHCreateItemFromParsingName(c.c_wchar_p(str(path)), None, iid_item, c.byref(obj))
        objects.append(obj)
        return obj

    clsid = guid("3AD05575-8857-4850-9277-11B85BDB8E09")
    iid_operation = guid("947AAB5F-0A5C-4C13-B4D6-4BF7836FC9F8")
    iid_item = guid("43826D1E-E718-42EE-BC55-A1E261C37BFE")
    ole.CoInitializeEx(None, 2)  # COINIT_APARTMENTTHREADED
    try:
        op = ptr()
        ole.CoCreateInstance(clsid, None, 1, iid_operation, c.byref(op))
        objects.append(op)
        # FOF_SILENT | FOF_NOERRORUI | FOFX_SHOWELEVATIONPROMPT
        method(op, 5, c.c_uint)(op, 0x0004 | 0x0400 | 0x00040000)
        dest = item(destination)
        copy_item = method(op, 16, ptr, ptr, c.c_wchar_p, ptr)
        for src in sources:
            copy_item(op, item(src), dest, src.name, None)
        method(op, 21)(op)  # PerformOperations
    finally:
        for obj in reversed(objects):
            release = c.cast(obj, c.POINTER(c.POINTER(ptr))).contents[2]
            c.WINFUNCTYPE(c.c_ulong, ptr)(release)(obj)
        c.windll.ole32.CoUninitialize()
