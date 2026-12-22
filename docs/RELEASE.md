## Steam 图标修复精简版

v2.0.0 改用 C# 和 Windows 窗体。单文件 EXE 从 [v1.2.2](https://github.com/tosyazz/steam-icon-fixer/releases/tag/v1.2.2) 图形版的 8.03 MiB 减至 **48.5 KiB**，体积缩小约 **99.4%**。

### 下载与运行

- **[下载 EXE（48.5 KiB）](https://github.com/tosyazz/steam-icon-fixer/releases/download/v2.0.0/SteamIconFixer.exe)**，放进独立文件夹后直接运行。要修复桌面图标，请把程序放在桌面以外。
- **[下载 ZIP（26.1 KiB）](https://github.com/tosyazz/steam-icon-fixer/releases/download/v2.0.0/SteamIconFixer.zip)**，解压即可得到同一个 EXE。两种下载方式任选其一。
- 适用于 Windows 10 / 11，使用 .NET Framework 4.8。程序未签名，可用 [SHA256SUMS.txt](https://github.com/tosyazz/steam-icon-fixer/releases/download/v2.0.0/SHA256SUMS.txt) 校验下载文件。

### 窗口只保留两项功能

1. **拖入修复**。把一个或多个 Steam 游戏的 `.url` 或 `.lnk` 快捷方式拖入窗口或拖到 EXE 上，立即原位修复。无需确认，成功不弹窗、不退出，可以连续处理多批文件。
2. **一键修复 CDN**。新游戏反复缺图标时，可检查四个 Steam 下载域名。仅在找到验证通过的备用地址时才请求管理员授权，写入系统 hosts 并复查。按钮会变成「还原 CDN」，随时可以撤销本版本添加的记录。

拖放修复无需管理员权限。CDN 映射在关闭工具后仍生效，也会影响使用系统解析访问相同域名的其他应用。换网后如遇异常，请先还原，再检测。修复或还原后建议重启 Steam。

### 旧版用户

需要中英文切换、命令行、扫描桌面或批量补建快捷方式时，可继续下载 [Python 版 v1.2.2](https://github.com/tosyazz/steam-icon-fixer/releases/tag/v1.2.2)。如需撤销旧版对 hosts 的修改，请在旧版「参数设置」中操作。

[查看用法、网络请求与校验步骤](https://github.com/tosyazz/steam-icon-fixer/blob/v2.0.0/README.md)
