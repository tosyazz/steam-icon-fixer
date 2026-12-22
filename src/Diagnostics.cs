using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Security.Principal;
using System.Text;
using System.Threading;
using System.Windows.Forms;

namespace SteamIcons
{
    // Latin-1 is used as a byte-preserving view. Our own entries contain only ASCII.
    sealed class Hosts
    {
        const int Limit = 4 << 20;
        static readonly string Begin = "# SteamIconFixer BEGIN v1", End = "# SteamIconFixer END v1";
        static readonly Encoding Bytes = Encoding.GetEncoding(28591);
        readonly byte[] raw;
        readonly string original, outside;
        int mappedMask = -1;
        internal bool Active { get { return original != outside; } }

        internal Hosts(byte[] file)
        {
            if (file.Length > Limit || Array.IndexOf(file, (byte)0, 0) >= 0)
                throw new InvalidDataException("hosts 格式不受支持，未修改。");
            raw = file;
            original = outside = Bytes.GetString(file);
            int start = original.IndexOf(Begin, StringComparison.Ordinal), last = original.IndexOf(End, StringComparison.Ordinal);
            if (start >= 0 || last >= 0) {
                if (start < 1 || last <= start || start != original.LastIndexOf(Begin, StringComparison.Ordinal)
                    || last != original.LastIndexOf(End, StringComparison.Ordinal))
                    throw Changed();
                int first = start - 1;
                if (original[first] != '\n') throw Changed();
                if (first > 0 && original[first - 1] == '\r') first--;
                int next = last + End.Length;
                if (next < original.Length && original[next] == '\r') next++;
                if (next < original.Length && original[next++] != '\n') throw Changed();
                string[] entries = original.Substring(start, last - start).Replace("\r\n", "\n").Split('\n');
                if (entries.Length < 3 || entries[0] != Begin || entries[entries.Length - 1] != "") throw Changed();
                var seen = new List<string>(4);
                for (int i = 1; i < entries.Length - 1; ++i) {
                    string[] fields = entries[i].Split(' ');
                    if (fields.Length != 2 || !CdnProbe.PublicV4(fields[0]) ||
                        Array.IndexOf(Network.Nodes, fields[1]) < 0 || seen.Contains(fields[1])) throw Changed();
                    seen.Add(fields[1]);
                }
                // A later entry must not be joined to an originally unterminated line.
                string separator = first > 0 && next < original.Length &&
                    original[first - 1] != '\n' && original[first - 1] != '\r' &&
                    original[next] != '\n' && original[next] != '\r' ? "\r\n" : "";
                outside = original.Substring(0, first) + separator + original.Substring(next);
            }
        }

        static IOException Changed() { return new IOException("hosts 标记已被编辑，为保护其他记录已停止。"); }

        internal bool Mapped(string host)
        {
            int idx = Array.IndexOf(Network.Nodes, host);
            if (idx < 0) return false;
            lock (this) {
                if (mappedMask < 0) {
                    mappedMask = 0;
                    foreach (string line in outside.Split('\r', '\n')) {
                        int hash = line.IndexOf('#');
                        string text = (hash >= 0 ? line.Substring(0, hash) : line).Trim();
                        if (text.Length == 0) continue;
                        string[] words = text.Split((char[])null, StringSplitOptions.RemoveEmptyEntries);
                        for (int w = 1; w < words.Length; w++) {
                            string token = words[w].TrimEnd('.');
                            for (int n = 0; n < Network.Nodes.Length; n++)
                                if (Files.Same(token, Network.Nodes[n])) mappedMask |= 1 << n;
                        }
                    }
                }
                return (mappedMask & (1 << idx)) != 0;
            }
        }

        internal byte[] Remove() { return Bytes.GetBytes(outside); }
        internal byte[] Add(IDictionary<string, string> records)
        {
            if (Active || records.Count == 0) throw Changed();
            var b = new StringBuilder(original.Length + 256);
            b.Append(original).Append("\r\n").Append(Begin).Append("\r\n");
            foreach (var entry in records) {
                if (Array.IndexOf(Network.Nodes, entry.Key) < 0 || Mapped(entry.Key) || !CdnProbe.PublicV4(entry.Value)) throw Changed();
                b.Append(entry.Value).Append(' ').Append(entry.Key).Append("\r\n");
            }
            b.Append(End).Append("\r\n");
            if (b.Length > Limit) throw Changed();
            return Bytes.GetBytes(b.ToString());
        }

        internal static Hosts Read(string file)
        {
            using (var f = File.Open(file, FileMode.Open, FileAccess.Read, FileShare.ReadWrite))
                return new Hosts(Files.Read(f, Limit));
        }

        void Replace(string file, byte[] value)
        {
            if ((File.GetAttributes(file) & (FileAttributes.ReadOnly | FileAttributes.ReparsePoint)) != 0)
                throw new IOException("hosts 为只读或重定向文件。");
            using (var f = File.Open(file, FileMode.Open, FileAccess.ReadWrite, FileShare.Read)) {
                Files.Identity(f, true);
                var current = Files.Read(f, Limit);
                if (!Files.Equal(raw, current)) throw Changed();
                Files.Commit(f, current, value);
            }
        }

        internal void Restore(string file)
        {
            if (Active) Replace(file, Remove());
        }

        internal bool Apply(string file, IDictionary<string, string> records, Func<IDictionary<string, string>, bool> verify)
        {
            var output = Add(records);
            var written = new Hosts(output);
            if (!written.Active || !Files.Equal(written.Remove(), raw)) throw Changed();
            Replace(file, output);
            bool success = false;
            try {
                success = verify(records);
                return success;
            } finally {
                // Never overwrite changes made by another application during the network check.
                if (!success) written.Restore(file);
            }
        }
    }

    static class CdnRepair
    {
        static readonly string SystemFile = Path.Combine(Environment.SystemDirectory, @"drivers\etc\hosts");
        const int Applied = 0, Restored = 1, Normal = 2, NoRoute = 3, Conflict = 4, Reverted = 5, Locked = 6, Changed = 7, Partial = 8;

        internal static bool Installed()
        {
            try { return Hosts.Read(SystemFile).Active; }
            catch (Exception) { return false; }
        }

        static string ProbeHost(string host, object state)
        {
            var a = (object[])state;
            if (((Func<string, bool>)a[1])(host)) return "";
            if (((Hosts)a[0]).Mapped(host)) return null;
            return ((Func<string, string>)a[2])(host);
        }

        static string ConfirmHost(string host, object state)
        {
            var records = (IDictionary<string, string>)state;
            IPAddress target;
            if (!IPAddress.TryParse(records[host], out target)) return null;
            for (int i = 0; i <= 12; i++) {
                if (i > 0) Thread.Sleep(250);
                try {
                    if (Array.IndexOf(Dns.GetHostAddresses(host), target) >= 0)
                        return CdnProbe.Healthy(host) ? host : null;
                } catch (Exception) { }
            }
            return null;
        }

        // Exercise all branches on an isolated hosts fixture without starting an elevated process.
        internal static int Execute(string file, bool undo, bool write, Func<string, bool> healthy,
                                    Func<string, string> alternative, Func<IDictionary<string, string>, bool> verify)
        {
            var hosts = Hosts.Read(file);
            if (undo) {
                if (!hosts.Active) return Normal;
                if (write) hosts.Restore(file);
                return Restored;
            }
            if (hosts.Active) return Changed;
            // Empty = healthy. Null = unavailable, already mapped or timed out.
            var result = CdnProbe.Batch(Network.Nodes, 22000, ProbeHost, new object[] { hosts, healthy, alternative });
            int failed = 0;
            bool conflict = false;
            var records = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            for (int i = 0; i < result.Length; i++) {
                if (result[i] == "") continue;
                string host = Network.Nodes[i];
                failed++;
                if (hosts.Mapped(host)) conflict = true;
                else if (result[i] != null) records.Add(host, result[i]);
            }
            if (failed == 0) return Normal;
            if (records.Count == 0) return conflict ? Conflict : NoRoute;
            if (write && !hosts.Apply(file, records, verify)) return Reverted;
            return failed == records.Count ? Applied : Partial;
        }

        static bool Confirm(IDictionary<string, string> records)
        {
            string[] hosts = new string[records.Count];
            records.Keys.CopyTo(hosts, 0);
            return Array.IndexOf(CdnProbe.Batch(hosts, 10500, ConfirmHost, records), null) < 0;
        }

        static bool Admin()
        {
            using (var id = WindowsIdentity.GetCurrent())
                return new WindowsPrincipal(id).IsInRole(WindowsBuiltInRole.Administrator);
        }

        // Fixed operations only. The elevated process never takes paths, hosts or IPs from its caller.
        internal static int Helper(bool undo)
        {
            try {
                if (!Admin()) return Locked;
                return Execute(SystemFile, undo, true, CdnProbe.Healthy, CdnProbe.Alternative, Confirm);
            } catch (UnauthorizedAccessException) { return Locked; }
              catch (Exception) { return Changed; }
        }

        internal static string Run(bool undo)
        {
            int code;
            if (Admin()) {
                try { code = Execute(SystemFile, undo, true, CdnProbe.Healthy, CdnProbe.Alternative, Confirm); }
                catch (UnauthorizedAccessException) { code = Locked; }
            } else {
                code = Execute(SystemFile, undo, false, CdnProbe.Healthy, CdnProbe.Alternative, Confirm);
                if (code == Applied || code == Restored || code == Partial) {
                    try {
                        var info = new ProcessStartInfo(Application.ExecutablePath, undo ? "--cdn-restore" : "--cdn-apply") {
                            UseShellExecute = true, Verb = "runas", WorkingDirectory = AppDomain.CurrentDomain.BaseDirectory
                        };
                        using (var child = Process.Start(info)) {
                            child.WaitForExit();
                            code = child.ExitCode;
                        }
                    } catch (Win32Exception ex) {
                        if (ex.NativeErrorCode == 1223) throw new IOException("已取消管理员授权，未修改 hosts。");
                        throw;
                    }
                }
            }
            switch (code) {
                case Normal: return undo ? "没有需要还原的记录。" : "4 个图标节点均可用，无需修改 hosts。";
                case Applied: return "CDN 已修复并复查通过，建议重启 Steam。";
                case Partial: return "部分节点已修复，其他节点仍不可用。";
                case Restored: return "已移除本工具的 hosts 记录，建议重启 Steam。";
                case Conflict: throw new IOException("发现已有的 CDN 映射，未覆盖。请检查 hosts。");
                case NoRoute: throw new IOException("未找到可验证的备用地址，未修改 hosts。请检查网络或代理。");
                case Reverted: throw new IOException("修改后验证未通过，已自动还原 hosts。");
                case Locked: throw new IOException("系统拒绝修改 hosts，请检查文件权限。");
                default: throw new IOException("无法安全完成操作，请检查 hosts 是否被占用或编辑。");
            }
        }
    }
}
