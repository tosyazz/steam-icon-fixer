## v2.0.2 性能优化、体积压缩与稳定性修复

优化了代码结构与运行性能，移除 `System.Core`（LINQ）和正则依赖及全部编译器闭包类，精简程序清单并改进 ZIP 压缩级别。

- **体积更小**：EXE 从 48 KiB 降至 **46 KiB**（47,104 字节），ZIP 从 25.9 KiB 降至 **24.6 KiB**。
- **探测与下载更快**：CDN 备用节点改为 DoH 与 TLS+SHA-256 并发竞速早停，改用受控后台线程避免阻塞线程池；批量下载优先复用最近可用节点与连接，缓存代理配置，按 AppID 缓存 `clienticon` 并避免解码整张 `appinfo` 字符串表。
- **稳定性修复**：`hosts` 映射改为线程安全按需检查，管理员模式下保留完整 `hosts` 诊断提示；修复复查 DNS 时的重试异常处理，以及窗口关闭时的字体资源释放顺序。
- 原有桌面拖放、原位更新、不生成额外文件及可还原 CDN 修复等安全机制保持不变。

### 下载与升级

[下载 EXE（46 KiB）](https://github.com/tosyazz/steam-icon-fixer/releases/download/v2.0.2/SteamIconFixer.exe)　·　[下载 ZIP（24.6 KiB）](https://github.com/tosyazz/steam-icon-fixer/releases/download/v2.0.2/SteamIconFixer.zip)　·　[校验文件](https://github.com/tosyazz/steam-icon-fixer/releases/download/v2.0.2/SHA256SUMS.txt)

两种下载方式任选其一，ZIP 中只有同一个 EXE。已使用 v2.0.x 的用户关闭旧程序后替换 EXE 即可。

适用于 Windows 10 / 11，使用 .NET Framework 4.8。程序未签名。[查看使用说明和校验方法](https://github.com/tosyazz/steam-icon-fixer/blob/v2.0.2/README.md)
