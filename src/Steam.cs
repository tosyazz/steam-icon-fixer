using System;
using System.Collections.Generic;
using System.IO;
using Microsoft.Win32;

namespace SteamIcons
{
    sealed class Report
    {
        internal string Path, Status, Detail, Candidate, Key;
        internal bool CanFix, Failed;
        internal Shortcut Item;
        internal Report(string path) { Path = path; }
    }

    sealed class Steam
    {
        readonly Network network;
        readonly string root, games, cache;
        readonly Dictionary<string, string> keyCache = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);

        internal static string Reg(string path, string name = "")
        {
            try { return Registry.GetValue(path, name, null) as string; }
            catch (System.Security.SecurityException) { return null; }
            catch (UnauthorizedAccessException) { return null; }
        }

        internal static string Find()
        {
            foreach (var name in new[] {
                Reg(@"HKEY_CURRENT_USER\Software\Valve\Steam", "SteamPath"),
                Reg(@"HKEY_LOCAL_MACHINE\SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
                Reg(@"HKEY_LOCAL_MACHINE\SOFTWARE\Valve\Steam", "InstallPath"),
                @"%ProgramFiles(x86)%\Steam" }) {
                string dir = Files.Local(name);
                if (dir != null && File.Exists(Path.Combine(dir, "steam.exe"))) return dir;
            }
            return null;
        }

        internal Steam(bool direct = false, string steamRoot = null, string fallback = null)
        {
            network = new Network(direct);
            root = steamRoot ?? Find();
            games = root != null ? Path.Combine(root, @"steam\games") : null;
            cache = fallback ?? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                             @"SteamIconFixer\icons");
        }

        internal static bool ValidIcon(byte[] b) { return b != null && ValidIcon(b, 0, b.Length); }

        internal static bool ValidIcon(byte[] b, int offset, int length)
        {
            if (length < 22 || BitConverter.ToUInt32(b, offset) != 65536) return false;
            int count = BitConverter.ToUInt16(b, offset + 4), end = 6 + 16 * count;
            if (count == 0 || count > 512 || length < end) return false;
            for (int i = 14; i < end; i += 16) {
                uint size = BitConverter.ToUInt32(b, offset + i), pos = BitConverter.ToUInt32(b, offset + i + 4);
                if (size < 12 || pos < end || pos + (long)size > length) return false;
                int at = offset + (int)pos;
                if (BitConverter.ToUInt64(b, at) == 0x0a1a0a0d474e5089UL) continue;
                uint hdr = BitConverter.ToUInt32(b, at);
                if (hdr > size || !(hdr == 12 || hdr == 40 || hdr == 52 || hdr == 56 || hdr == 64 || hdr == 108 || hdr == 124))
                    return false;
            }
            return true;
        }

        internal static string IconIssue(string path)
        {
            if (path == null) return "图标路径无效";
            if (!File.Exists(path)) return "图标文件缺失";
            if (!Files.Same(Path.GetExtension(path), ".ico")) return "非 ICO 图标";
            try {
                using (var f = File.OpenRead(path)) {
                    if (f.Length == 0) return "图标为空";
                    return ValidIcon(Files.Read(f, Files.MaxIcon)) ? "" : "图标损坏";
                }
            } catch (IOException) { return "图标不可读或过大"; }
              catch (UnauthorizedAccessException) { return "图标访问受限"; }
        }

        static void Save(string path, byte[] data)
        {
            // Only generated icons must stay out of the EXE folder. Dropped shortcuts can live there.
            path = Files.Local(path, false);
            string parent = path != null ? Path.GetDirectoryName(path) : null;
            if (parent == null || Files.Same(parent.TrimEnd('\\'), AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\')))
                throw new IOException("无法在该目录保存图标");
            for (string dir = parent; dir != null; dir = Path.GetDirectoryName(dir))
                if (Directory.Exists(dir) && (File.GetAttributes(dir) & FileAttributes.ReparsePoint) != 0)
                    throw new IOException("图标目录被重定向");
            Directory.CreateDirectory(parent);
            if (IconIssue(path) == "") return;
            using (var f = new FileStream(path, FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.Read)) {
                Files.Identity(f, true);
                var old = Files.Read(f, Files.MaxIcon);
                if (!ValidIcon(old)) Files.Commit(f, old, data);
            }
        }

        string Locate(Report r)
        {
            foreach (var key in new[] { r.Key, r.Item.Id.ToString() }) {
                if (key == null || key.Length == 0) continue;
                foreach (string dir in new[] { games, cache }) {
                    if (dir == null) continue;
                    string p = Path.Combine(dir, key + ".ico");
                    if (IconIssue(p) == "") return p;
                }
            }
            return null;
        }

        string Resolve(Report r)
        {
            if (r.Candidate != null && IconIssue(r.Candidate) == "") return r.Candidate;
            if (r.Candidate != null) throw new IOException("候选图标已变化，请重新拖入");
            byte[] bytes = network.Download(r.Item.Id, ref r.Key);
            keyCache[r.Item.Id.ToString()] = r.Key;
            string name = r.Key + ".ico";
            if (games != null) {
                try {
                    string dest = Path.Combine(games, name);
                    Save(dest, bytes);
                    return dest;
                } catch (IOException) { }
                  catch (UnauthorizedAccessException) { }
            }
            string file = Path.Combine(cache, name);
            Save(file, bytes);
            return file;
        }

        internal Report Inspect(string path, bool auto)
        {
            var r = new Report(path);
            try {
                var item = r.Item = new Shortcut(path);
                string old = Files.Local(item.Icon);
                string issue = IconIssue(old);
                if (issue == "非 ICO 图标") {
                    string ext = Path.GetExtension(old);
                    if (Files.Same(ext, ".exe") || Files.Same(ext, ".dll") || Files.Same(ext, ".icl")) {
                        r.Status = "保留自定义图标";
                        return r;
                    }
                }
                if (issue == "" && item.Index == "0" && !item.Duplicate) {
                    r.Status = "正常";
                    if (auto) Files.Refresh(r.Path);
                    return r;
                }
                if (issue == "") r.Candidate = old;
                else {
                    string idStr = item.Id.ToString();
                    if (!keyCache.TryGetValue(idStr, out r.Key))
                        keyCache[idStr] = r.Key = new AppInfo(root, item.Id).Key;
                    if (r.Key == "") {
                        string rawIcon = item.Icon.Trim('"');
                        if (rawIcon.Length >= 44 && rawIcon.EndsWith(".ico", StringComparison.OrdinalIgnoreCase)) {
                            int cut = rawIcon.Length - 44;
                            if (cut == 0 || rawIcon[cut - 1] == '\\' || rawIcon[cut - 1] == '/') {
                                string stem = rawIcon.Substring(cut, 40);
                                if (AppInfo.IsKey(stem)) r.Key = stem.ToLowerInvariant();
                            }
                        }
                    }
                    r.Candidate = Locate(r);
                }
                r.Status = issue;
                r.CanFix = true;
                if (auto) return Fix(r);
            } catch (Exception e) {
                r.Failed = true;
                r.Detail = e.Message;
            }
            return r;
        }

        internal Report Fix(Report r)
        {
            if (!r.CanFix) return r;
            try {
                r.Item.CheckAccess();
                string icon = Resolve(r);
                r.Item.Repair(icon);
                r.Status = "已修复";
                r.Failed = r.CanFix = false;
                r.Item = null;
            } catch (Exception e) {
                r.Detail = e.Message;
                r.Failed = true;
            }
            return r;
        }
    }
}
