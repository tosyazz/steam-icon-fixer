"""Windows integration tests. Exercise only our executable and disposable shortcuts."""
import ctypes as C
from pathlib import Path
import shutil
import subprocess
import sys
import time
import tempfile
import struct

from win_shell import api, user, kernel, S, U, P, WP, LP, shell_link, call, serialize, read_link
from brand import ico
import win_shell as shell


def fingerprint(path):
    st = path.stat()
    return st.st_ino, getattr(st, "st_birthtime_ns", st.st_ctime_ns)


def link_bytes():
    with shell.shell_link() as (link, stream):
        for slot, value in ((20, r"C:\Test Library\Steam.exe"), (11, '-applaunch 440 -windowed'),
                            (9, r"C:\Test Library"), (7, "原始说明")):
            shell.call(link, slot, (shell.S,), value)
        shell.call(link, 13, (C.c_ushort,), 0x0643)
        shell.call(link, 15, (C.c_int,), 3)
        return shell.serialize(stream)


def send_drop(hwnd, paths):
    """Emulate the Explorer WM_DROPFILES payload with multiple UTF-16 paths."""
    payload = struct.pack("<IiiII", 20, 0, 0, 0, 1) + (
        "\0".join(map(str, paths)) + "\0\0").encode("utf-16-le")
    api, k, p, u = shell.api, shell.kernel, shell.P, shell.U
    handle = api(k, "GlobalAlloc", p, u, C.c_size_t)(0x42, len(payload))
    address = api(k, "GlobalLock", p, p)(handle)
    C.memmove(address, payload, len(payload))
    api(k, "GlobalUnlock", u, p)(handle)
    if not api(shell.user, "PostMessageW", u, p, u, shell.WP, shell.LP)(hwnd, 0x233, handle, 0):
        raise C.WinError(C.get_last_error())




EXE = Path(sys.argv[1] if len(sys.argv)>1 else "dist/SteamIconFixer.exe").resolve()
CB = C.WINFUNCTYPE(U,P,LP)

def windows(process):
    found = {}
    @CB
    def enum(hwnd,ref):
        pid = U()
        api(user,"GetWindowThreadProcessId",U,P,P)(hwnd,C.byref(pid))
        if process.pid == pid.value and api(user,"IsWindowVisible",U,P)(hwnd):
            buf = C.create_unicode_buffer(2048)
            api(user,"GetWindowTextW",U,P,S,U)(hwnd,buf,len(buf))
            found[hwnd] = buf.value
        return 1
    api(user,"EnumWindows",U,CB,LP)(enum,0)
    return found

def wait(proc, until, visible):
    start = time.monotonic()
    while time.monotonic()-start < 8:
        wins = windows(proc)
        if proc.poll() is not None or set(wins) != set(visible):
            raise AssertionError(("expected the same main window and no dialogs",wins))
        if until(): return
        time.sleep(.025)
    raise AssertionError("timeout")

def main_window(proc):
    for _ in range(200):
        wins = windows(proc)
        if wins or proc.poll() is not None: break
        time.sleep(.025)
    assert len(wins) == 1 and next(iter(wins.values())).startswith("Steam 图标修复 v"), wins
    return next(iter(wins))

def assert_simple_ui(hwnd):
    buttons = []
    @CB
    def visit(child, ref):
        cls, title = C.create_unicode_buffer(200), C.create_unicode_buffer(200)
        api(user, "GetClassNameW", U, P, S, U)(child, cls, len(cls))
        if "button" in cls.value.lower():
            api(user, "SendMessageW", LP, P, U, WP, P)(child, 0x000d, len(title), title)
            buttons.append(title.value)
        return 1
    api(user, "EnumChildWindows", U, P, CB, LP)(hwnd, visit, 0)
    assert buttons in (["一键修复 CDN"], ["还原 CDN"]), buttons
    print("one CDN button, no checkboxes: OK",flush=True)

def close(proc):
    for h in windows(proc):
        api(user,"PostMessageW",U,P,U,WP,LP)(h,0x10,0,0)
    proc.wait(timeout=5)

def test():
    snapshot = lambda: [(p.name,p.stat().st_mtime_ns,p.stat().st_size) for p in EXE.parent.iterdir()]
    before = snapshot()
    staging = Path("build").absolute()
    staging.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=staging) as tmp:
        base = Path(tmp)
        cwd = base / "run"
        cwd.mkdir()
        dest = base / "OneDrive" / "桌面"
        dest.mkdir(parents=True)
        icon = base / "图标.ico"
        icon.write_bytes(ico((16,32)))
        url = dest / "快捷方式.url"
        lnk = dest / "第二项.lnk"
        bad = dest / "非游戏.url"
        bad.write_bytes(b"[InternetShortcut]\nURL=https://example.org\n")
        data = "[InternetShortcut]\r\nURL=steam://rungameid/440\r\nIconFile=" + str(icon) + "\r\nIconIndex=8\r\n[other]\nIconFile=keep"
        source = data.encode("utf-16")
        expected = data.replace("Index=8","Index=0").encode("utf-16")
        with shell_link(link_bytes()) as (link,stream):
            call(link,17,(S,C.c_int),str(icon),5)
            raw = serialize(stream)
        prev = read_link(raw)
        def reset():
            url.write_bytes(source)
            lnk.write_bytes(raw)
            return [fingerprint(p) for p in (url,lnk)]
        def check(ids, both):
            assert ids == [fingerprint(p) for p in (url,lnk)]
            assert url.read_bytes() == expected
            after = read_link(lnk.read_bytes())
            assert prev.settings == after.settings and after.index == (0 if both else 5) and prev.icon == after.icon
        def completed(proc,h,ids,both):
            wait(proc,lambda: url.read_bytes()==expected and (not both or lnk.read_bytes()!=raw),[h])
            t = time.monotonic()
            wait(proc,lambda:time.monotonic()-t>.4,[h])
            check(ids,both)
        for both in (False,True):
            ids = reset()
            proc = subprocess.Popen([str(EXE),str(url)]+([str(lnk)] if both else []),cwd=cwd)
            try:
                h = main_window(proc)
                completed(proc,h,ids,both)
                ids = reset()
                send_drop(h,[url,lnk])
                completed(proc,h,ids,True)
                print("EXE drop and next batch in the same window, no dialogs:",1+int(both),"OK",flush=True)
            finally:
                if proc.poll() is None: close(proc)
        proc = subprocess.Popen([str(EXE)],cwd=cwd)
        try:
            h = main_window(proc)
            time.sleep(.25)
            assert_simple_ui(h)
            for both in (False,True):
                ids = reset()
                send_drop(h,[url,lnk] if both else [url])
                completed(proc,h,ids,both)
                print("WM_DROPFILES, no additional windows:",1+int(both),"OK",flush=True)
            ids = reset()
            original = bad.read_bytes()
            send_drop(h,[bad,url,lnk])
            wait(proc,lambda: url.read_bytes()==expected and lnk.read_bytes()!=raw,[h])
            time.sleep(.3)
            assert bad.read_bytes() == original
            check(ids,True)
            print("batch continues after invalid file: OK",flush=True)
        finally: close(proc)
        assert proc.returncode == 0 and snapshot()==before and not list(cwd.iterdir())
        print("original file IDs, creation times, settings and clean directories: OK")

        # A portable copy on the simulated desktop should work regardless of the launch directory.
        portable = dest / EXE.name
        shutil.copyfile(EXE, portable)
        games = dest / "游戏"
        games.mkdir()
        untouched = dest / "未拖入.url"
        untouched.write_bytes(source)
        linked = dest / "硬链接.url"
        linked.hardlink_to(untouched)
        def unchanged():
            return {p.relative_to(base): (p.read_bytes() if p.is_file() else None)
                    for p in base.rglob("*") if p not in (url, lnk)}
        for launch_dir in (dest, cwd, base):
            if launch_dir == cwd:
                lnk = games / "子目录.lnk"
            if launch_dir == base:
                url = games / "子目录.url"
            ids = reset()
            tree = unchanged()
            proc = subprocess.Popen([str(portable), str(url), str(lnk)], cwd=launch_dir)
            try:
                h = main_window(proc)
                completed(proc, h, ids, True)
                assert unchanged() == tree
                ids = reset()
                send_drop(h, [linked, url, lnk])
                completed(proc, h, ids, True)
                assert unchanged() == tree
            finally:
                if proc.poll() is None: close(proc)
            assert proc.returncode == 0 and unchanged() == tree
            print("desktop EXE, same folder and subfolders, no extra files, hard links intact:",
                  launch_dir.relative_to(base), "OK", flush=True)

if __name__ == "__main__": test()
