using System;
using System.Text;
using System.Text.RegularExpressions;
using System.Linq;
using System.IO;
using System.Collections.Generic;

namespace SteamIcons
{
    sealed class Shortcut
    {
        internal string FileName, Icon, Index;
        internal uint Id;
        internal bool Duplicate;
        string identity;
        byte[] raw;
        UrlFile url;

        static uint ParseId(string target, string args)
        {
            const string uri = @"^steam://(?:rungameid|run)/([0-9]{1,10})(?=$|[/?#])";
            const RegexOptions opt = RegexOptions.IgnoreCase | RegexOptions.CultureInvariant;
            var matches = new HashSet<string>();
            var m = Regex.Match(target.Trim().Trim('"'), uri, opt);
            if (m.Success) matches.Add(m.Groups[1].Value);
            if (args != null) {
                string exe = Path.GetFileName(target.Trim('"'));
                if (Files.Same(exe, "steam.exe")) {
                    foreach (Match a in Regex.Matches(args, @"(?<!\S)""?-applaunch""?\s+""?([0-9]{1,10})""?(?=\s|$)", opt))
                        matches.Add(a.Groups[1].Value);
                }
                if (Files.Same(exe, "steam.exe") || Files.Same(exe, "explorer.exe")) {
                    foreach (Match part in Regex.Matches(args, @"""[^""]*""|\S+")) {
                        m = Regex.Match(part.Value.Trim('"'), uri, opt);
                        if (m.Success) matches.Add(m.Groups[1].Value);
                    }
                }
            }
            uint id;
            if (matches.Count != 1 || !UInt32.TryParse(matches.First(), out id) || id == 0)
                throw new InvalidDataException("非 Steam 游戏快捷方式或 AppID 不明确");
            return id;
        }

        internal Shortcut(string path)
        {
            // A dropped file name is literal, even if it contains %VARIABLE%.
            FileName = Files.Local(path, false);
            string ext = Path.GetExtension(FileName);
            if (FileName == null || !(Files.Same(ext, ".url") || Files.Same(ext, ".lnk")))
                throw new InvalidDataException("仅支持本地 .url 或 .lnk");
            using (var f = new FileStream(FileName, FileMode.Open, FileAccess.Read, FileShare.Read)) {
                identity = Files.Identity(f, false);
                raw = Files.Read(f, Files.MaxLink);
            }
            if (Files.Same(ext, ".url")) {
                url = new UrlFile(raw);
                Id = ParseId(url.Target, null);
                Icon = url.Icon;
                Index = url.Index;
                Duplicate = url.Duplicate;
            } else {
                ShellData link = ShellData.Read(raw);
                Id = ParseId(link.Target, link.Args);
                Icon = link.Icon;
                Index = link.Index.ToString();
            }
        }

        FileStream OpenOriginal()
        {
            if (Files.Protected(FileName)) throw new IOException("位于程序目录或工作目录，请把工具放在独立文件夹");
            if ((File.GetAttributes(FileName) & FileAttributes.ReadOnly) != 0) throw new IOException("文件只读");
            var f = new FileStream(FileName, FileMode.Open, FileAccess.ReadWrite, FileShare.Read);
            try {
                if (Files.Identity(f, true) != identity || !Files.Read(f, Files.MaxLink).SequenceEqual(raw))
                    throw new IOException("快捷方式已变化，请重新拖入");
                return f;
            } catch { f.Dispose(); throw; }
        }
        internal void CheckAccess() { using (OpenOriginal()) { } }
        internal void Repair(string icon)
        {
            if (Steam.IconIssue(icon) != "") throw new IOException("图标校验失败");
            byte[] output;
            if (url != null) {
                output = url.Update(icon);
                var check = new UrlFile(output);
                if (check.Target != url.Target || check.Icon != icon || check.Index != "0")
                    throw new IOException("快捷方式字段校验失败");
            } else output = ShellData.Read(raw, icon).Output;
            using (var f = OpenOriginal()) Files.Commit(f, raw, output);
            Files.Refresh(FileName);
        }
    }

    // Preserve other sections, field order, original line endings and encoding.
    sealed class UrlFile
    {
        internal string Target, Icon = "", Index = "";
        internal bool Duplicate;
        readonly List<string> lines = new List<string>();
        readonly Dictionary<int, string> fields = new Dictionary<int, string>();
        Encoding encoding;
        int end;
        string eol = "\r\n";
        bool ascii;

        internal UrlFile(byte[] data)
        {
            ascii = data.All(b => b < 128);
            int offset = 0;
            if (data.Take(3).SequenceEqual(new byte[]{239,187,191})) { encoding = new UTF8Encoding(true, true); offset = 3; }
            else if (data.Take(2).SequenceEqual(new byte[]{255,254})) { encoding = new UnicodeEncoding(false,true,true); offset = 2; }
            else if (data.Take(2).SequenceEqual(new byte[]{254,255})) { encoding = new UnicodeEncoding(true,true,true); offset = 2; }
            else if (data.Length >= 2 && data[0] == 91 && data[1] == 0) encoding = new UnicodeEncoding(false,false,true);
            else encoding = new UTF8Encoding(false,true);
            string text;
            try { text = encoding.GetString(data, offset, data.Length - offset); }
            catch (DecoderFallbackException) {
                if (offset != 0) throw;
                encoding = Encoding.GetEncoding(Encoding.Default.CodePage, EncoderFallback.ExceptionFallback, DecoderFallback.ExceptionFallback);
                text = encoding.GetString(data);
                if (!data.SequenceEqual(encoding.GetBytes(text))) throw new InvalidDataException("无法无损识别编码");
            }
            if (text.Contains("\0")) throw new InvalidDataException("无效 URL 文件");
            bool inside = false, found = false;
            foreach (Match row in Regex.Matches(text, @"[^\r\n]*(?:\r\n|\r|\n|$)")) {
                if (row.Length == 0) continue;
                int pos = lines.Count;
                lines.Add(row.Value);
                string body = row.Value.TrimEnd('\r','\n');
                Match header = Regex.Match(body, @"^\s*\[([^\]]+)\]\s*(?:[;#].*)?$");
                if (header.Success) {
                    if (inside) end = pos;
                    inside = Files.Same(header.Groups[1].Value.Trim(), "InternetShortcut");
                    if (inside && found) throw new InvalidDataException("重复的 InternetShortcut 节");
                    found |= inside;
                    continue;
                }
                if (!inside) continue;
                int eq = body.IndexOf('=');
                if (eq < 0) continue;
                string key = body.Substring(0, eq).Trim().ToLowerInvariant();
                string value = body.Substring(eq + 1).Trim();
                if (key == "url") {
                    if (Target != null) throw new InvalidDataException("存在多个 URL");
                    Target = value;
                    if (body.Length < row.Length) eol = row.Value.Substring(body.Length);
                } else if (key == "iconfile" || key == "iconindex") {
                    if (fields.ContainsValue(key)) Duplicate = true;
                    fields.Add(pos, key);
                    if (key == "iconfile") Icon = value;
                    else Index = value;
                }
            }
            if (inside) end = lines.Count;
            if (Target == null) throw new InvalidDataException("缺少 InternetShortcut 或 URL");
        }

        internal byte[] Update(string icon)
        {
            var output = new List<string>(lines);
            foreach (var pair in fields) {
                string line = lines[pair.Key];
                int i = line.IndexOf('=') + 1;
                while (i < line.Length && (line[i] == ' ' || line[i] == '\t')) i++;
                output[pair.Key] = line.Substring(0,i) + (pair.Value == "iconfile" ? icon : "0")
                    + line.Substring(line.TrimEnd('\r','\n').Length);
            }
            string extra = "";
            if (!fields.ContainsValue("iconfile")) extra += "IconFile=" + icon + eol;
            if (!fields.ContainsValue("iconindex")) extra += "IconIndex=0" + eol;
            if (extra != "") {
                if (end > 0 && output[end-1].TrimEnd('\r','\n') == output[end-1]) extra = eol + extra;
                output.Insert(end, extra);
            }
            string text = String.Concat(output);
            if (!ascii || icon.All(c => c < 128)) {
                try { return encoding.GetPreamble().Concat(encoding.GetBytes(text)).ToArray(); }
                catch (EncoderFallbackException) { }
            }
            return Encoding.Unicode.GetPreamble().Concat(Encoding.Unicode.GetBytes(text)).ToArray();
        }
    }
}
