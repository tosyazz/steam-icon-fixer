# Steam 图标修复工具

修复 Windows 桌面上变成白纸或默认图标的 Steam 游戏快捷方式。把快捷方式拖进窗口就能修复。如果新安装的游戏也经常缺图标，可以再点「一键修复 CDN」。

**[下载 EXE](https://github.com/tosyazz/steam-icon-fixer/releases/latest/download/SteamIconFixer.exe)**　·　**[下载 ZIP](https://github.com/tosyazz/steam-icon-fixer/releases/latest/download/SteamIconFixer.zip)**　·　[校验文件](https://github.com/tosyazz/steam-icon-fixer/releases/latest/download/SHA256SUMS.txt)　·　[最新发布说明](https://github.com/tosyazz/steam-icon-fixer/releases/latest)

v2.0.2 的 EXE 为 **46 KiB**，ZIP 为 **24.6 KiB**。任选一种，压缩包中只有同一个 EXE。适用于 Windows 10 / 11，使用 .NET Framework 4.8，免安装。

![Steam 图标修复工具的拖放区和一键修复 CDN 按钮](docs/window.png)

## 拖入快捷方式，修复已有图标

1. `SteamIconFixer.exe` 可以直接放在桌面，双击运行即可。无需单独建文件夹，也无需用管理员权限启动。
2. 把一个或多个 Steam 游戏的 `.url` 或 `.lnk` 快捷方式拖进窗口，也可以直接拖到 EXE 上。同一目录和子文件夹里的快捷方式都能修复。
3. 程序原位更新图标，保留游戏启动地址和参数。无需确认，成功不弹窗，窗口保持打开，可继续拖入下一批。未完成的项目和原因会显示在窗口底部。

已有的有效图标会保留。程序会跳过只读、被占用、无法识别游戏或不适合安全写入的文件。请只拖入可信的本地快捷方式，使用 OneDrive 时先等文件同步完成。

程序只处理你拖入的快捷方式，不会在 EXE 旁生成日志、配置文件、备份或图标缓存。

程序优先使用本地图标。需要下载时，会校验 ICO 并优先保存到 Steam 安装目录下的 `steam\games`。该目录不可写时改用 `%LOCALAPPDATA%\SteamIconFixer\icons`。拖放不会修改系统 hosts。

## 一键修复 CDN，减少新游戏缺图标的情况

如果新建的快捷方式反复缺少图标，点击 **「一键修复 CDN」**。工具会用公开游戏样本（AppID 440）检查四个 Steam 图标下载域名。

- **下载正常**时，系统设置保持原样。检测通过后，工具会重试上一批中因下载失败而未修复的项目。
- **下载异常**时，只为失败的域名查找备用 IPv4 地址。必须通过原域名的 HTTPS 证书校验和样本图标的 SHA-256 校验。没有可用地址时不写入，已有的手动映射也不会覆盖。
- **需要写入**时，Windows 会请求管理员授权。工具在系统 hosts 中添加带 `SteamIconFixer` 标记的记录，随后复查解析和下载。复查失败时会尝试回滚。若文件被其他程序同时更改，工具会停止覆盖。
- **需要撤销**时，点击同一位置的 **「还原 CDN」**。重新打开工具也可以还原。它只移除本版本管理的记录，保留其他映射。修复或还原后建议重启 Steam。

映射关闭工具后仍然有效，会影响 Steam 和其他通过系统解析访问相同域名的应用。换网或节点失效后若出现异常，请先还原，再检测。网络中断、代理远端解析、Steam 服务故障、游戏未提供图标或 Windows 图标缓存异常等情况，可能无法通过修改 hosts 解决。

## 从 1.x 升级

v2.0.0 改用 C# 和 Windows 窗体，主窗口只保留拖放修复和 CDN 修复。需要中英文切换、命令行、桌面扫描或批量补建快捷方式时，可继续使用 [Python 版 v1.2.2](https://github.com/tosyazz/steam-icon-fixer/releases/tag/v1.2.2)。如需撤销 1.x 对 hosts 的修改，请使用旧版「参数设置」中的还原功能。

## 网络与隐私

- 工具优先读取本地 Steam 的 appinfo 数据。缺少图标标识或标识过期时，会将对应的 AppID 发往第三方服务 `api.steamcmd.net` 查询。下载图标时会向 Steam 发送 AppID 和图标标识。工具不上传快捷方式或本地路径。
- 图标下载及 CDN 修复涉及 `cdn.cloudflare.steamstatic.com`、`cdn.fastly.steamstatic.com`、`cdn.akamai.steamstatic.com` 和 `cdn.steamstatic.com`。hosts 映射会作用于整个域名。
- 手动点击 CDN 修复时，工具会直接连接上述服务，必要时通过阿里公共 DNS 和 Google Public DNS 的 HTTPS 接口查询失败域名。工具不会替换网卡 DNS、安装证书或添加开机任务。

## 校验下载

程序未进行数字签名。将同一版本的 `SHA256SUMS.txt` 与下载文件放在同一目录，在该目录用 PowerShell 运行以下命令。核对相同文件名对应的 SHA-256 值，大小写可以忽略。

```powershell
Get-FileHash -Path .\SteamIconFixer.exe, .\SteamIconFixer.zip -Algorithm SHA256 -ErrorAction SilentlyContinue
Get-Content -LiteralPath .\SHA256SUMS.txt
```

## 从源码构建

在 Windows 上运行 `.\build.ps1` 生成 `dist\SteamIconFixer.exe`。测试、打包和发布步骤见[维护说明](docs/MAINTAINING.md)。

这是独立社区工具，与 Valve 或 Steam 官方无隶属关系。源码采用 [MIT 许可证](LICENSE)。
