"""Windows Shell integration. Shell Links are serialized in memory, never via Save(path)."""
import ctypes as C
from ctypes import wintypes as W
from contextlib import contextmanager
from dataclasses import dataclass
import uuid

user = C.WinDLL("user32", use_last_error=True)
ole = C.OleDLL("ole32")
kernel = C.WinDLL("kernel32", use_last_error=True)
P, U, L, WP, LP = C.c_void_p, C.c_uint, C.c_long, C.c_size_t, C.c_ssize_t
S = C.c_wchar_p
MAX_LINK = 4 * 1024 * 1024
BUFFER = 32768


def api(dll, name, result, *args):
    func = getattr(dll, name)
    func.argtypes, func.restype = args, result
    return func


def guid(value):
    return C.create_string_buffer(uuid.UUID(value).bytes_le, 16)


CLSID_LINK = guid("00021401-0000-0000-C000-000000000046")
IID_LINK = guid("000214F9-0000-0000-C000-000000000046")
IID_STREAM = guid("00000109-0000-0000-C000-000000000046")
new_stream = api(C.WinDLL("shlwapi"), "SHCreateMemStream", P, P, U)


def call(obj, slot, types=(), *args):
    table = C.cast(obj, C.POINTER(C.POINTER(P))).contents
    fn = C.WINFUNCTYPE(L, P, *types)(table[slot])
    hr = fn(obj, *args)
    if hr < 0:
        raise OSError(f"Shell 接口 {slot} 失败 (0x{hr & 0xffffffff:08X})")
    return hr


@contextmanager
def shell_link(raw=None):
    # COINIT_APARTMENTTHREADED. All COM objects stay on their creating thread.
    ole.CoInitializeEx(None, 2)
    link, persist = P(), P()
    try:
        ole.CoCreateInstance(C.byref(CLSID_LINK), None, 1, C.byref(IID_LINK), C.byref(link))
        call(link, 0, (P, P), C.byref(IID_STREAM), C.byref(persist))
        if raw is not None:
            stream = new_stream(raw, len(raw))
            if not stream:
                raise MemoryError
            try:
                call(persist, 5, (P,), stream)  # IPersistStream::Load
            finally:
                call(stream, 2)
        yield link, persist
    finally:
        for obj in (persist, link):
            if obj:
                call(obj, 2)
        ole.CoUninitialize()


def serialize(persist):
    stream = new_stream(None, 0)
    if not stream:
        raise MemoryError
    try:
        call(persist, 6, (P, L), stream, 0)  # Save to IStream
        size = C.c_ulonglong()
        seek = (C.c_longlong, U, P)
        call(stream, 5, seek, 0, 2, C.byref(size))
        if not 76 <= size.value <= MAX_LINK:
            raise ValueError("Shell 生成的快捷方式大小异常")
        call(stream, 5, seek, 0, 0, None)
        data = C.create_string_buffer(size.value)
        read = U()
        call(stream, 3, (P, U, P), data, size.value, C.byref(read))
        if read.value != size.value:
            raise OSError("无法完整读取 Shell 快捷方式")
        return data.raw
    finally:
        call(stream, 2)


@dataclass(frozen=True)
class Link:
    target: str
    arguments: str
    directory: str
    hotkey: int
    show: int
    description: str
    icon: str
    index: int

    @property
    def settings(self):
        return (self.target, self.arguments, self.directory, self.hotkey, self.show, self.description)


def properties(link):
    buf = C.create_unicode_buffer(BUFFER)

    def get(slot, extra=(), *args):
        buf[0] = "\0"
        call(link, slot, (S, C.c_int) + extra, buf, BUFFER, *args)
        return buf.value

    key, show, idx = W.WORD(), C.c_int(), C.c_int()
    call(link, 12, (P,), C.byref(key))
    call(link, 14, (P,), C.byref(show))
    icon = get(16, (P,), C.byref(idx))
    return Link(get(3, (P, U), None, 4), get(10), get(8), key.value,
                show.value, get(6), icon, idx.value)


def read_link(raw):
    with shell_link(raw) as (link, _):
        return properties(link)
