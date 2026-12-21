"""Collect the Tcl/Tk runtime without data files this app never asks Tk to load.

PyInstaller's standard ``hook-_tkinter.py`` copies every Tcl data file.  That
includes Tcl's timezone database (only for its ``clock`` command), legacy
non-Windows character-set tables, and message catalogs for dozens of languages
that are not part of the app's Chinese/English interface.  Keep the core
Tcl/Tk scripts, Tk dialog data, and every Windows ``cp*.enc`` code page so
Tkinter continues to work for any Windows system locale.
"""

from PyInstaller.utils.hooks.tcl_tk import tcltk_info


def _keep_encoding(name: str) -> bool:
    # Windows ANSI code pages cover every system locale Tkinter can start in.
    # ASCII and ISO-8859-1 are tiny generic tables; other legacy encodings
    # (EBCDIC, Mac, ISO-2022, CJK non-Windows tables, ...) are never requested.
    return name.startswith("cp") or name in ("ascii.enc", "iso8859-1.enc")


def _keep_message_catalog(name: str) -> bool:
    # Tk falls back to its built-in English messages if a locale catalog is not
    # present.  The app itself ships only English and Simplified Chinese.
    return name.startswith(("en", "zh"))


def _wanted(destination: str) -> bool:
    parts = destination.replace("/", "\\").lower().split("\\")
    # The app uses WinHTTP, and never loads Tcl tests or the Tk logo gallery.
    if parts[:2] == ["_tk_data", "images"] or "http1.0" in parts:
        return False
    if parts[-1].endswith(".tm") and parts[-1].startswith(("http-", "tcltest-")):
        return False
    if "tzdata" in parts:
        return False
    if len(parts) >= 2 and parts[-2] == "encoding":
        return _keep_encoding(parts[-1])
    if len(parts) >= 2 and parts[-2] == "msgs":
        return _keep_message_catalog(parts[-1])
    return True


def hook(hook_api):
    if tcltk_info.tcl_data_missing:
        raise SystemExit(f"ERROR: Tcl data/library directory ({tcltk_info.tcl_data_dir!r}) could not be collected!")
    if tcltk_info.tk_data_missing:
        raise SystemExit(f"ERROR: Tk data/library directory ({tcltk_info.tk_data_dir!r}) could not be collected!")
    hook_api.add_datas([entry for entry in tcltk_info.data_files if _wanted(entry[0])])
