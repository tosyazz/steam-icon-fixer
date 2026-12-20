<p align="center">
  <img src="docs/assets/app-icon.png" alt="SteamIconFixer 图标" width="132" height="132">
</p>

<h1 align="center">SteamIconFixer</h1>

<p align="center">
  <b>一键修复 Windows 上 Steam 游戏桌面快捷方式图标丢失 / 变白板问题</b><br>
  简体中文 | <a href="README_EN.md">English</a>
</p>

<p align="center">
  <img alt="Platform" src="https://img.shields.io/badge/platform-Windows%2010%2F11-0078D6?logo=windows">
  <img alt="Python" src="https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python">
  <img alt="License" src="https://img.shields.io/badge/license-MIT-2ea44f">
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/screenshot-zh-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/screenshot-zh-light.png">
    <img src="docs/assets/screenshot-zh-light.png" alt="SteamIconFixer 中文界面：扫描快捷方式、标记异常并一键修复" width="900">
  </picture>
</p>

<p align="center">
  <sub>界面预览（演示数据） · 随 GitHub 主题切换浅色 / 深色</sub>
</p>

---

## 为什么 Steam 桌面快捷方式会变“白板”？

Steam 创建的桌面快捷方式本质上是 Windows `.url` 互联网快捷方式，其 `IconFile` 指向本地 `<Steam>\steam\games\<sha1>.ico`。以下情况极易导致图标丢失、变白板或变成地球图标：

- 重装系统、迁移 Steam 安装目录或更改游戏盘符导致旧路径失效
- 清理缓存或网络波动导致 `.ico` 文件缺失、大小为 0 字节或损坏
- 开启了 OneDrive 桌面同步，或 Windows 资源管理器图标缓存（`iconcache_*.db`）未及时刷新

**SteamIconFixer** 可以自动诊断异常的 Steam `.url` 快捷方式，统一使用 Steam 官方桌面图标（与 Steam「管理 → 添加桌面快捷方式」同款的原版 `clienticon` ICO）修复或补全图标，免重启刷新 Windows 图标缓存，并支持为已安装但缺失快捷方式的 Steam 游戏批量重新生成桌面图标——每次修改都会自动记录到备份快照，支持一键回滚。

---

## 核心特性

- **统一使用 Steam 官方桌面图标**
  1. **与 Steam 自带的「添加桌面快捷方式」同款**：修复与新建的快捷方式都指向 AppInfo 中 `clienticon` 对应的 Steam 原版 `.ico`，不再提供其他图标来源，也不会用游戏库小图、社区图片或游戏程序图标替代。
  2. **本地原版缓存优先**：查找 `<Steam>\steam\games\<sha1>.ico`，校验 ICO 格式与 SHA-1 后直接使用。
  3. **仅下载同一个原版 ICO**（可开关）：本地缺失时按 `clienticon` 哈希从 Steam 官方 CDN 下载并校验，保存为同一份 `.ico`。
  4. **获取不到就如实失败**：离线且本地没有官方原版 ICO 时报告失败，不写入图标不符的快捷方式；启动一次 Steam 或允许联网下载后再试即可。
- **批量生成缺失快捷方式**：扫描所有 Steam 库中已安装但桌面缺失快捷方式的游戏，支持关键词筛选、过滤运行库工具与一键批量生成。
- **免重启刷新 Windows 图标缓存**：修复后自动调用 `SHChangeNotify` + `ie4uinit.exe -show` 立即生效；遇到顽固缓存时，还提供需二次确认的**深度重建缓存**功能（清理 `iconcache_*.db` 并重启资源管理器）。
- **兼容 OneDrive 桌面与自定义目录**：通过 Windows Known Folder API 精准定位真实桌面目录，并支持公共桌面、开始菜单及任意自定义文件夹扫描。
- **自动快照备份与一键回滚**：修改或新建的快捷方式都会记录到 `%LOCALAPPDATA%\SteamIconFixer\backups` 的快照中（该位置不可写时自动改用程序目录或当前目录下的 `SteamIconFixer\backups`；批量操作完成后写入清单），随时一键还原。
- **中英双语桌面 GUI 与命令行**：CustomTkinter 现代简洁桌面界面，支持游戏图标缩略图预览、常规/紧凑自适应布局、中英文即时切换。主题默认跟随系统，也可手动切换浅色或深色；命令行支持 `--dry-run` 演练与 `--json` 输出。

---

## 快速上手

### 方式一：下载免安装 Windows `.exe`（推荐普通玩家）

前往 [GitHub Releases](../../releases) 下载 `SteamIconFixer.exe`，双击直接打开图形界面使用。

启动后会自动检查桌面和开始菜单中的 Steam 快捷方式。点击**一键修复全部图标**即可处理异常，也可以单独修复某款游戏。如果检测正常但仍显示白板，点击**刷新桌面显示**。已安装的游戏缺少快捷方式时，前往**补全桌面图标**。需要撤销操作时，前往**还原点**。扫描目录、联网选项、语言、外观和运行日志都在**设置**里。

### 方式二：从源码运行

```powershell
git clone https://github.com/tosyazz/steam-icon-fixer.git
cd steam-icon-fixer
pip install -e .

# 启动图形界面
steam-icon-fixer
# 或
python -m steam_icon_fixer
```

---

新建快捷方式优先使用 Steam 客户端当前语言的游戏库名称，无需联网。本地缓存不可用时使用安装清单名称，已有快捷方式不会改名。

默认扫描范围是 Windows 标准位置：当前用户桌面、公共桌面，以及用户和所有用户的开始菜单 `Programs\Steam` 文件夹。由桌面整理软件管理的其他文件夹可在**参数设置 → 扫描目录**中手动添加。在界面中新建快捷方式遇到权限限制时，Windows 可能会请求授权。

### 图标来源（统一）

修复与补全桌面图标只使用 Steam 官方桌面图标，与 Steam 客户端「管理 → 添加桌面快捷方式」按钮生成的快捷方式图标完全相同，没有其他图标风格可选。

- 优先使用 `<Steam>\steam\games\<sha1>.ico` 中已存在且通过 ICO 结构 + SHA-1 校验的原版文件。
- 缺少该文件且开启联网时，按 AppInfo 的 `clienticon` 哈希从 Steam 官方 CDN 下载同一份 `.ico` 并校验 SHA-1，保存到 `<Steam>\steam\games\`（目录不可写时依次回退到 `%LOCALAPPDATA%\SteamIconFixer\icons`、程序所在目录或当前目录下的 `SteamIconFixer\icons`，全不可写才报告失败并说明原因）。
- 不会使用 `appcache\librarycache` 的游戏库小图、商店头图、社区图片或游戏 `.exe` 内嵌图标。如果官方图标无法获得（例如关闭联网且本地缺失），修复或新建会报告失败，原快捷方式保持不变。

若要替换状态正常的图标，在参数设置中启用**强制重新修复正常图标**，再点击对应游戏的替换按钮。

## 命令行（CLI）用法

```powershell
# 只读扫描桌面与开始菜单中的 Steam 快捷方式
steam-icon-fixer scan
steam-icon-fixer scan --json

# 演练模式（预览修复来源，不修改任何文件）
steam-icon-fixer fix --dry-run

# 为指定游戏补全快捷方式（同样使用官方桌面原版 ICO）
steam-icon-fixer create --appids 730

# 一键修复全部异常快捷方式（自动备份 + 自动刷新图标缓存）
steam-icon-fixer fix

# 离线修复（仅使用本地已存在的官方原版 ICO）
steam-icon-fixer fix --no-online

# 递归扫描自定义快捷方式文件夹
steam-icon-fixer fix --dirs "D:\我的游戏快捷方式" --recursive

# 查看已安装但桌面缺少快捷方式的游戏
steam-icon-fixer create

# 为所有缺失快捷方式的已安装游戏批量生成桌面图标
steam-icon-fixer create --all

# 仅当创建被拒绝时，允许 Windows 弹出授权提示
steam-icon-fixer create --all --request-access

# 为指定 AppID 的游戏生成快捷方式
steam-icon-fixer create --appids 730 1245620

# 查看与回滚备份快照
steam-icon-fixer backups list
steam-icon-fixer backups restore <快照编号>

# 手动刷新 Windows 图标缓存（加 --deep 执行深度重建）
steam-icon-fixer refresh
steam-icon-fixer refresh --deep
```

---

## 本地打包单文件 `.exe`

```powershell
pip install -r requirements-dev.txt
python scripts/build_exe.py            # 生成 dist/SteamIconFixer.exe（图形界面版）
python scripts/build_exe.py --console  # 生成 dist/SteamIconFixer-CLI.exe（命令行版）
```

若 Windows 限制临时目录或应用数据目录的写入权限，构建时可追加 `--portable`。请从自己信任且可写的文件夹启动便携版。程序会在当前工作目录临时解包，还原点默认保存在 EXE 旁的 `SteamIconFixer-data\backups`，移动程序时请一同保留。指定 `--backup-dir` 可覆盖备份位置。默认构建与 GitHub 发布流程仍使用系统临时目录和原备份位置。

打包脚本只收集实际会用到的组件：图标校验所需的 BMP/ICO/PNG 解码器、WinHTTP 官方图标下载（不再打包 urllib/OpenSSL），以及 Tkinter 界面所需的 Tcl/Tk 脚本与当前 Windows 代码页、中文/英文消息文件。未使用的其它图像格式、旧下载栈、Tcl 时区库和其余语言数据不会进入 EXE；本地便携版由此前的约 13.2 MB 降至约 8.6 MB。

推送版本标签（例如 `git tag v1.2.0 && git push origin v1.2.0`）时，GitHub Actions 会自动运行全部单元测试、打包两个 Windows `.exe` 与 SHA256 校验文件并发布到 GitHub Release。

---

## 运行单元测试

```powershell
pip install -r requirements-dev.txt
pytest -v
```

---

## 工作原理

```mermaid
flowchart LR
    A[扫描 .url 快捷方式] --> B{图标是否有效?}
    B -- 有效 --> C[状态正常]
    B -- 缺失/损坏 --> D[自动创建快照备份]
    D --> E[读取 AppInfo 的 clienticon]
    E --> F{本地官方 ICO 存在且校验通过?}
    F -- 是 --> H[用原版 ICO 安全更新 .url]
    F -- 否 --> G[从 Steam 官方 CDN 下载 clienticon ICO 并校验 SHA-1]
    G -- 成功 --> H
    G -- 失败 --> I[报告失败，原快捷方式保持不变]
    H --> J[刷新 Windows 图标缓存]
```

---

## 开源协议

本项目基于 [MIT License](LICENSE) 开源。
