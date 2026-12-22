using System.Reflection;
using System.Runtime.InteropServices;

[assembly: AssemblyTitle("Steam 图标修复")]
[assembly: AssemblyDescription("Windows 上的 Steam 游戏快捷方式图标修复工具")]
[assembly: AssemblyProduct("SteamIconFixer")]
[assembly: AssemblyCompany("SteamIconFixer Contributors")]
[assembly: AssemblyCopyright("Copyright (c) 2026 SteamIconFixer Contributors · MIT License")]
[assembly: AssemblyVersion(SteamIcons.ProductInfo.Version + ".0")]
[assembly: AssemblyFileVersion(SteamIcons.ProductInfo.Version + ".0")]
[assembly: AssemblyInformationalVersion(SteamIcons.ProductInfo.Version)]
[assembly: ComVisible(false)]

namespace SteamIcons
{
    internal static class ProductInfo
    {
        internal const string Version = "2.0.0";
    }
}
