# 构建、测试与发布

## 构建

在 Windows 上使用系统 .NET Framework 4.x 的 C# 编译器。已验证的环境为 Windows 11、.NET Framework 4.8 和 PowerShell 7。脚本会优先寻找 Framework64 下的 csc.exe，也支持 Framework 目录。构建不需要下载 NuGet 包。

在仓库根目录运行以下命令。

```powershell
.\build.ps1
.\tests\check.ps1
```

- `build.ps1` 生成 `dist\SteamIconFixer.exe`，将本项目的 [MIT 许可证](../LICENSE) 嵌入 EXE 资源。版本号从 [AssemblyInfo.cs](../src/AssemblyInfo.cs) 的 `ProductInfo.Version` 读取。
- `tests\check.ps1` 运行离线测试，包括 URL 编码与字段保留、路径和写入保护、ICO 校验、重复修复以及 appinfo v39 至 v42 模拟样本。还会使用临时 hosts 文件测试按需写入、冲突处理、写后验证、失败回滚和还原。
- `.\tests\check.ps1 -Live` 增加本机 Steam 元数据只读检查、公开 AppID 440 的联网下载、缓存位置、写入回退和失效代理测试。
- 桌面集成测试可选。需 Python 3.10+，在交互式 Windows 桌面运行 `python -B -X utf8 .\tests\test_exe.py`。它会把 EXE 放到临时模拟桌面，测试同目录、子目录以及从其他工作目录启动时的拖放和传参。检查连续处理、无弹窗、原文件 ID、创建时间、启动参数、硬链接保护及目录中有无额外文件。

测试样本位于 `build` 下。测试不改写真实 hosts，不触发管理员授权。读取 Steam 缓存格式参考 [SteamAppInfo](https://github.com/xPaw/SteamAppInfo#appinfovdf)。

## CDN 修复维护

- [CdnProbe.cs](../src/CdnProbe.cs) 只探测 [Network.cs](../src/Network.cs) 列出的四个 Steam 域名。备用地址来自 [阿里公共 DNS](https://www.alidns.com/) 和 [Google Public DNS](https://developers.google.com/speed/public-dns/docs/doh/json)。直连候选 IPv4 时，[SslStream](https://learn.microsoft.com/en-us/dotnet/api/system.net.security.sslstream.authenticateasclient?view=netframework-4.8.1) 仍使用原域名进行认证。
- 更新测试图标时，同时核对 AppID、clienticon 标识和图标内容的 SHA-256。样本变更会导致校验拒绝旧配置，请勿跳过证书或内容验证。
- [Diagnostics.cs](../src/Diagnostics.cs) 将修改范围限制在系统 hosts。管理员子进程独立重做探测，不接受外部指定的路径、IP 或域名。还原只移除工具标记区间，区间格式不符时停止。自动测试使用临时文件和模拟探测结果，不能代替隔离环境中的 UAC 与系统 DNS 测试。

## 发布

1. 核对 `ProductInfo.Version` 与[发布说明](RELEASE.md)中的版本、链接及体积。本次发布的标签为 `v2.0.2`。
2. 运行 `.\release.ps1`。它会编译程序、执行离线测试、压缩单个 EXE，并校验压缩包中的 EXE 与原文件一致。`release\v版本号\` 中会生成 `SteamIconFixer.exe`、`SteamIconFixer.zip` 和 `SHA256SUMS.txt`。三份文件必须来自同一次构建。
3. 提交源码、文档、许可证、测试和工作流。生成目录、压缩包与 EXE 由 `.gitignore` 排除。确认提交已通过 Windows 工作流。
4. 在 GitHub 的 Releases 页面为该提交创建版本标签和发布草稿，填写中文标题与发布说明，上传三个附件。核对版本和文件后再发布。详见 [GitHub 发布指南](https://docs.github.com/en/repositories/releasing-projects-on-github/managing-releases-in-a-repository)。
5. 重新下载三个附件，按 [README 的校验步骤](../README.md#校验下载) 复核两份散列值。确认最新版下载链接有效，旧版发布仍可访问。

[Windows 工作流](../.github/workflows/windows.yml) 在主分支推送、拉取请求和手动触发时运行离线构建与测试，保存上述三个文件。它只申请读取仓库内容的权限，不会自动创建公开 Release。
