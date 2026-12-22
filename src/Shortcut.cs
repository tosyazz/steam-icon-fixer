using System;
using System.Collections.Generic;
using System.IO;
using System.Text;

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

        static string SteamUriId(string s)
        {
            int pos = s.StartsWith("steam://rungameid/", StringComparison.OrdinalIgnoreCase) ? 18 :
                      s.StartsWith("steam://run/", StringComparison.OrdinalIgnoreCase) ? 12 : -1;
            if (pos < 0) return null;
            int end = pos;
            while (end < s.Length && (uint)(s[end] - '0') <= 9) end++;
            int len = end - pos;
            return len >= 1 && len <= 10 && (end == s.Length || s[end] == '/' || s[end] == '?' || s[end] == '#')
                ? s.Substring(pos, len) : null;
        }

        static void Add(string v, ref string found, ref bool conflict)
        {
            if (v == null) return;
            if (found == null) found = v;
            else if (found != v) conflict = true;
        }

        static string Strip1(string s)
        {
            if (s.Length > 0 && s[0] == '"') s = s.Substring(1);
            return s.Length > 0 && s[s.Length - 1] == '"' ? s.Substring(0, s.Length - 1) : s;
        }

        internal static uint ParseId(string target, string args)
        {
            string found = null;
            bool conflict = false;
            Add(SteamUriId(target.Trim().Trim('"')), ref found, ref conflict);
            if (args != null) {
                string exe = Path.GetFileName(target.Trim('"'));
                bool isSteam = Files.Same(exe, "steam.exe");
                if (isSteam) {
                    string[] toks = args.Split((char[])null, StringSplitOptions.RemoveEmptyEntries);
                    for (int i = 0; i + 1 < toks.Length; i++) {
                        if (!Files.Same(Strip1(toks[i]), "-applaunch")) continue;
                        string b = Strip1(toks[i + 1]);
                        bool ok = b.Length >= 1 && b.Length <= 10;
                        for (int j = 0; ok && j < b.Length; j++) ok = (uint)(b[j] - '0') <= 9;
                        if (ok) Add(b, ref found, ref conflict);
                    }
                }
                if (isSteam || Files.Same(exe, "explorer.exe")) {
                    for (int i = 0; i < args.Length; ) {
                        while (i < args.Length && Char.IsWhiteSpace(args[i])) i++;
                        if (i >= args.Length) break;
                        int start = i, close = args[i] == '"' ? args.IndexOf('"', i + 1) : -1;
                        string tok;
                        if (close >= 0) { tok = args.Substring(start + 1, close - start - 1); i = close + 1; }
                        else {
                            while (i < args.Length && !Char.IsWhiteSpace(args[i])) i++;
                            tok = args.Substring(start, i - start).Trim('"');
                        }
                        Add(SteamUriId(tok), ref found, ref conflict);
                    }
                }
            }
            uint id;
            if (conflict || found == null || !UInt32.TryParse(found, out id) || id == 0)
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
            if ((File.GetAttributes(FileName) & FileAttributes.ReadOnly) != 0) throw new IOException("文件只读");
            var f = new FileStream(FileName, FileMode.Open, FileAccess.ReadWrite, FileShare.Read);
            try {
                if (Files.Identity(f, true) != identity || !Files.Equal(Files.Read(f, Files.MaxLink), raw))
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
        readonly List<int> fields = new List<int>();
        bool hasIcon, hasIndex, ascii = true;
        Encoding encoding;
        int end;
        string eol = "\r\n";

        internal UrlFile(byte[] data)
        {
            for (int i = 0; i < data.Length; i++) if (data[i] >= 128) { ascii = false; break; }
            int offset = 0;
            if (data.Length >= 3 && data[0] == 239 && data[1] == 187 && data[2] == 191) { encoding = new UTF8Encoding(true, true); offset = 3; }
            else if (data.Length >= 2 && data[0] == 255 && data[1] == 254) { encoding = new UnicodeEncoding(false, true, true); offset = 2; }
            else if (data.Length >= 2 && data[0] == 254 && data[1] == 255) { encoding = new UnicodeEncoding(true, true, true); offset = 2; }
            else if (data.Length >= 2 && data[0] == 91 && data[1] == 0) encoding = new UnicodeEncoding(false, false, true);
            else encoding = new UTF8Encoding(false, true);
            string text;
            try { text = encoding.GetString(data, offset, data.Length - offset); }
            catch (DecoderFallbackException) {
                if (offset != 0) throw;
                encoding = Encoding.GetEncoding(Encoding.Default.CodePage, EncoderFallback.ExceptionFallback, DecoderFallback.ExceptionFallback);
                text = encoding.GetString(data);
                if (!Files.Equal(data, encoding.GetBytes(text))) throw new InvalidDataException("无法无损识别编码");
            }
            if (text.IndexOf('\0') >= 0) throw new InvalidDataException("无效 URL 文件");
            bool inside = false, found = false;
            for (int i = 0; i < text.Length; ) {
                int start = i;
                while (i < text.Length && text[i] != '\r' && text[i] != '\n') i++;
                if (i < text.Length) i += (text[i] == '\r' && i + 1 < text.Length && text[i + 1] == '\n') ? 2 : 1;
                int pos = lines.Count;
                string row = text.Substring(start, i - start), body = row.TrimEnd('\r', '\n'), trimmed = body.Trim();
                lines.Add(row);
                int close = trimmed.Length > 2 && trimmed[0] == '[' ? trimmed.IndexOf(']') : -1;
                if (close > 1) {
                    string tail = trimmed.Substring(close + 1).TrimStart();
                    if (tail.Length == 0 || tail[0] == ';' || tail[0] == '#') {
                        if (inside) end = pos;
                        inside = Files.Same(trimmed.Substring(1, close - 1).Trim(), "InternetShortcut");
                        if (inside && found) throw new InvalidDataException("重复的 InternetShortcut 节");
                        found |= inside;
                        continue;
                    }
                }
                if (!inside) continue;
                int eq = body.IndexOf('=');
                if (eq < 0) continue;
                string key = body.Substring(0, eq).Trim(), value = body.Substring(eq + 1).Trim();
                if (Files.Same(key, "url")) {
                    if (Target != null) throw new InvalidDataException("存在多个 URL");
                    Target = value;
                    if (body.Length < row.Length) eol = row.Substring(body.Length);
                } else if (Files.Same(key, "iconfile")) {
                    Duplicate |= hasIcon; hasIcon = true; fields.Add((pos << 1) | 1); Icon = value;
                } else if (Files.Same(key, "iconindex")) {
                    Duplicate |= hasIndex; hasIndex = true; fields.Add(pos << 1); Index = value;
                }
            }
            if (inside) end = lines.Count;
            if (Target == null) throw new InvalidDataException("缺少 InternetShortcut 或 URL");
        }

        internal byte[] Update(string icon)
        {
            string extra = (hasIcon ? "" : "IconFile=" + icon + eol) + (hasIndex ? "" : "IconIndex=0" + eol);
            var sb = new StringBuilder(256);
            int fi = 0;
            for (int pos = 0; pos < lines.Count; pos++) {
                if (pos == end && extra != "") {
                    if (sb.Length > 0 && sb[sb.Length - 1] != '\r' && sb[sb.Length - 1] != '\n') sb.Append(eol);
                    sb.Append(extra);
                }
                string line = lines[pos];
                if (fi < fields.Count && (fields[fi] >> 1) == pos) {
                    int i = line.IndexOf('=') + 1, trim = line.TrimEnd('\r', '\n').Length;
                    while (i < line.Length && (line[i] == ' ' || line[i] == '\t')) i++;
                    sb.Append(line, 0, i).Append((fields[fi++] & 1) != 0 ? icon : "0").Append(line, trim, line.Length - trim);
                } else sb.Append(line);
            }
            if (end == lines.Count && extra != "") {
                if (sb.Length > 0 && sb[sb.Length - 1] != '\r' && sb[sb.Length - 1] != '\n') sb.Append(eol);
                sb.Append(extra);
            }
            string text = sb.ToString();
            bool iconAscii = true;
            if (ascii) for (int i = 0; i < icon.Length; i++) if (icon[i] >= 128) { iconAscii = false; break; }
            if (!ascii || iconAscii) {
                try { return Files.Concat(encoding.GetPreamble(), encoding.GetBytes(text)); }
                catch (EncoderFallbackException) { }
            }
            return Files.Concat(Encoding.Unicode.GetPreamble(), Encoding.Unicode.GetBytes(text));
        }
    }
}
