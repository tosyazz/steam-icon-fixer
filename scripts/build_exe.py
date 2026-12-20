"""Build a standalone Windows executable for SteamIconFixer using PyInstaller."""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENTRY_SCRIPT = ROOT / "scripts" / "_pyinstaller_entry.py"
DIST_DIR = ROOT / "dist"
PACKAGE_DIR = ROOT / "src" / "steam_icon_fixer"


_EXCLUDED_MODULES = (
    # Heavy Pillow optional codecs/engines unused by SteamIconFixer (saves ~5.3 MB compressed)
    "PIL.AvifImagePlugin",
    "PIL._avif",
    "PIL._imagingft",
    "PIL.ImageCms",
    "PIL._imagingcms",
    "PIL.ImageMath",
    "PIL._imagingmath",
    "PIL.ImageMorph",
    "PIL._imagingmorph",
    "PIL.ImageQt",
    "PIL.FpxImagePlugin",
    "PIL.MicImagePlugin",
    "PIL.PdfParser",
    # Unused stdlib modules (keep decimal: PIL.PngImagePlugin imports fractions -> decimal)
    "unittest",
    "pydoc",
    "doctest",
    "sqlite3",
    "_sqlite3",
    "multiprocessing",
    "asyncio",
    "tkinter.test",
    "xmlrpc",
    "ftplib",
    "smtplib",
    "imaplib",
    "poplib",
    "telnetlib",
    "test",
)


def build(*, console: bool = False, portable: bool = False) -> Path:
    # Supply the portable default before user arguments, so an explicit
    # --backup-dir still takes precedence. Never change Windows shell paths.
    defaults = (
        '["--backup-dir", str(Path(sys.executable).parent / "SteamIconFixer-data" / "backups")]'
        if portable
        else "[]"
    )
    ENTRY_SCRIPT.write_text(
        "from steam_icon_fixer.cli import main\n"
        "from pathlib import Path\n"
        "import sys\n"
        "if __name__ == '__main__':\n"
        f"    raise SystemExit(main({defaults} + sys.argv[1:]))\n",
        encoding="utf-8",
    )

    exe_name = "SteamIconFixer-CLI" if console else "SteamIconFixer"
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--optimize",
        "2",
        "--additional-hooks-dir",
        str(ROOT / "scripts" / "hooks"),
        "--collect-data",
        "customtkinter",
        "--icon",
        str(PACKAGE_DIR / "app.ico"),
        "--add-data",
        f"{PACKAGE_DIR / 'app.ico'}:steam_icon_fixer",
        "--name",
        exe_name,
        "--paths",
        str(ROOT / "src"),
    ]
    for mod in _EXCLUDED_MODULES:
        cmd.extend(["--exclude-module", mod])
    if portable:
        # Opt in only when running from a trusted, writable working directory.
        cmd.extend(["--runtime-tmpdir", "."])
    if not console:
        cmd.append("--windowed")

    cmd.append(str(ENTRY_SCRIPT))
    env = os.environ.copy()
    if sys.platform == "win32":
        # Do not collect DLLs from unrelated apps installed on the build host.
        windows = Path(os.environ["SYSTEMROOT"])
        env["PATH"] = os.pathsep.join(map(str, (
            Path(sys.executable).parent, Path(sys.base_prefix), Path(sys.base_prefix) / "DLLs",
            windows / "System32", windows,
        )))
    try:
        subprocess.run(cmd, cwd=ROOT, env=env, check=True)
    finally:
        ENTRY_SCRIPT.unlink(missing_ok=True)

    artifact = DIST_DIR / f"{exe_name}.exe"
    if artifact.is_file():
        digest = hashlib.sha256()
        with artifact.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        sha256 = digest.hexdigest()
        (DIST_DIR / f"{exe_name}.exe.sha256").write_text(
            f"{sha256}  {artifact.name}\n",
            encoding="utf-8",
        )
        print(f"Built: {artifact} (SHA256: {sha256})")
    return artifact


if __name__ == "__main__":
    build(console="--console" in sys.argv, portable="--portable" in sys.argv)
