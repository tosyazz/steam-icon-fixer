"""Command-line interface for SteamIconFixer."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from . import __version__
from .i18n import Translator
from .models import CreateShortcutResult, IconSource, SteamGame


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="steam-icon-fixer",
        description="Repair missing Steam desktop shortcut icons and batch-generate missing shortcuts.",
    )
    parser.add_argument("--version", action="version", version=f"SteamIconFixer {__version__}")
    parser.add_argument("--lang", choices=("en", "zh"), default=None, help="Output language (en/zh)")
    parser.add_argument("--steam-path", type=Path, default=None, help="Override Steam installation path")
    parser.add_argument("--backup-dir", type=Path, default=None, help="Override backup storage folder")

    sub = parser.add_subparsers(dest="command")

    # gui
    sub.add_parser("gui", help="Launch the desktop GUI (default when no subcommand is given)")

    # scan
    p_scan = sub.add_parser("scan", help="Scan Steam .url shortcuts and report icon health")
    p_scan.add_argument("--dirs", nargs="+", type=Path, default=None, help="Directories to scan")
    p_scan.add_argument("--recursive", action="store_true", help="Scan subdirectories recursively")
    p_scan.add_argument("--json", action="store_true", help="Emit machine-readable JSON")

    # fix
    p_fix = sub.add_parser("fix", help="Repair broken Steam .url shortcut icons")
    p_fix.add_argument("--dirs", nargs="+", type=Path, default=None, help="Directories to scan")
    p_fix.add_argument("--recursive", action="store_true", help="Scan subdirectories recursively")
    p_fix.add_argument("--no-online", action="store_true", help="Disable Steam CDN online download")
    p_fix.add_argument("--force", action="store_true", help="Re-resolve healthy shortcuts too")
    p_fix.add_argument("--dry-run", action="store_true", help="Preview changes without modifying files")
    refresh_group = p_fix.add_mutually_exclusive_group()
    refresh_group.add_argument("--no-refresh", action="store_true", help="Skip Windows icon cache refresh")
    refresh_group.add_argument("--deep-refresh", action="store_true", help="Rebuild Explorer iconcache_*.db after repair")
    p_fix.add_argument("--json", action="store_true", help="Emit machine-readable JSON")

    # create
    p_create = sub.add_parser("create", help="Create missing shortcuts for installed Steam games")
    p_create.add_argument("--dest", type=Path, default=None, help="Destination directory (default: Desktop)")
    p_create.add_argument("--all", action="store_true", help="Create shortcuts for all missing games")
    p_create.add_argument("--appids", nargs="+", default=None, help="Specific Steam AppIDs to create")
    p_create.add_argument("--include-tools", action="store_true", help="Include tools / redistributables")
    p_create.add_argument("--no-online", action="store_true", help="Disable Steam CDN online download")
    p_create.add_argument("--dry-run", action="store_true", help="Preview creation without writing files")
    p_create.add_argument("--no-refresh", action="store_true", help="Skip Windows icon cache refresh")
    p_create.add_argument(
        "--request-access", action="store_true",
        help="Ask Windows for permission if creating a new shortcut is denied",
    )
    p_create.add_argument("--json", action="store_true", help="Emit machine-readable JSON")

    # backups
    p_backups = sub.add_parser("backups", help="List, restore, or delete backup snapshots")
    b_sub = p_backups.add_subparsers(dest="backup_cmd", required=True)

    p_b_list = b_sub.add_parser("list", help="List available backup snapshots")
    p_b_list.add_argument("--json", action="store_true", help="Emit machine-readable JSON")

    p_b_restore = b_sub.add_parser("restore", help="Restore a backup snapshot by ID")
    p_b_restore.add_argument("backup_id", help="Snapshot ID to restore")
    p_b_restore.add_argument("--no-refresh", action="store_true", help="Skip Windows icon cache refresh")

    p_b_delete = b_sub.add_parser("delete", help="Delete a backup snapshot by ID")
    p_b_delete.add_argument("backup_id", help="Snapshot ID to delete")

    # refresh
    p_refresh = sub.add_parser("refresh", help="Refresh Windows desktop icon cache")
    p_refresh.add_argument(
        "--deep",
        action="store_true",
        help="Restart explorer.exe and delete iconcache_*.db files",
    )

    return parser


def _print_json(obj: object) -> None:
    # Escapes preserve all names even when Windows pipes use a legacy code page.
    print(json.dumps(obj, ensure_ascii=True, indent=2))


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    # Double-clicking the exe / running with no arguments launches the GUI
    if args.command is None or args.command == "gui":
        from .gui import launch_gui

        return launch_gui(
            lang=args.lang,
            steam_path=args.steam_path,
            backup_root=args.backup_dir,
        )

    from .service import SteamIconFixerService

    # Localized titles can contain characters outside the console's legacy code page.
    if sys.stdout is sys.__stdout__ and getattr(sys.stdout, "errors", None) == "strict":
        sys.stdout.reconfigure(errors="backslashreplace")

    tr = Translator(args.lang)
    service = SteamIconFixerService(
        steam_path=args.steam_path,
        backup_root=args.backup_dir,
    )

    if args.command == "scan":
        entries = service.scan_shortcuts(args.dirs, recursive=args.recursive)
        broken = sum(1 for e in entries if e.needs_fix)
        if args.json:
            _print_json(
                {
                    "steam_path": str(service.steam_path) if service.steam_path else None,
                    "scan_dirs": [str(p) for p in (args.dirs or service.default_scan_dirs())],
                    "total": len(entries),
                    "broken": broken,
                    "healthy": len(entries) - broken,
                    "shortcuts": [e.to_dict() for e in entries],
                }
            )
            return 0

        print(tr.t("scan_summary", total=len(entries), broken=broken, ok=len(entries) - broken))
        for e in entries:
            mark = "OK" if not e.needs_fix else "BROKEN"
            status_text = tr.t(f"status_{e.status.value}")
            print(f"  [{mark}] {e.name} (AppID {e.appid}) - {status_text} | {e.path}")
        return 0

    if args.command == "fix":
        entries = service.scan_shortcuts(args.dirs, recursive=args.recursive)
        results, snapshot = service.repair_shortcuts(
            entries,
            allow_online=not args.no_online,
            force=args.force,
            dry_run=args.dry_run,
            auto_refresh=(not args.no_refresh) and (not args.deep_refresh),
        )
        refresh_ok = True
        if args.deep_refresh and any(r.action == "repaired" for r in results):
            refresh_ok, reason = service.refresh_cache(deep=True)
            if not refresh_ok:
                print(tr.t(reason), file=sys.stderr)

        repaired = sum(1 for r in results if r.action in ("repaired", "dry_run"))
        skipped = sum(1 for r in results if r.action == "skipped")
        failed = sum(1 for r in results if r.action == "failed")

        if args.json:
            _print_json(
                {
                    "dry_run": args.dry_run,
                    "backup_id": snapshot.backup_id if snapshot else None,
                    "repaired": repaired,
                    "skipped": skipped,
                    "failed": failed,
                    "results": [r.to_dict() for r in results],
                }
            )
            return 0 if failed == 0 and refresh_ok else 1

        for r in results:
            if r.action in ("repaired", "dry_run"):
                src = tr.t(f"source_{r.source.value}")
                prefix = "[DRY-RUN]" if r.action == "dry_run" else "[FIXED]"
                print(f"  {prefix} {r.shortcut.name} ({r.shortcut.appid}) <- {src}: {r.new_icon_file}")
            elif r.action == "failed":
                print(f"  [FAILED] {r.shortcut.name} ({r.shortcut.appid}): {r.message}")

        if snapshot:
            print(tr.t("backup_created", backup_id=snapshot.backup_id, count=len(snapshot.items)))
        print(tr.t("fix_summary", repaired=repaired, skipped=skipped, failed=failed))
        return 0 if failed == 0 and refresh_ok else 1

    if args.command == "create":
        dest = args.dest or service.default_desktop_dir()
        unknown: list[str] = []
        if not args.appids:
            missing, total = service.find_missing_shortcuts(dest, include_tools=args.include_tools)

        if args.appids:
            wanted = dict.fromkeys(
                str(int(appid)) if appid.isascii() and appid.isdigit() else appid
                for appid in args.appids
            )
            all_games = service.list_installed_games(include_tools=True)
            targets = [all_games[a] for a in wanted if a in all_games]
            unknown = [a for a in wanted if a not in all_games]
        elif args.all:
            targets = missing
        else:
            if args.json:
                _print_json(
                    {
                        "dest": str(dest),
                        "total_installed": total,
                        "missing_count": len(missing),
                        "missing_games": [g.to_dict() for g in missing],
                    }
                )
            else:
                print(tr.t("missing_games_summary", missing=len(missing), total=total))
                for g in missing:
                    print(f"  {g.appid:>8}  {g.name}")
                print("Use --all or --appids <id ...> to create shortcuts.")
            return 0

        results, snapshot = service.create_missing_shortcuts(
            targets,
            dest,
            allow_online=not args.no_online,
            dry_run=args.dry_run,
            auto_refresh=not args.no_refresh,
            request_access=args.request_access,
        )
        for appid in sorted(unknown):
            # Unknown AppIDs must fail the command (including in --json mode)
            # instead of turning it into a silent, successful no-op.
            results.append(
                CreateShortcutResult(
                    game=SteamGame(
                        appid=appid,
                        name=f"AppID {appid}",
                        install_dir="",
                        library_path=service.steam_path or Path(),
                    ),
                    target_path=dest / f"AppID {appid}.url",
                    success=False,
                    source=IconSource.NONE,
                    message="Not installed in any local Steam library.",
                )
            )
        created = sum(1 for r in results if r.success)
        failed = len(results) - created
        if args.json:
            _print_json(
                {
                    "dest": str(dest),
                    "dry_run": args.dry_run,
                    "backup_id": snapshot.backup_id if snapshot else None,
                    "created": created,
                    "failed": failed,
                    "results": [r.to_dict() for r in results],
                }
            )
            return 0 if failed == 0 else 1

        for r in results:
            if r.success:
                src = tr.t(f"source_{r.source.value}")
                prefix = "[DRY-RUN]" if args.dry_run else "[CREATED]"
                print(f"  {prefix} {r.game.name} ({r.game.appid}) <- {src} -> {r.target_path}")
            else:
                print(f"  [FAILED] {r.game.name}: {r.message}")
        if snapshot:
            print(tr.t("backup_created", backup_id=snapshot.backup_id, count=len(snapshot.items)))
        print(tr.t("create_summary", created=created, failed=failed))
        return 0 if failed == 0 else 1

    if args.command == "backups":
        if args.backup_cmd == "list":
            snaps = service.list_backups()
            if args.json:
                _print_json([s.to_dict() for s in snaps])
                return 0
            if not snaps:
                print("No backup snapshots found.")
                return 0
            for s in snaps:
                print(f"  {s.backup_id}  {s.created_at}  [{s.action}]  {len(s.items)} file(s)")
            return 0

        if args.backup_cmd == "restore":
            try:
                restored, removed = service.restore_backup(
                    args.backup_id,
                    auto_refresh=not args.no_refresh,
                )
            except FileNotFoundError as exc:
                print(str(exc), file=sys.stderr)
                return 1
            print(
                tr.t(
                    "backup_restored",
                    backup_id=args.backup_id,
                    restored=restored,
                    removed=removed,
                )
            )
            return 0

        if args.backup_cmd == "delete":
            if service.delete_backup(args.backup_id):
                print(tr.t("backup_deleted", backup_id=args.backup_id))
                return 0
            print(f"Backup snapshot not found: {args.backup_id}", file=sys.stderr)
            return 1

    if args.command == "refresh":
        ok, msg = service.refresh_cache(deep=args.deep)
        success = "deep_refresh_done" if args.deep else "cache_refreshed"
        print(tr.t(success if ok else msg))
        return 0 if ok else 1

    return 0
