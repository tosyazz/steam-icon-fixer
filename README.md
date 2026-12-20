# SteamIconFixer

<p align="center">
  <b>一键修复 Windows 上 Steam 游戏桌面快捷方式图标丢失 / 变白板问题</b><br>
  简体中文 | <a href="README_EN.md">English</a>
</p>

<p align="center">
  <img alt="Platform" src="https://img.shields.io/badge/platform-Windows%2010%2F11-0078D6?logo=windows">
  <img alt="Python" src="https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python">
  <img alt="License" src="https://img.shields.io/badge/license-MIT-2ea44f">
</p>

---

## 为什么 Steam 桌面快捷方式会变“白板”？

Steam 创建的桌面快捷方式本质上是 Windows `.url` 互联网快捷方式，其 `IconFile` 指向本地 `<Steam>\steam\games\<sha1>.ico`。以下情况极易导致图标丢失、变白板或变成地球图标：

- 重装系统、迁移 Steam 安装目录或更改游戏盘符导致旧路径失效
- 清理缓存或网络波动导致 `.ico` 文件缺失、大小为 0 字节或损坏
- 开启了 OneDrive 桌面同步，或 Windows 资源管理器图标缓存（`iconcache_*.db`）未及时刷新

**SteamIconFixer** 可以自动诊断异常的 Steam `.url` 快捷方式，通过四级回退策略自动找回或生成高清多分辨率 `.ico` 图标，免重启刷新 Windows 图标缓存，并支持为已安装但缺失快捷方式的 Steam 游戏批量重新生成桌面图标——所有修改前都会自动备份，支持一键回滚。

---

## 核心特性

- **四级图标解析与兜底引擎**
  1. **Steam 本地缓存**：优先查找 `<Steam>\steam\games\` 中有效且匹配的 `.ico` 文件。
  2. **本地 `appcache\librarycache` 缓存**：同时兼容旧版平铺结构（`<appid>_icon.jpg`）与新版嵌套目录（`librarycache\<appid>\*`），自动转换为多分辨率 `.ico`（16–256px）。
  3. **Steam 官方 CDN 在线下载**（可开关）：自动从 Steam 官方 CDN / 社区应用页获取官方方形图标并转换（无需任何 API Key）。
  4. **纯 Python 游戏 `.exe` 图标无损提取**（可开关）：解析 `libraryfolders.vdf` 遍历所有磁盘游戏库，智能定位游戏主程序并直接从 PE 资源段无损提取 `RT_GROUP_ICON` / `RT_ICON` 图标。
- **批量生成缺失快捷方式**：扫描所有 Steam 库中已安装但桌面缺失快捷方式的游戏，支持关键词筛选、过滤运行库工具与一键批量生成。
- **免重启刷新 Windows 图标缓存**：修复后自动调用 `SHChangeNotify` + `ie4uinit.exe -show` 立即生效；遇到顽固缓存时，还提供需二次确认的**深度重建缓存**功能（清理 `iconcache_*.db` 并重启资源管理器）。
- **兼容 OneDrive 桌面与自定义目录**：通过 Windows Known Folder API 精准定位真实桌面目录，并支持公共桌面、开始菜单及任意自定义文件夹扫描。
- **自动快照备份与一键回滚**：每次修改或新建快捷方式前自动在 `%LOCALAPPDATA%\SteamIconFixer\backups` 生成快照，随时一键还原。
- **中英双语桌面 GUI 与命令行**：CustomTkinter 现代简洁桌面界面，支持游戏图标缩略图预览、常规/紧凑自适应布局、中英文即时切换与跟随系统/深浅色主题；命令行支持 `--dry-run` 演练与 `--json` 输出。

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

## 命令行（CLI）用法

```powershell
# 只读扫描桌面与开始菜单中的 Steam 快捷方式
steam-icon-fixer scan
steam-icon-fixer scan --json

# 演练模式（预览修复来源，不修改任何文件）
steam-icon-fixer fix --dry-run

# 一键修复全部异常快捷方式（自动备份 + 自动刷新图标缓存）
steam-icon-fixer fix

# 离线修复（仅使用本地缓存 + 游戏 .exe 提取）
steam-icon-fixer fix --no-online

# 递归扫描自定义快捷方式文件夹
steam-icon-fixer fix --dirs "D:\我的游戏快捷方式" --recursive

# 查看已安装但桌面缺少快捷方式的游戏
steam-icon-fixer create

# 为所有缺失快捷方式的已安装游戏批量生成桌面图标
steam-icon-fixer create --all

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

推送版本标签（例如 `git tag v1.0.0 && git push origin v1.0.0`）时，GitHub Actions 会自动运行全部单元测试、打包两个 Windows `.exe` 与 SHA256 校验文件并发布到 GitHub Release。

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
    D --> E[一级: steam/games/*.ico]
    E -->|未命中| F[二级: appcache/librarycache]
    F -->|未命中| G[三级: Steam 官方 CDN]
    G -->|未命中| H[四级: PE .exe 图标提取]
    E & F & G & H --> I[生成多尺寸 .ico 并安全更新 .url]
    I --> J[刷新 Windows 图标缓存]
```

---

## 开源协议

本项目基于 [MIT License](LICENSE) 开源。
