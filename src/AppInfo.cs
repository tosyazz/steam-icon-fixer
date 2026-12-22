using System;
using System.IO;
using System.Text;

namespace SteamIcons
{
    // Valve appinfo versions 39–42. Read just the matching app's KeyValues payload.
    sealed class AppInfo
    {
        internal string Key = "";
        internal bool Invalid;
        int commonId, iconId;

        internal static bool IsKey(string s)
        {
            if (s == null || s.Length != 40) return false;
            for (int i = 0; i < 40; i++) {
                char c = s[i];
                if ((uint)(c - '0') > 9 && (uint)((c | 32) - 'a') > 5) return false;
            }
            return true;
        }

        internal static uint Shard(uint id)
        {
            unchecked {
                uint h = (id ^ (id >> 16)) * 0x85ebca6b;
                h = (h ^ (h >> 13)) * 0xc2b2ae35;
                return (h ^ (h >> 16)) & 255;
            }
        }

        internal AppInfo(string root, uint id)
        {
            if (root == null) return;
            string cache = Path.Combine(root, "appcache");
            foreach (string file in new[] { Path.Combine(cache, @"appinfo\appinfo_" + Shard(id).ToString("x2") + ".vdf"),
                                            Path.Combine(cache, "appinfo.vdf") }) {
                if (!File.Exists(file)) continue;
                try {
                    using (var f = new FileStream(file, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
                    using (var r = new BinaryReader(f)) {
                        uint magic = r.ReadUInt32(); r.ReadUInt32();
                        if (magic == 0x0756442a) ReadShard(r, id);
                        else if (magic >= 0x07564427 && magic <= 0x07564429) ReadOld(r, id, magic & 255);
                        else throw new InvalidDataException();
                    }
                    if (Key != "") break;
                } catch (Exception) { Invalid = true; }
            }
        }

        static byte[] Block(BinaryReader r, long size)
        {
            if (size < 0 || size > (64 << 20)) throw new InvalidDataException();
            byte[] buf = r.ReadBytes((int)size);
            if (buf.Length != size) throw new InvalidDataException();
            return buf;
        }

        static bool Match(byte[] data, int start, int len, string target)
        {
            if (len != target.Length) return false;
            for (int i = 0; i < len; i++) if ((data[start + i] | 32) != target[i]) return false;
            return true;
        }

        static int Zero(byte[] data, int p)
        {
            int end = Array.IndexOf(data, (byte)0, p);
            if (end < 0) throw new InvalidDataException();
            return end;
        }

        void ScanKeys(byte[] data, uint count)
        {
            if (count > 2000000 || count > data.Length) throw new InvalidDataException();
            commonId = iconId = -1;
            int p = 0;
            for (int i = 0; i < (int)count; ++i) {
                int end = Zero(data, p);
                if (Match(data, p, end - p, "common")) commonId = i;
                else if (Match(data, p, end - p, "clienticon")) iconId = i;
                p = end + 1;
            }
        }

        void ReadShard(BinaryReader r, uint id)
        {
            if (r.ReadUInt32() != Shard(id) || r.ReadUInt32() != 256) throw new InvalidDataException();
            uint count = r.ReadUInt32(), indexSize = r.ReadUInt32(), nKeys = r.ReadUInt32(),
                 keySize = r.ReadUInt32(), size = r.ReadUInt32();
            r.BaseStream.Position = 44;
            long start = 44L + indexSize + keySize;
            if (count > indexSize / 16 || start + size > r.BaseStream.Length) throw new InvalidDataException();
            while (count-- > 0) {
                uint n = r.ReadUInt32(), offset = r.ReadUInt32(), length = r.ReadUInt32(), summary = r.ReadUInt32();
                if (r.BaseStream.Position + summary > 44L + indexSize || offset + (long)length > size)
                    throw new InvalidDataException();
                if (n == id) {
                    r.BaseStream.Position = 44L + indexSize;
                    ScanKeys(Block(r, keySize), nKeys);
                    r.BaseStream.Position = start + offset + 20;
                    Parse(Block(r, length - 20L), (int)nKeys);
                    return;
                }
                r.BaseStream.Position += summary;
            }
        }

        void ReadOld(BinaryReader r, uint id, uint version)
        {
            long table = version == 41 ? r.ReadInt64() : r.BaseStream.Length;
            if (table < 0 || table > r.BaseStream.Length) throw new InvalidDataException();
            while (r.BaseStream.Position < table) {
                uint n = r.ReadUInt32();
                if (n == 0) return;
                uint length = r.ReadUInt32();
                if (r.BaseStream.Position + length > table) throw new InvalidDataException();
                if (n != id) { r.BaseStream.Position += length; continue; }
                int skip = version >= 40 ? 60 : 40;
                r.BaseStream.Position += skip;
                byte[] data = Block(r, length - skip);
                int nKeys = -1;
                if (version == 41) {
                    r.BaseStream.Position = table;
                    uint count = r.ReadUInt32();
                    ScanKeys(Block(r, r.BaseStream.Length - table - 4), count);
                    nKeys = (int)count;
                }
                Parse(data, nKeys);
                return;
            }
        }

        void Parse(byte[] data, int keyCount)
        {
            int p = 0, depth = 0;
            bool[] stack = new bool[129];
            while (p < data.Length) {
                int kind = data[p++];
                if (kind == 8) {
                    if (depth == 0 || stack[--depth]) break;
                    continue;
                }
                bool isCommon, isIcon;
                if (keyCount < 0) {
                    int end = Zero(data, p);
                    isCommon = Match(data, p, end - p, "common");
                    isIcon = Match(data, p, end - p, "clienticon");
                    p = end + 1;
                } else {
                    if (p + 4 > data.Length) throw new InvalidDataException();
                    uint idx = BitConverter.ToUInt32(data, p);
                    p += 4;
                    if (idx >= (uint)keyCount) throw new InvalidDataException();
                    isCommon = (int)idx == commonId;
                    isIcon = (int)idx == iconId;
                }
                if (kind == 0) {
                    if (depth > 128) throw new InvalidDataException();
                    stack[depth++] = isCommon;
                } else if (kind == 1) {
                    int end = Zero(data, p);
                    if (isIcon && depth > 0 && stack[depth - 1] && end - p == 40) {
                        string value = Encoding.UTF8.GetString(data, p, 40);
                        if (IsKey(value)) { Key = value.ToLowerInvariant(); return; }
                    }
                    p = end + 1;
                } else if (kind == 5) {
                    while (p + 1 < data.Length && BitConverter.ToUInt16(data, p) != 0) p += 2;
                    p += 2;
                } else if (kind == 7 || kind == 10) p += 8;
                else if (kind >= 2 && kind <= 6) p += 4;
                else break;
            }
        }
    }
}
