# SteamIconFixer

修复 Windows 上 Steam 游戏桌面快捷方式图标丢失、显示为空白或默认图标的问题。

[English](README_EN.md)

## 功能

- 扫描桌面、开始菜单及自定义目录中的 Steam `.url` 快捷方式，检测图标异常。
- 使用 Steam 官方桌面图标修复快捷方式，支持本地缓存和联网下载。
- 为已安装的游戏批量补全桌面快捷方式，优先使用 Steam 客户端当前语言的游戏名称。
- 自动保存还原点，支持撤销修复和新建操作。
- 提供中文、英文图形界面及命令行工具。

## 下载与使用

适用于 Windows 10 / 11（x64），需要本机已安装 Steam。

从 [GitHub Releases](../../releases/latest) 下载对应的可执行文件。

| 文件 | 用途 |
|---|---|
| `SteamIconFixer.exe` | 图形界面版，双击运行 |
| `SteamIconFixer-CLI.exe` | 命令行版，适用于脚本和批量操作 |

两个版本均无需安装 Python。

启动图形界面后，程序会自动扫描快捷方式。点击「一键修复全部异常」即可修复检测到的问题，也可以单独修复指定游戏。

如果游戏的快捷方式已经丢失，前往「补全桌面图标」重新创建。

### 从源码运行

需要 Python 3.10 或更高版本。在项目根目录执行以下命令。

```powershell
python -m pip install -e .
python -m steam_icon_fixer
```

### 命令行示例

```powershell
# 扫描快捷方式
.\SteamIconFixer-CLI.exe scan

# 预览修复结果，不修改快捷方式
.\SteamIconFixer-CLI.exe fix --dry-run

# 修复所有异常图标
.\SteamIconFixer-CLI.exe fix

# 查看缺少桌面快捷方式的游戏
.\SteamIconFixer-CLI.exe create

# 为所有缺少快捷方式的游戏创建桌面图标
.\SteamIconFixer-CLI.exe create --all
```

使用 `--help` 查看完整参数。

## 工作原理

Steam 创建的桌面快捷方式是 `.url` 文件，其中的 `IconFile` 字段指向本地图标文件。当路径失效或图标文件损坏时，Windows 可能无法正确显示图标。

程序根据游戏 AppID 读取 Steam 本地 AppInfo 中的 `clienticon` 标识，优先查找 `steam\games` 目录下的官方 ICO 文件。若本地没有可用图标且允许联网，则尝试从 Steam 官方 CDN 下载。

修复前会备份原快捷方式，随后更新 `IconFile` 和 `IconIndex` 字段，保留原有的游戏启动地址。

## 注意事项

- **管理员权限**：通常无需以管理员身份运行。向受保护的目录创建快捷方式时，Windows 可能会请求授权。
- **联网访问**：可在「参数设置」中关闭图标下载。如果无法取得官方图标，对应游戏的修复或创建操作将失败。
- **图标缓存**：修复后仍显示空白图标时，可尝试「刷新桌面显示」。使用「强力刷新桌面」会清理图标及缩略图缓存，并重启 Windows 资源管理器。
- **注册表**：程序会读取注册表以定位 Steam 安装目录和客户端语言，不修改注册表。
- **还原操作**：可在「还原点」中恢复修改前的快捷方式，或撤销新建操作。

## License

[MIT](LICENSE)
