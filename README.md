# SteamIconFixer

修复 Windows 上 Steam 游戏桌面快捷方式图标丢失、显示空白或变成默认图标的问题。

[English](README_EN.md) · [下载发布版](../../releases/latest)

## 使用方法

适用于已安装 Steam 的 Windows 10 / 11 x64。按需下载一个 EXE，无需安装 Python。

| 文件 | 用途 |
| --- | --- |
| `SteamIconFixer.exe` | 双击打开图形界面 |
| `SteamIconFixer-CLI.exe` | 在终端中扫描、预览或批量修复 |

1. **图标空白**。打开「快捷方式」，检查扫描结果，单独修复某个游戏或点击「一键修复全部异常」。
2. **快捷方式丢失**。在「补全桌面图标」勾选游戏。已有快捷方式的游戏会显示为已勾选，程序会跳过它们。
3. **新安装的游戏反复出现空白图标**。点击「诊断并修复」，检查 Steam 图标下载、缓存目录和快捷方式路径。修改 hosts 需要另行确认。
4. **修复后桌面没有更新**。先点击「刷新桌面显示」。「强力刷新桌面」会重启资源管理器并清理图标和缩略图缓存，请先完成文件传输。

<!-- 截图占位：使用模拟桌面展示「快捷方式」扫描结果和「补全桌面图标」列表。 -->

## 图标与文件存储

程序从 Steam 的 AppInfo 读取 `clienticon`，优先使用 `Steam\steam\games` 中的官方 ICO。缺少可用文件且允许联网时，尝试从 Steam 官方 CDN 下载并校验。修复只更新 `.url` 的 `IconFile` 和 `IconIndex`，保留游戏启动地址。

- 图标保存在已有的 Steam 图标目录。无法写入时会报告失败。用户确认补齐缓存时，程序会在替换损坏的 ICO 前保留原文件备份。
- 日志和设置仅在本次运行中保留。程序不创建专用数据目录或快捷方式还原点。单文件程序使用系统临时目录解包，正常退出后清理。跨盘替换时会在目标目录短暂写入中间文件。
- 退出后删除 EXE 即可。已修复的图标、快捷方式和确认过的 hosts 修改仍然有效。未来新游戏仍需 Steam 能正常下载图标。可选的自动修复仅在工具运行时生效。

## 命令行与源码

```powershell
.\SteamIconFixer-CLI.exe scan
.\SteamIconFixer-CLI.exe fix --dry-run
.\SteamIconFixer-CLI.exe fix
.\SteamIconFixer-CLI.exe create --all
```

使用 `--help` 查看参数。从源码运行需要 Python 3.10 或更高版本，在仓库根目录执行以下命令。

```powershell
python -m pip install -e .
python -m steam_icon_fixer
```

## 注意事项与免责声明

本项目是独立维护的第三方工具。普通扫描和修复通常无需管理员权限。更改 hosts 会影响其他应用，可能需要管理员权限。若相关映射由代理或网络管理员配置，请先确认用途。工具会在原目录备份 hosts，可从「参数设置」撤销与备份匹配的修改。

## License

[MIT](LICENSE)
