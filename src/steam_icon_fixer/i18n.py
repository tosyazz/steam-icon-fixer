"""Internationalization (English / Simplified Chinese) support."""

from __future__ import annotations

import locale
import sys
from contextlib import suppress
from typing import Any

SUPPORTED_LANGUAGES = ("en", "zh")

# English and Simplified Chinese share one key and the same format fields.
_MESSAGES = {
    "app_title": ("SteamIconFixer", "SteamIconFixer"),
    "subtitle": ("Steam Shortcut Icon Repair Tool", "Steam 桌面图标修复工具"),
    "repair": ("Shortcuts", "快捷方式"),
    "create": ("Add shortcuts", "补全桌面图标"),
    "backups": ("Restore points", "还原点"),
    "settings": ("Settings", "参数设置"),
    "menu": ("Menu", "导航"),
    "status_card": ("Status", "运行状态"),
    "actions_card": ("Quick actions", "快速操作"),
    "recent_card": ("Recent status", "最近状态"),
    "stat_steam": ("Steam folder", "Steam 目录"),
    "stat_total": ("Shortcuts found", "快捷方式总数"),
    "stat_broken": ("Needs repair", "图标异常 / 白板"),
    "stat_scope": ("Scan scope", "当前扫描范围"),
    "badge_issues": ("{n} to fix", "{n} 项待修复"),
    "badge_ok": ("All healthy", "全部正常"),
    "badge_checking": ("Scanning…", "扫描中…"),
    "repair_all_n": ("Repair all issues ({n})", "一键修复全部异常 ({n})"),
    "filter_shortcuts": ("Filter by game name…", "筛选游戏名称…"),
    "col_game": ("Game shortcut", "游戏快捷方式"),
    "col_status": ("Status", "状态"),
    "col_action": ("Action", "操作"),
    "footer_tip": (
        "Tip: Open Settings to customize scan folders or offline mode.",
        "提示：可在「参数设置」中自定义扫描目录或切换离线模式。",
    ),
    "manage_folders": ("Manage", "管理目录"),
    "reset_settings": ("Reset defaults", "恢复默认设置"),
    "section_appearance": ("Appearance & language", "外观与语言"),
    "section_steam": ("Steam & scan folders (Stable)", "Steam 与扫描目录（稳定功能）"),
    "section_repair": ("Repair and creation", "修复与新建"),
    "icon_source_help": (
        "Repairs and new shortcuts all use Steam's official desktop icon — the same ICO as Steam's Manage → Add desktop shortcut.",
        "修复与新建的快捷方式统一使用 Steam 官方桌面图标，与 Steam「管理 → 添加桌面快捷方式」使用的原版 ICO 相同。",
    ),
    "section_cache": ("Advanced & maintenance", "高级与维护选项"),
    "online_desc": ("Download missing official ICOs from Steam", "缺少官方 ICO 时从 Steam 官方下载"),
    "recursive_desc": ("Also scan subfolders inside the listed folders", "同时递归扫描以上目录内的所有子文件夹"),
    "auto_refresh_desc": ("Refresh desktop icons immediately without reboot", "修复后立即生效，无需重启电脑"),
    "force_desc": ("Re-resolve even shortcuts that already look valid", "连同状态正常的图标一起重新替换"),
    "animations_desc": ("Disabled by default for crisp instant response", "默认关闭以保持即时响应，可按需开启"),
    "deep_desc": ("Restart Explorer and clear iconcache_*.db (confirms first)", "重启资源管理器并清理 iconcache_*.db（需确认）"),
    "connected": ("Ready", "已就绪"),
    "not_detected": ("Steam not found", "未找到 Steam"),
    "choose_steam": ("Choose Steam folder", "选择 Steam 文件夹"),
    "steam_help": ("Select the folder containing Steam.exe.", "请选择包含 Steam.exe 的安装文件夹。"),
    "scanning": ("Checking your shortcuts…", "正在检查游戏图标…"),
    "finding": ("Checking installed games…", "正在检查已安装的游戏…"),
    "working": ("Working…", "正在处理…"),
    "rescan": ("Scan again", "重新扫描"),
    "reload": ("Refresh", "刷新列表"),
    "retry": ("Try again", "重试"),
    "repair_all": ("Repair all icons", "一键修复全部图标"),
    "repair_force": ("Replace all {n} icons", "重新修复全部 {n} 个图标"),
    "fix_one": ("Repair", "修复"),
    "replace": ("Replace", "重修"),
    "fixing": ("Repairing {name}", "正在修复《{name}》"),
    "creating": ("Adding {name}", "正在为《{name}》创建快捷方式"),
    "refresh": ("Refresh desktop", "刷新桌面显示"),
    "refreshing": ("Refreshing desktop…", "正在刷新桌面显示…"),
    "rebuilding": ("Rebuilding icon cache…", "正在重新加载桌面图标…"),
    "broken": ("{n} icons need repair", "发现 {n} 个异常图标"),
    "one_broken": ("1 icon needs repair", "发现 1 个异常图标"),
    "safety": (
        "Checked {n} shortcuts. Changes are backed up automatically.",
        "已检查 {n} 个快捷方式，修复前会自动保存还原点。",
    ),
    "force_hint": (
        "Force repair is on. Healthy icons will also be replaced.",
        "已开启强制重修，正常图标也会被替换。",
    ),
    "healthy": ("All {n} icons look good", "{n} 个游戏图标全部正常"),
    "one_healthy": ("Your icon looks good", "1 个游戏图标正常"),
    "refresh_hint": (
        "Still seeing blank icons? Refresh the desktop.",
        "桌面上还有白板图标？试试刷新桌面显示。",
    ),
    "empty": ("No Steam shortcuts found", "没有找到 Steam 快捷方式"),
    "empty_help": (
        "Add shortcuts for your installed games or change scan folders.",
        "可以为已安装的游戏补全桌面图标，或前往设置更改扫描目录。",
    ),
    "no_dirs": ("Choose a folder to scan", "请选择要扫描的文件夹"),
    "no_dirs_help": (
        "Open Settings to add folders or restore the defaults.",
        "在设置中添加扫描目录，或恢复默认目录。",
    ),
    "shortcuts": ("Game shortcuts", "游戏快捷方式"),
    "all": ("All", "全部"),
    "only_broken": ("Needs repair", "只看异常"),
    "none_broken": ("No icons need repair.", "没有需要修复的图标。"),
    "status_ok": ("Healthy", "正常"),
    "status_fixed": ("Repaired", "已修复"),
    "status_missing_icon_field": ("Blank icon", "图标空白"),
    "status_missing_icon_file": ("Missing icon", "图标丢失"),
    "status_corrupt_icon_file": ("Damaged icon", "图标损坏"),
    "status_unsupported_icon_format": ("Unsupported format", "格式不支持"),
    "source_steam_games_cache": ("Found in Steam's local files", "已从 Steam 本地文件找回"),
    "source_steam_cdn": ("Downloaded from Steam", "已从 Steam 官方下载"),
    "source_none": ("No icon found", "未找到图标"),
    "fixed": ("Repaired {n}", "已修复 {n} 个图标"),
    "created": ("Added {n} shortcuts", "已创建 {n} 个快捷方式"),
    "failed": ("{n} failed · See Settings for details", "{n} 个失败，请查看设置中的日志"),
    "saved": ("Restore point saved", "已保存还原点"),
    "destination": ("Save to", "保存到"),
    "desktop": ("Desktop", "桌面"),
    "public_desktop": ("Public desktop", "公共桌面"),
    "start_menu": ("Steam · Start menu", "开始菜单 · Steam"),
    "public_menu": ("Steam · All users' Start menu", "公共开始菜单 · Steam"),
    "change": ("Change", "更改目录"),
    "add_selected": ("Add selected ({n})", "生成选中图标 ({n})"),
    "select_all": ("Select all", "全选"),
    "select_none": ("Clear selection", "取消全选"),
    "tools": ("Include tools", "包含工具"),
    "search": ("Search by game name", "搜索游戏名称"),
    "missing": (
        "{n} of {total} installed games have no shortcut in this folder",
        "已安装 {total} 款游戏，其中 {n} 款在该文件夹中没有快捷方式",
    ),
    "no_match": ("No matches. Try another name.", "没有匹配的游戏，请换个关键词。"),
    "no_games": (
        "No installed games found. Check your Steam folder in Settings.",
        "没有找到已安装的游戏，请在设置中检查 Steam 目录。",
    ),
    "all_added": (
        "Every installed game already has a shortcut here.",
        "这个文件夹中已有全部游戏的快捷方式。",
    ),
    "today": ("Today", "今天"),
    "backup_fix": ("Icon repair · {n} shortcuts", "修复图标 · {n} 个快捷方式"),
    "backup_create": ("New shortcuts · {n} files", "补全图标 · {n} 个快捷方式"),
    "restore": ("Restore", "一键还原"),
    "delete": ("Delete", "删除"),
    "open_folder": ("Open backup folder", "打开备份文件夹"),
    "open_failed": ("Could not open the backup folder.", "无法打开备份文件夹。"),
    "no_backups": (
        "Your restore points will appear here after you repair or add shortcuts.",
        "暂无还原点。修复或补全图标后，自动保存的还原点会显示在这里。",
    ),
    "restore_fix": (
        "Restore {n} shortcuts to their state before {time}? This overwrites subsequent changes.",
        "要将 {n} 个快捷方式还原到 {time} 操作前的状态吗？之后的修改将被覆盖。",
    ),
    "restore_create": (
        "Remove the {n} shortcuts created at {time}? Your games will stay installed.",
        "要移除 {time} 创建的 {n} 个快捷方式吗？游戏本身会保留。",
    ),
    "delete_confirm": (
        "Permanently delete the restore point from {time}? This cannot be undone.",
        "确定永久删除 {time} 的还原点吗？删除后无法撤销。",
    ),
    "deleted": ("Restore point deleted", "已删除还原点"),
    "restored": (
        "Restored {restored} shortcuts · Removed {removed}",
        "已还原 {restored} 个快捷方式，移除 {removed} 个新建快捷方式",
    ),
    "language": ("Language", "语言"),
    "appearance": ("Appearance", "外观"),
    "animations": ("Transitions and smooth scrolling", "切换动效与平滑滚动"),
    "dark": ("Dark", "深色"),
    "light": ("Light", "浅色"),
    "system": ("System", "跟随系统"),
    "steam": ("Steam folder", "Steam 安装目录"),
    "auto": ("Detect", "自动检测"),
    "folders": ("Scan folders", "扫描目录"),
    "add_folder": ("Add folder", "添加目录"),
    "reset": ("Reset", "恢复默认"),
    "remove": ("Remove", "移除"),
    "recursive": ("Include subfolders", "包含子文件夹"),
    "options": ("Repair options", "修复选项"),
    "online": ("Download missing official icons from Steam", "缺少官方图标时允许从 Steam 官方下载"),
    "auto_refresh": ("Refresh desktop after changes", "操作完成后自动刷新桌面显示"),
    "force": ("Also replace healthy icons when repairing", "强制重新修复正常图标"),
    "deep": ("Rebuild icon cache", "强力刷新桌面"),
    "deep_help": ("Still seeing blank icons after a refresh?", "刷新后图标还是白板？"),
    "deep_confirm": (
        "Windows Explorer will restart to clear the icon and thumbnail caches. Folder windows may close and the desktop will flicker briefly. Finish any file transfers first.\n\nContinue?",
        "将清理图标与缩略图缓存并重启资源管理器。文件夹窗口可能关闭，桌面和任务栏会短暂闪烁。请先完成正在进行的文件传输。\n\n确定继续吗？",
    ),
    "log": ("Activity log", "详细运行日志"),
    "close_wait": (
        "Please wait for this operation to finish before closing.",
        "请等本次操作完成后再关闭窗口。",
    ),
    "error": ("Operation failed", "操作未完成"),
    "scan_error": ("Scan incomplete", "扫描未完成"),
    "scan_help": ("Check your folders and try again.", "请检查目录设置后重新扫描。"),
    "shortcut_denied": (
        "Access denied or cancelled. Retry or choose another folder.",
        "写入被拒绝或已取消，请重试或更换目标文件夹。",
    ),
    "refresh_failed": ("Windows could not refresh desktop icons.", "无法刷新桌面图标。"),
    "explorer_stop_failed": (
        "Could not stop Explorer. The icon cache was left untouched.",
        "无法停止资源管理器，未清理图标缓存。",
    ),
    "cache_refreshed": ("Desktop refresh requested.", "已请求刷新桌面显示。"),
    "deep_refresh_done": ("Icon cache rebuilt and Explorer restarted.", "已重建图标缓存并重启资源管理器。"),
    # CLI summaries
    "scan_summary": (
        "Found {total} Steam shortcut(s): {broken} need repair, {ok} healthy.",
        "共扫描到 {total} 个 Steam 快捷方式：异常 {broken} 个，正常 {ok} 个。",
    ),
    "fix_summary": (
        "Repair complete: {repaired} fixed, {skipped} skipped, {failed} failed.",
        "修复完成：成功 {repaired} 个，跳过 {skipped} 个，失败 {failed} 个。",
    ),
    "create_summary": (
        "Shortcut generation complete: {created} created, {failed} failed.",
        "快捷方式生成完成：成功 {created} 个，失败 {failed} 个。",
    ),
    "missing_games_summary": (
        "Found {missing} installed game(s) missing shortcuts out of {total} installed.",
        "共发现 {total} 款已安装游戏，其中 {missing} 款缺少快捷方式。",
    ),
    "backup_created": (
        "Backup snapshot created: {backup_id} ({count} file(s)).",
        "已自动创建备份快照：{backup_id}（共 {count} 个文件）。",
    ),
    "backup_restored": (
        "Restored snapshot {backup_id}: {restored} file(s) restored, {removed} created file(s) removed.",
        "已回滚快照 {backup_id}：还原 {restored} 个文件，清理 {removed} 个新建文件。",
    ),
    "backup_deleted": ("Deleted backup snapshot: {backup_id}.", "已删除备份快照：{backup_id}。"),
}

TRANSLATIONS: dict[str, dict[str, str]] = {
    "en": {key: pair[0] for key, pair in _MESSAGES.items()},
    "zh": {key: pair[1] for key, pair in _MESSAGES.items()},
}


def detect_system_language() -> str:
    """Detect whether the current OS UI prefers Chinese ('zh') or English ('en')."""
    if sys.platform == "win32":
        with suppress(ImportError, AttributeError, OSError):
            import ctypes

            lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            # Primary language ID 0x04 is Chinese (Simplified/Traditional)
            if (lang_id & 0x3FF) == 0x04:
                return "zh"
    with suppress(locale.Error, ValueError):
        loc, _ = locale.getlocale()
        if loc and loc.lower().startswith(("zh", "chinese")):
            return "zh"
    return "en"


class Translator:
    """Simple runtime translator with instant language switching."""

    def __init__(self, lang: str | None = None) -> None:
        self._lang = self._normalize(lang)

    @staticmethod
    def _normalize(lang: str | None) -> str:
        if not lang:
            return detect_system_language()
        lower = lang.lower()
        if lower.startswith("zh"):
            return "zh"
        return "en"

    @property
    def lang(self) -> str:
        return self._lang

    def set_lang(self, lang: str) -> None:
        self._lang = self._normalize(lang)

    def t(self, key: str, **kwargs: Any) -> str:
        table = TRANSLATIONS.get(self._lang, TRANSLATIONS["en"])
        template = table.get(key, TRANSLATIONS["en"].get(key, key))
        if kwargs:
            try:
                return template.format(**kwargs)
            except (KeyError, IndexError, ValueError, TypeError):
                return template
        return template
