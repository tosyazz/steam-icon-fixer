# SteamIconFixer

Repair missing, blank or generic icons on Steam game shortcuts in Windows.

[简体中文](README.md) · [Download a release](../../releases/latest)

## Usage

Use Windows 10 or 11 x64 with Steam installed. Download either executable. Neither requires a separate Python installation.

| File | Purpose |
| --- | --- |
| `SteamIconFixer.exe` | Desktop interface |
| `SteamIconFixer-CLI.exe` | Scanning, previews and batch repairs in a terminal |

1. **Blank icons**. Review the scan in **Shortcuts**. Repair one game or all detected issues.
2. **Missing shortcuts**. Select games in **Add shortcuts**. Games that already have shortcuts are checked and skipped.
3. **New games keep getting blank icons**. Use **Diagnose & fix** to check downloads, Steam’s icon folder and shortcut paths. Changes to hosts require separate confirmation.
4. **Icons still look blank**. Try **Refresh desktop**. Finish any file transfers before rebuilding the icon cache, which clears icon and thumbnail caches and restarts Explorer.

<!-- Screenshot placeholder for the shortcut scan and game selection views using a simulated desktop. -->

## How it works

SteamIconFixer reads `clienticon` from Steam AppInfo. It first looks for the official ICO in `Steam\steam\games`. If no usable file is available and downloads are enabled, it tries Steam’s CDN and validates the result. Repairs update `IconFile` and `IconIndex` in the `.url` file while preserving the launch URL.

- Icons go into the existing Steam icon folder. Failed writes are reported. Cache repair backs up corrupt ICOs before replacing them.
- Settings and logs stay in memory. The app creates no data folders or shortcut restore points. Each executable unpacks in the system temporary directory and cleans up on normal exit. Cross-volume replacements briefly stage a file beside the destination.
- Close the app and delete the EXE to remove it. Repaired icons, shortcuts and confirmed hosts changes remain. Future games still depend on Steam downloads. Optional monitoring only runs while the app is open.

## CLI and source

```powershell
.\SteamIconFixer-CLI.exe scan
.\SteamIconFixer-CLI.exe fix --dry-run
.\SteamIconFixer-CLI.exe fix
.\SteamIconFixer-CLI.exe create --all
```

Use `--help` for all options. To run from source with Python 3.10 or later, run these commands from the repository root.

```powershell
python -m pip install -e .
python -m steam_icon_fixer
```

To test and build standalone executables on Windows, use the same Python environment.

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest
python scripts/build_exe.py
python scripts/build_exe.py --console
```

## Notes and disclaimer

This is an independent third-party utility. Ordinary scans and repairs usually run without elevation. Changes to hosts affect other applications and may require administrator access. Check any intentional proxy or network mappings before proceeding. The app backs up hosts in its original folder. Settings can undo a matching change.

## License

[MIT](LICENSE)
