using System;
using System.IO;
using System.Text;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using Microsoft.Win32.SafeHandles;

namespace SteamIcons
{
    // Only the slots used by this utility are declared in full.
    [ComImport, Guid("000214F9-0000-0000-C000-000000000046"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IShellLink
    {
        void GetPath([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder s, int size, IntPtr data, int flags);
        void GetIDList(); void SetIDList();
        void GetDescription([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder s, int size);
        void SetDescription();
        void GetDirectory([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder s, int size);
        void SetDirectory();
        void GetArguments([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder s, int size);
        void SetArguments();
        void GetHotkey(out ushort key); void SetHotkey();
        void GetShow(out int cmd); void SetShow();
        void GetIcon([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder s, int size, out int index);
        void SetIcon([MarshalAs(UnmanagedType.LPWStr)] string path, int index);
    }

    [ComImport, Guid("00000109-0000-0000-C000-000000000046"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IPersistStream
    {
        void GetClassID();
        void IsDirty();
        void Load(IStream stream);
        void Save(IStream stream, [MarshalAs(UnmanagedType.Bool)] bool clear);
    }

    sealed class ShellData
    {
        [DllImport("shlwapi.dll")]
        [return: MarshalAs(UnmanagedType.Interface)]
        static extern IStream SHCreateMemStream(byte[] bytes, uint size);
        static readonly Type LinkType = Type.GetTypeFromCLSID(new Guid(0x00021401, 0, 0, 0xC0, 0, 0, 0, 0, 0, 0, 0x46));

        internal string Target, Args, Icon;
        internal int Index;
        string[] settings;
        internal byte[] Output;

        // Avoid IPersistFile.Save, which may replace the original file on disk.
        internal static ShellData Read(byte[] raw, string newIcon = null)
        {
            var buf = new StringBuilder(32768);
            ShellData result = ReadCore(raw, newIcon, buf);
            if (newIcon != null) {
                ShellData check = ReadCore(result.Output, null, buf);
                bool same = check.Index == 0 && Files.Same(check.Icon, newIcon);
                for (int i = 0; same && i < result.settings.Length; i++)
                    same = result.settings[i] == check.settings[i];
                if (!same) throw new IOException("Shell 未保留快捷方式属性，已取消写入");
            }
            return result;
        }

        static ShellData ReadCore(byte[] raw, string newIcon, StringBuilder s)
        {
            object obj = Activator.CreateInstance(LinkType);
            IStream input = null, output = null;
            var result = new ShellData();
            try {
                input = SHCreateMemStream(raw, (uint)raw.Length);
                var persist = (IPersistStream)obj;
                persist.Load(input);
                var link = (IShellLink)obj;
                link.GetPath(s.Clear(), s.Capacity, IntPtr.Zero, 4);
                result.Target = s.ToString();
                link.GetArguments(s.Clear(), s.Capacity);
                result.Args = s.ToString();
                link.GetIcon(s.Clear(), s.Capacity, out result.Index);
                result.Icon = s.ToString();
                ushort key; int show;
                link.GetHotkey(out key);
                link.GetShow(out show);
                link.GetDirectory(s.Clear(), s.Capacity);
                string dir = s.ToString();
                link.GetDescription(s.Clear(), s.Capacity);
                result.settings = new[] { result.Target, result.Args, dir, s.ToString(), ((int)key).ToString(), show.ToString() };
                if (newIcon != null) {
                    link.SetIcon(newIcon, 0);
                    output = SHCreateMemStream(null, 0);
                    persist.Save(output, false);
                    System.Runtime.InteropServices.ComTypes.STATSTG stat;
                    output.Stat(out stat, 1);
                    if (stat.cbSize < 76 || stat.cbSize > Files.MaxLink) throw new IOException("Shell 输出长度异常");
                    result.Output = new byte[stat.cbSize];
                    output.Seek(0, 0, IntPtr.Zero);
                    IntPtr count = Marshal.AllocHGlobal(4);
                    try {
                        output.Read(result.Output, result.Output.Length, count);
                        if (Marshal.ReadInt32(count) != result.Output.Length) throw new IOException("Shell 数据不完整");
                    } finally { Marshal.FreeHGlobal(count); }
                }
            } finally {
                if (input != null) Marshal.ReleaseComObject(input);
                if (output != null) Marshal.ReleaseComObject(output);
                Marshal.ReleaseComObject(obj);
            }
            return result;
        }
    }

    static class Files
    {
        internal const int MaxLink = 4 << 20, MaxIcon = 12 << 20;
        static readonly char[] InvalidPathChars = Path.GetInvalidPathChars();

        // BY_HANDLE_FILE_INFORMATION: 13 DWORDs (0:Attr, 1:CreatedLo, 2:CreatedHi, 7:Volume, 10:Links, 11:IdHi, 12:IdLo).
        [DllImport("kernel32.dll")]
        static extern bool GetFileInformationByHandle(SafeFileHandle handle, [Out] uint[] info);
        [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
        static extern uint GetFinalPathNameByHandle(SafeFileHandle h, StringBuilder path, uint size, uint flags);
        [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
        static extern uint GetDriveType(string path);
        [DllImport("shell32.dll", CharSet = CharSet.Unicode, ExactSpelling = true)]
        static extern void SHChangeNotify(int evt, uint flags, string path, IntPtr unused);

        internal static void Refresh(string path) { SHChangeNotify(0x2000, 0x2005, path, IntPtr.Zero); }
        internal static bool Same(string a, string b) { return String.Equals(a, b, StringComparison.OrdinalIgnoreCase); }

        internal static bool Equal(byte[] a, byte[] b)
        {
            if (ReferenceEquals(a, b)) return true;
            if (a == null || b == null || a.Length != b.Length) return false;
            for (int i = 0; i < a.Length; i++) if (a[i] != b[i]) return false;
            return true;
        }

        internal static byte[] Concat(byte[] a, byte[] b)
        {
            if (a.Length == 0) return b;
            if (b.Length == 0) return a;
            byte[] r = new byte[a.Length + b.Length];
            Array.Copy(a, 0, r, 0, a.Length);
            Array.Copy(b, 0, r, a.Length, b.Length);
            return r;
        }

        internal static string Local(string name, bool expand = true)
        {
            if (String.IsNullOrWhiteSpace(name)) return null;
            name = name.Trim().Trim('"');
            if (expand) name = Environment.ExpandEnvironmentVariables(name);
            name = name.Replace('/', '\\');
            if (name.Length < 3 || name[1] != ':' || name[2] != '\\' || name.IndexOf(':', 2) >= 0
                || name.IndexOfAny(InvalidPathChars) >= 0) return null;
            try {
                if (GetDriveType(name.Substring(0, 3)) == 4) return null;
                return Path.GetFullPath(name);
            } catch (ArgumentException) { return null; }
              catch (PathTooLongException) { return null; }
        }

        internal static string Identity(FileStream stream, bool writing)
        {
            var info = new uint[13];
            if (!GetFileInformationByHandle(stream.SafeFileHandle, info)) throw new IOException("无法核对文件身份");
            if (writing) {
                if (info[10] != 1 || (info[0] & 1) != 0) throw new IOException("文件只读或存在硬链接");
                var buf = new StringBuilder(512);
                uint len = GetFinalPathNameByHandle(stream.SafeFileHandle, buf, (uint)buf.Capacity, 0);
                if (len >= buf.Capacity && len <= 32768)
                    len = GetFinalPathNameByHandle(stream.SafeFileHandle, buf = new StringBuilder((int)len + 1), (uint)buf.Capacity, 0);
                if (len <= 4 || len >= buf.Capacity || buf.ToString(0, 4) != @"\\?\" ||
                    !Same(buf.ToString(4, (int)len - 4), stream.Name))
                    throw new IOException("无法确认原文件路径或路径被重定向，已跳过");
            }
            return String.Concat(info[7], "-", info[11], "-", info[12], "-", info[2], "-", info[1]);
        }

        internal static byte[] Read(FileStream f, int limit)
        {
            if (f.Length > limit) throw new IOException("文件过大");
            f.Position = 0;
            byte[] b = new byte[f.Length];
            for (int n = 0; n < b.Length;) {
                int size = f.Read(b, n, b.Length - n);
                if (size == 0) throw new IOException("文件读取不完整");
                n += size;
            }
            return b;
        }

        static void Write(FileStream f, byte[] data)
        {
            f.Position = 0;
            f.Write(data, 0, data.Length);
            f.SetLength(data.Length);
            f.Flush(true);
            if (!Equal(Read(f, data.Length), data)) throw new IOException("回读校验失败");
        }

        internal static void Commit(FileStream f, byte[] before, byte[] data)
        {
            if (Equal(before, data)) return;
            try { Write(f, data); }
            catch (IOException) {
                try { Write(f, before); }
                catch (IOException e) { throw new IOException("写入失败且无法还原，请检查文件", e); }
                throw new IOException("写入失败，原内容已还原");
            }
        }
    }
}
