using System;
using System.IO;
using System.Linq;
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
        void GetClassID(out Guid clsid);
        [PreserveSig] int IsDirty();
        void Load(IStream stream);
        void Save(IStream stream, [MarshalAs(UnmanagedType.Bool)] bool clear);
        void GetSizeMax(out long size);
    }

    sealed class ShellData
    {
        [DllImport("shlwapi.dll")]
        [return: MarshalAs(UnmanagedType.Interface)]
        static extern IStream SHCreateMemStream(byte[] bytes, uint size);
        static readonly Guid LinkClass = new Guid("00021401-0000-0000-c000-000000000046");

        internal string Target, Args, Icon;
        internal int Index;
        string[] settings;
        internal byte[] Output;

        // Avoid IPersistFile.Save, which may replace the original file on disk.
        internal static ShellData Read(byte[] raw, string newIcon = null)
        {
            object obj = Activator.CreateInstance(Type.GetTypeFromCLSID(LinkClass));
            IStream input = null, output = null;
            var result = new ShellData();
            try {
                input = SHCreateMemStream(raw, (uint)raw.Length);
                var persist = (IPersistStream)obj;
                persist.Load(input);
                var link = (IShellLink)obj;
                var s = new StringBuilder(32768);
                link.GetPath(s, s.Capacity, IntPtr.Zero, 4);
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
                result.settings = new[] { result.Target, result.Args, dir, s.ToString(), key.ToString(), show.ToString() };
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
            if (newIcon != null) {
                ShellData check = Read(result.Output);
                if (!result.settings.SequenceEqual(check.settings) || check.Index != 0 || !Files.Same(check.Icon, newIcon))
                    throw new IOException("Shell 未保留快捷方式属性，已取消写入");
            }
            return result;
        }
    }

    static class Files
    {
        internal const int MaxLink = 4 << 20, MaxIcon = 12 << 20;
        [StructLayout(LayoutKind.Sequential)]
        struct Info
        {
            public uint Attr, CreatedLo, CreatedHi, AccessLo, AccessHi, WriteLo, WriteHi,
                        Volume, SizeHi, SizeLo, Links, IdHi, IdLo;
        }
        [DllImport("kernel32.dll", SetLastError = true)]
        static extern bool GetFileInformationByHandle(SafeFileHandle handle, out Info info);
        [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
        static extern uint GetFinalPathNameByHandle(SafeFileHandle h, StringBuilder path, uint size, uint flags);
        [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
        static extern uint GetDriveType(string path);
        [DllImport("shell32.dll", CharSet = CharSet.Unicode, ExactSpelling = true)]
        static extern void SHChangeNotify(int evt, uint flags, string path, IntPtr unused);

        internal static void Refresh(string path) { SHChangeNotify(0x2000, 0x2005, path, IntPtr.Zero); }
        internal static bool Same(string a, string b) { return String.Equals(a, b, StringComparison.OrdinalIgnoreCase); }
        internal static string Local(string name, bool expand = true)
        {
            if (String.IsNullOrWhiteSpace(name)) return null;
            name = name.Trim().Trim('"');
            if (expand) name = Environment.ExpandEnvironmentVariables(name);
            name = name.Replace('/', '\\');
            if (name.Length < 3 || name[1] != ':' || name[2] != '\\' || name.IndexOf(':', 2) >= 0
                || name.IndexOfAny(Path.GetInvalidPathChars()) >= 0) return null;
            try {
                if (GetDriveType(name.Substring(0, 3)) == 4) return null;
                return Path.GetFullPath(name);
            } catch (ArgumentException) { return null; }
              catch (PathTooLongException) { return null; }
        }
        internal static bool Protected(string path)
        {
            string full = Path.GetFullPath(path).TrimEnd('\\') + "\\";
            foreach (string dir in new[] { AppDomain.CurrentDomain.BaseDirectory, Environment.CurrentDirectory })
                if (full.StartsWith(Path.GetFullPath(dir).TrimEnd('\\') + "\\", StringComparison.OrdinalIgnoreCase)) return true;
            return false;
        }
        internal static string Identity(FileStream stream, bool writing)
        {
            Info info;
            if (!GetFileInformationByHandle(stream.SafeFileHandle, out info)) throw new IOException("无法核对文件身份");
            if (writing) {
                if (info.Links != 1 || (info.Attr & 1) != 0) throw new IOException("文件只读或存在硬链接");
                var buf = new StringBuilder(32768);
                uint len = GetFinalPathNameByHandle(stream.SafeFileHandle, buf, (uint)buf.Capacity, 0);
                if (len <= 4 || len >= buf.Capacity || !buf.ToString().StartsWith(@"\\?\") ||
                    !Same(buf.ToString(4, (int)len - 4), stream.Name) || Protected(stream.Name))
                    throw new IOException("位于程序目录、工作目录或重定向路径，已保护");
            }
            return String.Join("-", info.Volume, info.IdHi, info.IdLo, info.CreatedHi, info.CreatedLo);
        }
        internal static byte[] Read(FileStream f, int limit)
        {
            if (f.Length > limit) throw new IOException("文件过大");
            f.Position = 0;
            byte[] b = new byte[f.Length];
            for (int n = 0; n < b.Length;) {
                int size = f.Read(b, n, b.Length - n);
                if (size == 0) throw new EndOfStreamException();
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
            if (!Read(f, data.Length).SequenceEqual(data)) throw new IOException("回读校验失败");
        }
        internal static void Commit(FileStream f, byte[] before, byte[] data)
        {
            if (before.SequenceEqual(data)) return;
            try { Write(f, data); }
            catch (IOException) {
                try { Write(f, before); }
                catch (IOException e) { throw new IOException("写入失败且无法还原，请检查文件", e); }
                throw new IOException("写入失败，原内容已还原");
            }
        }
    }
}
