<div align="center">

# Steam 图标修复工具

修复 Windows 桌面上变成白纸或默认图标的 Steam 游戏快捷方式。<br>
拖入即修，原位更新，单文件免安装。

[![最新版本](https://img.shields.io/github/v/release/tosyazz/steam-icon-fixer?label=Release&color=2ea44f)](https://github.com/tosyazz/steam-icon-fixer/releases/latest)
[![Windows 构建与测试](https://github.com/tosyazz/steam-icon-fixer/actions/workflows/windows.yml/badge.svg)](https://github.com/tosyazz/steam-icon-fixer/actions/workflows/windows.yml)
[![下载量](https://img.shields.io/github/downloads/tosyazz/steam-icon-fixer/total?label=Downloads&color=0969da)](https://github.com/tosyazz/steam-icon-fixer/releases)
[![平台](https://img.shields.io/badge/Windows-10%20%2F%2011-0078D6?logo=windows&logoColor=white)](https://github.com/tosyazz/steam-icon-fixer/releases/latest)
[![EXE 体积](https://img.shields.io/badge/EXE-46%20KiB-555555)](https://github.com/tosyazz/steam-icon-fixer/releases/latest/download/SteamIconFixer.exe)
[![MIT 许可证](https://img.shields.io/badge/License-MIT-blue)](LICENSE)

**[下载 EXE（46 KiB）](https://github.com/tosyazz/steam-icon-fixer/releases/latest/download/SteamIconFixer.exe)** · **[下载 ZIP（24.6 KiB）](https://github.com/tosyazz/steam-icon-fixer/releases/latest/download/SteamIconFixer.zip)** · [校验文件](https://github.com/tosyazz/steam-icon-fixer/releases/latest/download/SHA256SUMS.txt) · [发布说明](https://github.com/tosyazz/steam-icon-fixer/releases/latest)

<sub>两种下载方式任选其一，ZIP 中只有同一个 EXE。适用于 Windows 10 / 11（自带 .NET Framework 4.8）。</sub>

<br>

<img src="docs/window.png" width="392" alt="Steam 图标修复工具的拖放区和一键修复 CDN 按钮">

<sub>主窗口仅保留拖放区、CDN 按钮和状态提示。</sub>

</div>

## 快速开始

1. 将 `SteamIconFixer.exe` 放在桌面或任意文件夹，双击运行（无需管理员权限，也无需新建目录）。
2. 把一个或多个 Steam 游戏的 `.url` / `.lnk` 快捷方式拖进窗口，或直接拖到 EXE 上；同目录及子文件夹均可处理。
3. 程序原位更新图标并保留游戏启动地址与参数。成功不弹窗，窗口保持打开，可继续拖入下一批；未完成的项目会在窗口底部说明原因。

- **安全与整洁**：仅处理明确拖入的文件，保留已有有效图标，跳过只读、硬链接、被占用、非游戏或处理中被其他程序修改的文件；EXE 旁不生成日志、配置、备份或缓存。
- **图标存放**：优先复用本地图标；需要下载时校验 ICO，优先保存到 Steam 安装目录下的 `steam\games`，不可写时改用 `%LOCALAPPDATA%\SteamIconFixer\icons`。普通拖放不修改系统 `hosts`。

## 一键修复 CDN

如果新安装的游戏快捷方式也经常缺少图标，点击主窗口的 **「一键修复 CDN」**。工具会使用公开游戏样本（AppID 440）检测四个 Steam 图标下载域名：

- **下载正常**：不修改系统设置，并自动重试上一批中因下载失败未修复的项目。
- **下载异常**：仅针对失败域名查找备用 IPv4，必须同时通过**原域名 HTTPS 证书校验**和**样本图标 SHA-256 校验**；找不到可用地址不写入，已有的手动映射不会覆盖。
- **需要写入**：此时才会请求 Windows 管理员授权，在系统 `hosts` 添加带 `SteamIconFixer` 标记的记录并复查解析与下载；复查失败会尝试回滚，文件被其他程序同时改动时停止覆盖。
- **随时还原**：点击同一位置的 **「还原 CDN」**（重开工具后也可还原），仅移除本版本管理的记录。修复或还原后建议重启 Steam。

> `hosts` 映射在关闭工具后仍生效，会影响 Steam 及其他通过系统解析访问相同域名的应用。换网或节点异常时，请先还原再重新检测。网络中断、代理远端解析、Steam 服务故障、游戏未提供图标或 Windows 图标缓存异常等情况，可能无法通过修改 `hosts` 解决。

## 版本选择

| 版本 | 形态 | 适用场景 |
| --- | --- | --- |
| **[v2.0.2（推荐）](https://github.com/tosyazz/steam-icon-fixer/releases/latest)** | C# WinForms，46 KiB 单文件 | 日常使用：拖放修复、一键修复/还原 CDN、极小体积 |
| [v1.2.2（归档）](https://github.com/tosyazz/steam-icon-fixer/releases/tag/v1.2.2) | Python 版 | 需要中英文切换、命令行、桌面扫描或批量补建快捷方式 |

## 常见问题

<details>
<summary><b>为什么 Windows SmartScreen 或杀软可能弹出提示？</b></summary>

本工具开源免费，未购买商业代码签名证书。建议从本仓库 Releases 下载，并使用下方 `SHA256SUMS.txt` 校验文件完整性；源码也可直接用系统自带的 `csc.exe` 自行编译。

</details>

<details>
<summary><b>把 EXE 直接放在桌面会在旁边生成一堆文件吗？</b></summary>

不会。工具不会在 EXE 旁写入日志、配置文件、备份或图标缓存。使用 OneDrive 同步桌面时，请等待文件同步完成后再拖入。

</details>

<details>
<summary><b>换网或使用代理后无法下载图标怎么办？</b></summary>

打开工具点击 **「还原 CDN」** 移除之前的映射，切换回正常网络后重启 Steam；如仍异常，再重新点击「一键修复 CDN」检测。

</details>

<details>
<summary><b>以前用 1.x 版本修改过 hosts，如何撤销？</b></summary>

v2.x 仅管理本版本写入的标记段。如需撤销 1.x 添加的记录，请使用 [Python 版 v1.2.2](https://github.com/tosyazz/steam-icon-fixer/releases/tag/v1.2.2) 的「参数设置」进行还原。

</details>

## 校验下载

将同一版本的 `SHA256SUMS.txt` 与下载文件放在同一目录，在 PowerShell 中执行以下命令并核对散列值（忽略大小写）：

```powershell
Get-FileHash -Path .\SteamIconFixer.exe, .\SteamIconFixer.zip -Algorithm SHA256 -ErrorAction SilentlyContinue
Get-Content -LiteralPath .\SHA256SUMS.txt
```

## 网络与隐私

- 工具优先读取本地 Steam 的 `appinfo` 数据；缺少图标标识或标识过期时，仅将对应的 AppID 发往第三方服务 `api.steamcmd.net` 查询。下载图标时仅向 Steam 发送 AppID 与图标标识，不上传快捷方式或本地路径。
- 图标下载及 CDN 修复涉及 `cdn.cloudflare.steamstatic.com`、`cdn.fastly.steamstatic.com`、`cdn.akamai.steamstatic.com` 与 `cdn.steamstatic.com`，`hosts` 映射会作用于整个域名。
- 手动点击 CDN 修复时，工具会直连上述服务，必要时通过阿里公共 DNS 与 Google Public DNS 的 HTTPS 接口查询失败域名；不会修改网卡 DNS、安装证书或添加开机任务。

## 从源码构建

在 Windows 上运行 `.\build.ps1` 即可生成 `dist\SteamIconFixer.exe`（使用系统 .NET Framework 4.x 自带 `csc.exe`，无需 NuGet）。离线/联网测试、打包与发布流程见[维护说明](docs/MAINTAINING.md)。

---

<sub>独立社区工具，与 Valve 或 Steam 官方无隶属关系。源码采用 [MIT 许可证](LICENSE)。</sub>
