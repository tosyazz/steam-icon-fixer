# SteamIconFixer

<p align="center">
  <b>One-click repair for blank/missing Steam desktop shortcut icons on Windows</b><br>
  <a href="README.md">简体中文</a> | English
</p>

<p align="center">
  <img alt="Platform" src="https://img.shields.io/badge/platform-Windows%2010%2F11-0078D6?logo=windows">
  <img alt="Python" src="https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python">
  <img alt="License" src="https://img.shields.io/badge/license-MIT-2ea44f">
</p>

---

## Why Steam Shortcut Icons Disappear

Steam creates Windows Internet Shortcut (`.url`) files pointing to local `.ico` files inside `<Steam>\steam\games\<sha1>.ico`. They frequently turn into blank white page / globe icons after:

- Reinstalling Windows or moving Steam to another drive
- Cleaning caches or Steam failing to finish downloading icon files (leaving 0-byte or missing `.ico` files)
- OneDrive Desktop redirection or stale Windows Explorer icon cache (`iconcache_*.db`)

**SteamIconFixer** automatically diagnoses broken Steam `.url` shortcuts, restores valid multi-resolution `.ico` icons through a 4-tier fallback pipeline, refreshes Windows' icon cache without rebooting, and lets you batch-generate missing desktop shortcuts for installed Steam games — with automatic backups before every change.

---

## Key Features

- **4-Tier Icon Resolution Pipeline**
  1. **Local Steam Cache**: Finds matching valid `.ico` in `<Steam>\steam\games\`.
  2. **Local `appcache\librarycache`**: Supports both classic flat (`<appid>_icon.jpg`) and modern nested (`librarycache\<appid>\*`) Steam layouts, converting to crisp multi-resolution `.ico` (16–256px).
  3. **Steam Official CDN Fallback** *(optional)*: Downloads official `.ico`/`.jpg` icons from Steam CDN or Steam Community app hub (no API key required).
  4. **Pure-Python `.exe` PE Icon Extraction** *(optional)*: Locates the installed game's main executable across all Steam libraries (`libraryfolders.vdf`) and losslessly extracts its embedded `RT_GROUP_ICON` / `RT_ICON` resource.
- **Batch Generate Missing Shortcuts**: Lists all installed Steam games across every drive that don't have a Desktop shortcut yet and creates them with verified icons in one click.
- **No-Reboot Windows Icon Cache Refresh**: Triggers `SHChangeNotify` + `ie4uinit.exe -show` automatically, plus an opt-in **Deep Cache Rebuild** (`iconcache_*.db` reset + Explorer restart) for stubborn caches.
- **OneDrive-Aware & Custom Folders**: Uses Windows Known Folder API (`SHGetKnownFolderPath`) so OneDrive-redirected Desktops work out of the box, plus Public Desktop, Start Menu, and custom folders.
- **Automatic Backups & One-Click Rollback**: Snapshots every modified/created `.url` file before touching disk (`%LOCALAPPDATA%\SteamIconFixer\backups`).
- **Bilingual GUI + Full CLI**: Clean CustomTkinter desktop app with real icon previews, responsive regular/compact layouts, instant Chinese/English switching, and System/Light/Dark themes. The CLI supports `--dry-run` and `--json`.

---

## Quick Start

### Option 1: Portable Windows `.exe` (No Python Required)

Download `SteamIconFixer.exe` from the [GitHub Releases](../../releases) page and double-click to launch the GUI.

The app checks the desktop and Steam Start menu folders on launch. Choose **Repair all icons** or repair a single game. If the icons pass the check but still look blank, choose **Refresh desktop**. Use **Add shortcuts** for installed games that have no shortcut yet. **Restore points** lets you undo changes. Open **Settings** for folders, download options, language, appearance and logs.

### Option 2: Run from Source

```powershell
git clone https://github.com/tosyazz/steam-icon-fixer.git
cd steam-icon-fixer
pip install -e .

# Launch GUI
steam-icon-fixer
# or
python -m steam_icon_fixer
```

---

## CLI Usage

```powershell
# Scan Desktop & Start Menu shortcuts (read-only)
steam-icon-fixer scan
steam-icon-fixer scan --json

# Preview repairs without writing any files
steam-icon-fixer fix --dry-run

# Repair all broken Steam shortcuts (automatically creates backup + refreshes icon cache)
steam-icon-fixer fix

# Repair offline using only local Steam cache + game .exe extraction
steam-icon-fixer fix --no-online

# Scan custom folders recursively
steam-icon-fixer fix --dirs "D:\GameShortcuts" --recursive

# List installed games missing from Desktop
steam-icon-fixer create

# Batch-create missing Desktop shortcuts for all installed games
steam-icon-fixer create --all

# Create shortcuts for specific AppIDs
steam-icon-fixer create --appids 730 1245620

# Manage backups & rollback
steam-icon-fixer backups list
steam-icon-fixer backups restore <snapshot_id>

# Manually refresh Windows icon cache (add --deep to rebuild iconcache_*.db)
steam-icon-fixer refresh
steam-icon-fixer refresh --deep
```

---

## Building Standalone `.exe` Locally

```powershell
pip install -r requirements-dev.txt
python scripts/build_exe.py            # Builds dist/SteamIconFixer.exe (GUI)
python scripts/build_exe.py --console  # Builds dist/SteamIconFixer-CLI.exe (CLI)
```

If Windows restricts access to the temp or app data folders, append `--portable` to either build command. Launch the portable build from a trusted, writable folder. Temporary files are extracted in the working directory. Restore points default to `SteamIconFixer-data\backups` beside the EXE. Keep this folder when moving the app, or specify `--backup-dir` to override the location. Default and release builds retain the usual temp and backup locations.

Pushing a version tag (e.g., `git tag v1.0.0 && git push origin v1.0.0`) automatically triggers GitHub Actions to run tests, package both executables with SHA256 checksums, and publish a GitHub Release.

---

## Running Tests

```powershell
pip install -r requirements-dev.txt
pytest -v
```

---

## Architecture

```mermaid
flowchart LR
    A[Scan .url Shortcuts] --> B{Icon Valid?}
    B -- Yes --> C[Healthy]
    B -- No --> D[Backup Snapshot]
    D --> E[Tier 1: steam/games/*.ico]
    E -->|Miss| F[Tier 2: appcache/librarycache]
    F -->|Miss| G[Tier 3: Steam CDN / Hub]
    G -->|Miss| H[Tier 4: PE .exe Icon Extract]
    E & F & G & H --> I[Write Multi-Size .ico & Update .url]
    I --> J[Refresh Windows Icon Cache]
```

---

## License

MIT License — see [LICENSE](LICENSE) for details.
