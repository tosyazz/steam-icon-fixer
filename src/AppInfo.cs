using System;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;
using System.Collections.Generic;

namespace SteamIcons
{
    // Valve appinfo versions 39–42. Read just the matching app's KeyValues payload.
    sealed class AppInfo
    {
        internal string Key = "";
        internal bool Invalid;
        internal static bool IsKey(string s) { return s != null && Regex.IsMatch(s, @"\A[a-fA-F0-9]{40}\z"); }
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
            string part = Path.Combine(cache, "appinfo", "appinfo_" + Shard(id).ToString("x2") + ".vdf");
            foreach (string file in new[] { part, Path.Combine(cache,"appinfo.vdf") }) {
                if (!File.Exists(file)) continue;
                try {
                    using (var f = new FileStream(file, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
                    using (var r = new BinaryReader(f)) {
                        uint magic = r.ReadUInt32(); r.ReadUInt32();
                        if (magic == 0x0756442a) ReadShard(r,id);
                        else if (magic >= 0x07564427 && magic <= 0x07564429) ReadOld(r,id,magic & 255);
                        else throw new InvalidDataException("版本不支持");
                    }
                    if (Key != "") break;
                } catch (Exception) { Invalid = true; }
            }
        }
        static byte[] Block(BinaryReader r, long size)
        {
            if (size < 0 || size > (64 << 20)) throw new InvalidDataException("数据块异常");
            byte[] buf = r.ReadBytes((int)size);
            if (buf.Length != size) throw new EndOfStreamException();
            return buf;
        }
        static string Str(byte[] data, ref int p)
        {
            int start = p;
            p = Array.IndexOf(data, (byte)0, start);
            if (p < 0) throw new InvalidDataException();
            return Encoding.UTF8.GetString(data, start, p++ - start);
        }
        static string[] Keys(byte[] data, uint count)
        {
            if (count > 2000000 || count > data.Length) throw new InvalidDataException();
            string[] keys = new string[count];
            int p = 0;
            for (int i = 0; i < keys.Length; ++i) keys[i] = Str(data, ref p);
            return keys;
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
                    var keys = Keys(Block(r, keySize), nKeys);
                    r.BaseStream.Position = start + offset + 20;
                    Parse(Block(r, length - 20L), keys);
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
                string[] keys = null;
                if (version == 41) {
                    r.BaseStream.Position = table;
                    uint count = r.ReadUInt32();
                    keys = Keys(Block(r, r.BaseStream.Length - table - 4), count);
                }
                Parse(data, keys);
                return;
            }
        }

        void Parse(byte[] data, string[] keys)
        {
            int p = 0;
            var stack = new Stack<string>();
            while (p < data.Length) {
                int kind = data[p++];
                if (kind == 8) {
                    if (stack.Count == 0 || stack.Pop() == "common") break;
                    continue;
                }
                string key;
                if (keys == null) key = Str(data, ref p);
                else { key = keys[BitConverter.ToUInt32(data,p)]; p += 4; }
                key = key.ToLowerInvariant();
                if (kind == 0) {
                    if (stack.Count > 128) throw new InvalidDataException();
                    stack.Push(key);
                } else if (kind == 1) {
                    string value = Str(data, ref p);
                    if (key == "clienticon" && stack.Count > 0 && stack.Peek() == "common" && IsKey(value)) {
                        Key = value.ToLowerInvariant();
                        return;
                    }
                } else if (kind == 5) {
                    while (p+1 < data.Length && BitConverter.ToUInt16(data,p) != 0) p += 2;
                    p += 2;
                } else if (kind == 7 || kind == 10) p += 8;
                else if (kind >= 2 && kind <= 6) p += 4;
                else break;
            }
        }
    }
}
