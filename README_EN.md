<p align="center">
  <img src="docs/assets/app-icon.png" alt="SteamIconFixer icon" width="132" height="132">
</p>

<h1 align="center">SteamIconFixer</h1>

<p align="center">
  <b>One-click repair for blank/missing Steam desktop shortcut icons on Windows</b><br>
  <a href="README.md">简体中文</a> | English
</p>

<p align="center">
  <img alt="Platform" src="https://img.shields.io/badge/platform-Windows%2010%2F11-0078D6?logo=windows">
  <img alt="Python" src="https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python">
  <img alt="License" src="https://img.shields.io/badge/license-MIT-2ea44f">
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/screenshot-en-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/screenshot-en-light.png">
    <img src="docs/assets/screenshot-en-light.png" alt="SteamIconFixer interface in English: scanning shortcuts, highlighting issues and repairing them in one click" width="900">
  </picture>
</p>

<p align="center">
  <sub>Interface preview (demo data) · switches between light and dark with the GitHub theme</sub>
</p>

---

## Why Steam Shortcut Icons Disappear

Steam creates Windows Internet Shortcut (`.url`) files pointing to local `.ico` files inside `<Steam>\steam\games\<sha1>.ico`. They frequently turn into blank white page / globe icons after:

- Reinstalling Windows or moving Steam to another drive
- Cleaning caches or Steam failing to finish downloading icon files (leaving 0-byte or missing `.ico` files)
- OneDrive Desktop redirection or stale Windows Explorer icon cache (`iconcache_*.db`)

**SteamIconFixer** automatically diagnoses broken Steam `.url` shortcuts, repairs and creates them with the same official Steam desktop icon that Steam's own **Manage → Add desktop shortcut** uses (the original `clienticon` ICO), refreshes Windows' icon cache without rebooting, and lets you batch-generate missing desktop shortcuts for installed Steam games — with automatic backup snapshots and one-click rollback for every change.

---

## Key Features

- **One Official Icon for Every Shortcut**
  1. **Same icon as Steam's own button**: every repaired and newly created shortcut points at the original Steam `.ico` named by `clienticon` in AppInfo. There is no other icon style: library thumbnails, store/community artwork and `.exe` icons are never substituted.
  2. **Local original first**: finds `<Steam>\steam\games\<sha1>.ico` and accepts it only after ICO format and SHA-1 verification.
  3. **Official download only** *(optional)*: when the local copy is missing, the same original ICO is fetched from Steam's official CDN by its `clienticon` hash and verified before it is saved.
  4. **Fails honestly otherwise**: if the official ICO is unavailable (offline with no local copy), the operation reports a failure and leaves shortcuts unchanged rather than writing a different icon. Start Steam once or allow the official download and retry.
- **Batch Generate Missing Shortcuts**: Lists all installed Steam games across every drive that don't have a Desktop shortcut yet and creates them with verified icons in one click.
- **No-Reboot Windows Icon Cache Refresh**: Triggers `SHChangeNotify` + `ie4uinit.exe -show` automatically, plus an opt-in **Deep Cache Rebuild** (`iconcache_*.db` reset + Explorer restart) for stubborn caches.
- **OneDrive-Aware & Custom Folders**: Uses Windows Known Folder API (`SHGetKnownFolderPath`) so OneDrive-redirected Desktops work out of the box, plus Public Desktop, Start Menu, and custom folders.
- **Automatic Backups & One-Click Rollback**: Every modified or created `.url` file is recorded in a snapshot under `%LOCALAPPDATA%\SteamIconFixer\backups` (or a portable `SteamIconFixer\backups` folder next to the program / in the current directory when that location is not writable; the manifest is written once the batch finishes).
- **Bilingual GUI + Full CLI**: Clean CustomTkinter desktop app with real icon previews, responsive regular/compact layouts, and instant Chinese/English switching. The theme follows the system by default, with manual Light and Dark options. The CLI supports `--dry-run` and `--json`.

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

New shortcuts use the Steam library title in the client language, read offline from the local cache. If the cache is unavailable, the install manifest supplies the title. Existing shortcuts keep their names.

The default scan scope is standard Windows locations only: the current user's Desktop, the Public Desktop, and the `Programs\Steam` folders in the user and all-users Start Menu. Other folders, including those managed by desktop organizers, can be added manually under **Settings → Scan folders**. Windows may ask for permission if shortcut creation in the GUI is denied.

### Icon source (unified)

Repairs and added shortcuts all use Steam's official desktop icon — exactly the one produced by Steam's **Manage → Add desktop shortcut** button. There is no alternative icon style to choose.

- Uses the existing `<Steam>\steam\games\<sha1>.ico` when it passes ICO structure and SHA-1 validation.
- When that file is missing and online downloads are enabled, the `.ico` named by the AppInfo `clienticon` hash is downloaded from Steam's official CDN, verified by SHA-1, and saved into `<Steam>\steam\games\`. If that folder is not writable it falls back in order to `%LOCALAPPDATA%\SteamIconFixer\icons`, then a portable `SteamIconFixer\icons` folder next to the program or in the current directory; only when none of them is writable does it report a failure and explain why.
- Library-cache thumbnails (`appcache\librarycache`), store headers, community images and icons embedded in game `.exe` files are never used. If the official icon cannot be obtained (for example offline with no local copy), the repair or creation reports a failure and leaves the original shortcut untouched.

To change a healthy shortcut, enable replacement of healthy icons in Settings and click Replace for that game.

## CLI Usage

```powershell
# Scan Desktop & Start Menu shortcuts (read-only)
steam-icon-fixer scan
steam-icon-fixer scan --json

# Preview repairs without writing any files
steam-icon-fixer fix --dry-run

# Create a shortcut for a specific game (also uses the official desktop ICO)
steam-icon-fixer create --appids 730

# Repair all broken Steam shortcuts (automatically creates backup + refreshes icon cache)
steam-icon-fixer fix

# Repair offline using only an existing local official ICO
steam-icon-fixer fix --no-online

# Scan custom folders recursively
steam-icon-fixer fix --dirs "D:\GameShortcuts" --recursive

# List installed games missing from Desktop
steam-icon-fixer create

# Batch-create missing Desktop shortcuts for all installed games
steam-icon-fixer create --all

# Allow a Windows permission prompt only if shortcut creation is denied
steam-icon-fixer create --all --request-access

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

The build bundles only components the app actually uses: the BMP/ICO/PNG decoders needed for icon validation, native WinHTTP for official icon downloads (no urllib/OpenSSL), and the Tcl/Tk scripts plus Windows code pages and English/Chinese message catalogs required by the Tkinter UI. Unused image formats, the legacy download stack, Tcl timezone data and other languages are left out; local portable builds shrank from about 13.2 MB to about 8.6 MB.

Pushing a version tag (e.g., `git tag v1.2.1 && git push origin v1.2.1`) automatically triggers GitHub Actions to run tests, package both executables with SHA256 checksums, and publish a GitHub Release.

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
    D --> E[Read clienticon from AppInfo]
    E --> F{Local official ICO exists and verifies?}
    F -- Yes --> H[Update .url with the original ICO]
    F -- No --> G[Download the clienticon ICO from Steam CDN and verify SHA-1]
    G -- Success --> H
    G -- Failure --> I[Report failure and leave the shortcut unchanged]
    H --> J[Refresh Windows Icon Cache]
```

---

## License

MIT License — see [LICENSE](LICENSE) for details.
