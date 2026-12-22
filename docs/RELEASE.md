## v2.0.1 可以直接放在桌面使用

修复了 EXE 与快捷方式位于同一目录时无法更新图标的问题。现在把 `SteamIconFixer.exe` 放在桌面，直接将一个或多个 Steam 游戏快捷方式拖到 EXE 或窗口上即可。桌面子文件夹里的快捷方式也能修复。

- 只处理拖入的 `.url` 和 `.lnk`，无需确认，成功不弹窗，窗口保持打开。
- EXE 旁不会生成日志、配置、备份或图标缓存。下载的图标优先存入 Steam 的 `steam\games`，不可写时改用 `%LOCALAPPDATA%\SteamIconFixer\icons`。
- 继续保护只读文件、硬链接、重定向路径和处理期间被其他程序修改的文件。原有的 CDN 修复和还原功能保持不变。

### 下载与升级

[下载 EXE（48 KiB）](https://github.com/tosyazz/steam-icon-fixer/releases/download/v2.0.1/SteamIconFixer.exe)　·　[下载 ZIP（25.9 KiB）](https://github.com/tosyazz/steam-icon-fixer/releases/download/v2.0.1/SteamIconFixer.zip)　·　[校验文件](https://github.com/tosyazz/steam-icon-fixer/releases/download/v2.0.1/SHA256SUMS.txt)

两种下载方式任选其一，ZIP 中只有同一个 EXE。已使用 v2.0.0 的用户关闭旧程序后替换 EXE 即可。

适用于 Windows 10 / 11，使用 .NET Framework 4.8。程序未签名。[查看使用说明和校验方法](https://github.com/tosyazz/steam-icon-fixer/blob/v2.0.1/README.md)
