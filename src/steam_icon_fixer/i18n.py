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
    "settings": ("Settings", "参数设置"),
    "menu": ("Menu", "导航"),
    "status_card": ("Status", "运行状态"),
    "actions_card": ("Quick actions", "快速操作"),
    "tip_diagnose": (
        "Check Steam downloads, icon storage and shortcut paths. Repairs use Steam’s own folder so you can remove this tool.",
        "检查 Steam 图标下载、存储和快捷方式路径。修复后图标保存在 Steam 目录，删除本工具也能使用。",
    ),
    "tip_detect": ("Find Steam and scan your shortcuts.", "重新查找 Steam 并检查快捷方式。"),
    "tip_repair": (
        "Repair broken shortcut icons. Healthy icons stay unchanged.",
        "修复异常图标。正常图标保持不变。",
    ),
    "tip_force": (
        "Replace all scanned icons, including healthy ones.",
        "替换全部已扫描的图标，包括正常图标。",
    ),
    "tip_create": (
        "Choose installed games to add missing desktop shortcuts.",
        "查看哪些已安装游戏缺少桌面快捷方式，选择要补全的游戏。",
    ),
    "tip_settings": ("Choose folders to scan in Settings.", "打开参数设置，添加要扫描的文件夹。"),
    "tip_scan": (
        "Check Steam shortcuts in the selected folders without modifying them.",
        "重新检查扫描目录中的 Steam 快捷方式，不修改文件。",
    ),
    "tip_games": (
        "Check which installed games still need a shortcut in the destination folder.",
        "重新查找在目标文件夹中缺少快捷方式的已安装游戏。",
    ),
    "tip_refresh": (
        "Ask Windows to refresh desktop icons without restarting Explorer.",
        "让 Windows 重新显示桌面图标，不重启资源管理器。",
    ),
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
    "one_time": ("One-time Steam repairs", "一次性修复"),
    "native_cache": ("Steam icon cache", "补齐 Steam 图标缓存"),
    "native_desc": (
        "Save official icons for installed games and locally known library entries. No background app needed.",
        "提前保存已安装游戏和本地库记录中的官方图标。退出工具后，Steam 仍可使用这些文件。",
    ),
    "inspect_cache": ("Check icons", "检查并补齐"),
    "native_count": (
        "Valid: {ok} · Missing or invalid: {need} · Unreadable: {errors}\nEntries without icon ID: {unknown}",
        "有效图标 {ok} 份，缺失或损坏 {need} 份，无法读取 {errors} 份。\n另有 {unknown} 条记录缺少图标标识。",
    ),
    "native_confirm": (
        "Write to {path}?\nValid icons are kept. Damaged files are backed up beside the originals. Games not in this cache still rely on Steam downloads.",
        "写入 {path}？\n保留有效图标，损坏文件会在原目录备份。未收录的游戏仍需 Steam 自行下载图标。",
    ),
    "native_online": ("Missing icons may be downloaded from Steam.", "允许从 Steam 下载本地缺少的图标，可能耗时数分钟。"),
    "native_offline": ("Offline. Only local copies will be used.", "当前离线，仅使用已有的本地图标。"),
    "native_progress": ("Caching icons · AppID {name}", "补齐图标 · AppID {name}"),
    "native_done": (
        "Saved {saved} icons · {failed} failed · {backups} backups. See log for details.",
        "已补齐 {saved} 份图标，{failed} 份失败，备份 {backups} 份。详情见日志。",
    ),
    "diag_title": ("Steam icon diagnostics", "Steam 图标诊断"),
    "diag_button": ("Diagnose & fix", "诊断并修复"),
    "diag_desc": (
        "Check download access, the Steam icon folder and shortcut paths. Preview changes before applying them.",
        "查找图标丢失的原因，修复 Steam 图标缓存和快捷方式引用。无需后台运行。",
    ),
    "diag_running": ("Checking Steam icons and downloads…", "正在检查图标文件、快捷方式和下载环境…"),
    "diag_writable": ("Steam icon folder is writable.", "Steam 图标目录可写。"),
    "diag_read_only": (
        "Steam icon folder missing or read-only. Check the Steam folder and permissions.",
        "Steam 图标目录不存在或不可写，请检查 Steam 安装位置和目录权限。",
    ),
    "diag_files": (
        "Installed games and scanned shortcuts: {missing} icons missing, {bad} damaged.",
        "已安装游戏及扫描到的快捷方式中，原版图标缺失 {missing} 份，损坏 {bad} 份。",
    ),
    "diag_links": (
        "{broken} broken shortcuts · {dependent} using tool-managed icons",
        "图标异常的快捷方式 {broken} 个，依赖工具缓存的快捷方式 {dependent} 个。",
    ),
    "diag_missing_ids": (
        "Some apps lack an icon ID. Open Steam to refresh its library data.",
        "部分应用缺少图标标识，请打开 Steam 更新游戏库数据。",
    ),
    "diag_unknown": (
        "{n} apps lack an icon ID. Open Steam to update its library data.",
        "{n} 款应用缺少图标标识，请打开 Steam 更新游戏库数据。",
    ),
    "diag_samples": (
        "Steam download test: {passed}/{total} servers returned a valid sample icon.",
        "Steam 下载测试：{total} 个服务器中有 {passed} 个返回有效的样本图标。",
    ),
    "diag_unverified": (
        "Could not verify all downloads. Check the network, proxy and availability of the game icon.",
        "部分下载未验证通过。请检查网络、代理或游戏图标资源是否可用。",
    ),
    "diag_offline": ("Downloads are disabled. Only local icons will be used.", "已关闭联网下载，仅使用本地图标。"),
    "diag_no_sample": ("No local icon ID available for a download test.", "缺少图标标识，无法测试下载。"),
    "diag_hosts": (
        "Possible hosts blocks (separate confirmation):\n{domains}",
        "可能阻止下载的 hosts 映射（修改前单独确认）：\n{domains}",
    ),
    "diag_hosts_skipped": ("Hosts changes skipped.", "已跳过 hosts 修改，下载问题可能仍然存在。"),
    "diag_confirm": (
        "Restore available ICOs in the Steam folder and update affected shortcut icon paths? Valid custom icons are preserved.",
        "是否将可用的原版图标补回 Steam 目录，并修复受影响的快捷方式？保留正常的自定义图标。",
    ),
    "diag_clean": (
        "No file or hosts changes are available. If an icon is still blank, try Refresh desktop.",
        "未发现可自动修复的文件或 hosts 映射。若仍显示白板，可尝试「刷新桌面显示」。",
    ),
    "diag_refresh": (
        "No automatic file or hosts fixes found. Refresh desktop icons now without restarting Explorer?",
        "未发现可自动修复的文件或 hosts 映射。是否让 Windows 刷新桌面图标？不会重启资源管理器。",
    ),
    "diag_result": (
        "Saved {saved} Steam icons · Repaired {repaired} of {total} affected shortcuts",
        "补齐 Steam 原版图标 {saved} 份，已修复受影响的快捷方式 {repaired}/{total} 个。",
    ),
    "diag_errors": ("{n} issues remain. See the settings log.", "还有 {n} 项问题，请查看参数设置中的日志。"),
    "diag_note": (
        "Repaired icons remain in Steam after this tool is removed. New games still need working Steam downloads.",
        "修复后的图标不依赖本工具。新游戏仍需 Steam 能正常下载对应的图标。",
    ),
    "hosts_restore": ("Restore hosts", "还原 hosts"),
    "hosts_undo": ("Undo hosts repair", "撤销 hosts 修复"),
    "hosts_undo_desc": (
        "Only re-enable mappings disabled by this tool if the backup still matches.",
        "仅在备份匹配时恢复本工具停用的映射。其他条目有变动时不会写入。",
    ),
    "hosts_no_backup": (
        "No matching hosts backup found. Nothing changed.",
        "没有找到与当前 hosts 匹配的修复前备份，未做更改。",
    ),
    "hosts_restore_confirm": (
        "Restore these hosts mappings?\n\n{domains}\n\nIf the proxy is stopped, icon downloads may fail again. The current hosts file will be backed up first.",
        "是否恢复以下 hosts 映射？\n\n{domains}\n\n如果代理未启动，图标下载可能再次失败。还原前会备份当前 hosts。",
    ),
    "hosts_restored": (
        "Restored mappings for {n} domains. Restart Steam.\nBackup: {path}",
        "已恢复 {n} 个域名的映射，请重启 Steam。\n备份文件：{path}",
    ),
    "hosts_confirm": (
        "These Steam icon hosts point to a blocking address or an unresponsive local proxy:\n\n{domains}\n\nBack up hosts and disable just those mappings for all applications? This may require administrator rights. Choose No to keep intentional blocks or a temporary proxy and continue with icon repairs only.",
        "以下 Steam 图标域名指向拦截地址，或本地代理明确拒绝连接：\n\n{domains}\n\n是否备份 hosts 并仅停用上述映射？这会影响所有应用，可能需要管理员权限。若为主动拦截或暂时关闭的代理，请选「否」，仅修复图标。",
    ),
    "hosts_admin": (
        "Windows denied access. Run the tool as administrator and confirm again.",
        "Windows 拒绝写入。请右键选择「以管理员身份运行」，重新检查并确认。",
    ),
    "hosts_changed": ("File or proxy changed. Check again.", "文件或代理状态已变化，请重新检查。"),
    "hosts_done": (
        "Disabled {n} mappings. Restart Steam and test a shortcut.\nBackup: {path}",
        "已停用 {n} 个域名的映射。请重启 Steam 后再创建快捷方式验证。\n备份文件：{path}",
    ),
    "section_repair": ("Repair and creation", "修复与新建"),
    "icon_source_help": (
        "Repairs and new shortcuts all use Steam's official desktop icon — the same ICO as Steam's Manage → Add desktop shortcut.",
        "修复与新建的快捷方式统一使用 Steam 官方桌面图标，与 Steam「管理 → 添加桌面快捷方式」使用的原版 ICO 相同。",
    ),
    "section_cache": ("Advanced & maintenance", "高级与维护选项"),
    "watch": ("Auto-repair new Steam desktop shortcuts", "自动修复新建的 Steam 桌面快捷方式"),
    "watch_desc": (
        "Current desktop only. Runs until you exit, even when minimized.",
        "仅检查当前用户桌面。本次运行有效，最小化后继续，退出即停止。",
    ),
    "watch_fixed": ("Auto-repaired: {name}", "已自动修复《{name}》"),
    "watch_retry": ("Will retry: {name}", "《{name}》暂时无法修复，稍后重试"),
    "watch_failed": ("Auto-repair failed: {name}", "《{name}》自动修复失败，请查看日志"),
    "watch_stopped": ("Cannot read desktop. Auto-repair stopped", "无法读取桌面，自动修复已停止"),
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
        "Checked {n} shortcuts. Only the icon settings will change.",
        "已检查 {n} 个快捷方式，修复时只修改图标设置。",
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
    "failed": ("{n} failed: {names}", "{n} 个失败：{names}"),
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
    "game_counts": (
        "{total} installed · {present} with shortcuts · {missing} missing",
        "已安装 {total} 款 · 已有快捷方式 {present} 款 · 待补全 {missing} 款",
    ),
    "shortcut_present": ("Shortcut exists", "已有快捷方式"),
    "no_match": ("No matches. Try another name.", "没有匹配的游戏，请换个关键词。"),
    "no_games": (
        "No installed games found. Check your Steam folder in Settings.",
        "没有找到已安装的游戏，请在设置中检查 Steam 目录。",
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
    "failed_games": ("Failed games: {names}", "失败的游戏：{names}"),
    "missing_games_summary": (
        "Found {missing} installed game(s) missing shortcuts out of {total} installed.",
        "共发现 {total} 款已安装游戏，其中 {missing} 款缺少快捷方式。",
    ),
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
