using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Drawing;

namespace SteamIcons
{
    static class CoreTests
    {
        static void Check(bool test, string what)
        {
            if (!test) throw new Exception("FAILED " + what);
            Console.WriteLine("PASS " + what);
        }

        // Never touch a real hosts file or invoke the administrator helper during tests.
        static void HostsTests(string root)
        {
            string path = Path.Combine(root,"test-hosts");
            string broken = Network.Nodes[0];
            string ip = "1.1.1.1"; // Synthetic fixture only. No network calls.
            byte[] original = Encoding.UTF8.GetPreamble().Concat(
                Encoding.UTF8.GetBytes("# 中文注释\n127.0.0.1 localhost\r\n# preserve no final newline")).ToArray();
            File.WriteAllBytes(path,original);
            Func<string,bool> unhealthy = name => name != broken;
            CdnRepair.Execute(path,false,true,n=>true,n=>{throw new Exception("unexpected lookup");},map=>false);
            Check(original.SequenceEqual(File.ReadAllBytes(path)),"healthy CDN leaves hosts untouched");
            CdnRepair.Execute(path,false,false,unhealthy,n=>ip,map=>true);
            Check(original.SequenceEqual(File.ReadAllBytes(path)),"unprivileged preflight is read only");
            CdnRepair.Execute(path,false,true,unhealthy,n=>null,map=>true);
            Check(original.SequenceEqual(File.ReadAllBytes(path)),"no verified candidate, no changes");
            CdnRepair.Execute(path,false,true,unhealthy,n=>ip,map=>false);
            Check(original.SequenceEqual(File.ReadAllBytes(path)),"failed validation rolls back byte for byte");
            CdnRepair.Execute(path,false,true,unhealthy,n=>ip,map=>map.Count==1 && map[broken]==ip);
            byte[] mapped = File.ReadAllBytes(path);
            Check(Hosts.Read(path).Active && Encoding.UTF8.GetString(mapped).Contains(ip+" "+broken),
                  "only the failed hostname is added");
            CdnRepair.Execute(path,false,true,unhealthy,n=>ip,map=>true);
            Check(mapped.SequenceEqual(File.ReadAllBytes(path)),"no duplicate repair block");
            CdnRepair.Execute(path,true,true,unhealthy,n=>ip,map=>true);
            Check(original.SequenceEqual(File.ReadAllBytes(path)),"restore preserves BOM, comments and line endings");
            File.WriteAllBytes(path,mapped);
            byte[] extra = Encoding.ASCII.GetBytes("127.0.0.1 after.example\r\n");
            File.WriteAllBytes(path,mapped.Concat(extra).ToArray());
            CdnRepair.Execute(path,true,true,unhealthy,n=>ip,map=>true);
            Check(original.Concat(new byte[]{13,10}).Concat(extra).SequenceEqual(File.ReadAllBytes(path)),
                  "restore keeps later user edits on a separate line");
            File.WriteAllText(path,"127.0.0.1 alias "+broken.ToUpperInvariant()+". # keep\n");
            var existing = File.ReadAllBytes(path);
            CdnRepair.Execute(path,false,true,unhealthy,n=>ip,map=>true);
            Check(existing.SequenceEqual(File.ReadAllBytes(path)),"never replace third-party mappings");
            File.WriteAllBytes(path,mapped);
            var snapshot = Hosts.Read(path);
            File.AppendAllText(path,"# concurrent edit\n");
            bool guarded = false;
            try { snapshot.Restore(path); } catch (IOException) { guarded = true; }
            Check(guarded && File.ReadAllText(path).EndsWith("edit\n"),"concurrent changes protected");
            File.WriteAllText(path,File.ReadAllText(path).Replace(ip+" "+broken,ip+" unknown.example"));
            guarded = false;
            try { Hosts.Read(path); } catch (IOException) { guarded = true; }
            Check(guarded,"reject tampered managed entries");
            Check(new[]{"127.0.0.1","0.0.0.0","10.0.0.8","192.168.1.1","198.18.0.1",
                         "169.254.1.1","::1","bad data","224.0.0.1"}.All(v=>!CdnProbe.PublicV4(v)),
                  "reject private, reserved and malformed candidates");
        }

        static void ParserTests()
        {
            const string hash = "f568912870a4684f9ec76277a1a404dda6bab213";
            Check(Shortcut.ParseId("steam://rungameid/440", null) == 440, "ParseId rungameid");
            Check(Shortcut.ParseId("STEAM://RUN/440/?x=1", null) == 440, "ParseId run with query");
            Check(Shortcut.ParseId(@"C:\Steam\steam.exe", "\"-applaunch\" \"440\" -novid") == 440, "ParseId quoted applaunch");
            Check(Shortcut.ParseId(@"C:\Windows\explorer.exe", "\"steam://rungameid/440\"") == 440, "ParseId explorer uri");
            bool conflict = false;
            try { Shortcut.ParseId(@"C:\Steam\steam.exe", "-applaunch 440 -applaunch 570"); }
            catch (InvalidDataException) { conflict = true; }
            Check(conflict, "ParseId rejects conflicting AppIDs");
            Check(AppInfo.IsKey(hash) && !AppInfo.IsKey(hash.Substring(0, 39)) && !AppInfo.IsKey(hash.Replace('f', 'g')), "AppInfo.IsKey");
        }

        static void AppInfoFixture(string root, int version)
        {
            const uint id = 440;
            const string hash = "f568912870a4684f9ec76277a1a404dda6bab213";
            var fields = new[] { "appinfo", "common", "name", "clienticon" };
            byte[] table = Encoding.UTF8.GetBytes(String.Join("\0",fields) + "\0");
            byte[] data;
            using (var buffer = new MemoryStream())
            using (var writer = new BinaryWriter(buffer)) {
                for (int i=0; i<fields.Length; i++) {
                    writer.Write((byte)(i<2 ? 0 : 1));
                    if (version >= 41) writer.Write(i);
                    else writer.Write(Encoding.UTF8.GetBytes(fields[i]+"\0"));
                    if (i>=2) writer.Write(Encoding.UTF8.GetBytes((i==2 ? "Example" : hash)+"\0"));
                }
                writer.Write(new byte[] {8,8,8});
                data = buffer.ToArray();
            }
            string app = Path.Combine(root, "format-" + version);
            uint shard = AppInfo.Shard(id);
            string path = Path.Combine(app, "appcache", version == 42 ?
                Path.Combine("appinfo", "appinfo_" + shard.ToString("x2") + ".vdf") : "appinfo.vdf");
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            using (var w = new BinaryWriter(File.Create(path))) {
                w.Write(0x07564400 + version); w.Write(1);
                if (version == 42) {
                    w.Write(shard); w.Write(256); w.Write(1); w.Write(80); w.Write(fields.Length);
                    w.Write(table.Length); w.Write(20 + data.Length); w.Write(0); w.Write(0);
                    w.Write(id); w.Write(0); w.Write(20 + data.Length); w.Write(64); w.Write(new byte[64]);
                    w.Write(table); w.Write(new byte[20]); w.Write(data);
                } else {
                    int header = version == 39 ? 40 : 60;
                    if (version == 41) w.Write(16L + 8 + header + data.Length + 4);
                    w.Write(id); w.Write(header + data.Length); w.Write(new byte[header]); w.Write(data); w.Write(0);
                    if (version == 41) { w.Write(fields.Length); w.Write(table); }
                }
            }
            var parsed = new AppInfo(app, id);
            Check(parsed.Key == hash && !parsed.Invalid,"appinfo v" + version);
        }
        [STAThread]
        static void Main(string[] args)
        {
            Console.OutputEncoding = Encoding.UTF8;
            string root = Path.GetFullPath(args[0]);
            string steam = Path.Combine(root,"steam"), cache = Path.Combine(root,"cache");
            string dir = Path.Combine(steam,"steam","games");
            Directory.CreateDirectory(dir);
            string file = Path.Combine(root,"sample.url");
            const string uri = "[InternetShortcut]\r\nURL=steam://rungameid/440\r\n";
            var test = new Steam(false,steam,cache);
            string ico = Path.Combine(dir,"440.ico");
            using (var f = File.Create(ico)) SystemIcons.Information.Save(f);
            Check(Steam.IconIssue(ico) == "" && !Steam.ValidIcon(new byte[25]),"ICO structure");
            Check(Files.Same(root, AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\')) &&
                  Files.Same(root, Environment.CurrentDirectory), "simulated desktop is EXE and working directory");
            string sub = Directory.CreateDirectory(Path.Combine(root,"Games")).FullName;
            string nested = Path.Combine(sub,"game.url");
            File.WriteAllText(file,uri);
            File.WriteAllText(nested,uri);
            var entries = Directory.GetFileSystemEntries(root,"*",SearchOption.AllDirectories).OrderBy(p=>p).ToArray();
            Check(test.Inspect(file,true).Status == "已修复" && new Shortcut(file).Icon == ico,
                  "repair a shortcut next to the executable");
            Check(File.ReadAllText(nested) == uri && test.Inspect(nested,true).Status == "已修复" &&
                  new Shortcut(nested).Icon == ico, "repair only the selected shortcut in a subfolder");
            Check(entries.SequenceEqual(Directory.GetFileSystemEntries(root,"*",SearchOption.AllDirectories).OrderBy(p=>p)),
                  "no sidecar files or directories");
            foreach (var encoding in new Encoding[] {Encoding.Unicode, Encoding.BigEndianUnicode, new UTF8Encoding(false), Encoding.UTF8, Encoding.Default}) {
                string note = encoding.GetString(encoding.GetBytes("测试")) == "测试" ? "测试" : "test";
                string text = "[other]\nIconFile=keep\n" + uri + "IDList=" + note + "\r\n; note\r\n[extra]\nFoo=Bar";
                File.WriteAllText(file,text,encoding);
                byte[] bytes = File.ReadAllBytes(file);
                var r = test.Inspect(file,false);
                Check(r.CanFix && File.ReadAllBytes(file).SequenceEqual(bytes),"diagnosis read-only");
                r = test.Fix(r);
                Check(!r.Failed && File.ReadAllText(file,encoding) == text.Replace("[extra]",
                    "IconFile=" + ico + "\r\nIconIndex=0\r\n[extra]"),"preserve " + encoding.WebName);
                Check(test.Inspect(file,true).Status == "正常","idempotent");
            }
            File.WriteAllText(file,uri);
            Environment.SetEnvironmentVariable("ICON_TEST_NAME","sample");
            string literal = Path.Combine(root,"%ICON_TEST_NAME%.url");
            File.WriteAllText(literal,uri);
            Check(test.Inspect(literal,true).Status == "已修复" && File.ReadAllText(file) == uri &&
                  File.ReadAllText(literal).Contains("IconIndex=0"),"only write the literal dropped path");
            var old = test.Inspect(file,false);
            File.WriteAllText(file,"external change");
            Check(test.Fix(old).Failed && File.ReadAllText(file)=="external change","reject stale update");
            File.WriteAllText(file,uri);
            File.SetAttributes(file,FileAttributes.ReadOnly);
            try { Check(test.Inspect(file,true).Failed && File.ReadAllText(file)==uri,"read-only skipped"); }
            finally { File.SetAttributes(file,FileAttributes.Normal); }
            File.WriteAllText(file,uri + "IconFile=Z:\\old\\steam\\games\\440.ico\r\n");
            Check(test.Inspect(file,true).Status == "已修复","stale path repair");
            File.WriteAllBytes(ico,new byte[0]);
            Check(test.Inspect(file,false).Status == "图标为空","empty ICO");
            File.WriteAllBytes(ico,new byte[24]);
            Check(test.Inspect(file,false).Status == "图标损坏","invalid ICO");
            for (int version=39; version<=42; version++) AppInfoFixture(root, version);
            HostsTests(root);
            ParserTests();
            if (args.Length < 2) return;
            Check(Network.Nodes.Any(CdnProbe.Healthy),"live Steam CDN probe");
            Check(Network.Nodes.Any(host=>CdnProbe.Alternative(host)!=null),"live alternate via DoH, TLS and known ICO");
            string real = Steam.Find();
            string shards = real == null ? "" : Path.Combine(real,"appcache","appinfo");
            if (Directory.Exists(shards)) {
                int total=0, keys=0, errors=0;
                foreach (string part in Directory.GetFiles(shards,"appinfo_*.vdf")) {
                    using (var b = new BinaryReader(File.OpenRead(part))) {
                        if (b.BaseStream.Length < 48) continue;
                        b.BaseStream.Position = 44;
                        var info = new AppInfo(real,b.ReadUInt32());
                        if (info.Invalid) errors++;
                        if (info.Key != "") ++keys;
                        ++total;
                    }
                }
                Console.WriteLine("Steam shards: {0}, keys: {1}, errors: {2}",total,keys,errors);
                Check(errors==0,"v42 shards");
            }
            var live = new Steam(false,steam,cache);
            File.WriteAllText(file,uri);
            Report item = live.Inspect(file,true);
            Console.WriteLine(item.Detail);
            Check(!item.Failed && item.Status == "已修复" && Steam.IconIssue(new Shortcut(file).Icon)=="" &&
                  Files.Same(Path.GetDirectoryName(new Shortcut(file).Icon),dir) && Directory.GetFiles(root,"*.ico").Length == 0,
                  "live metadata + CDN stores the icon only in the Steam cache");
            string good = new Shortcut(file).Icon;
            File.WriteAllBytes(good,new byte[]{1,2,3});
            File.SetAttributes(good,FileAttributes.ReadOnly);
            try {
                item = live.Inspect(file,true);
                Check(!item.Failed && Files.Same(Path.GetDirectoryName(new Shortcut(file).Icon),cache) &&
                      Directory.GetFiles(root,"*.ico").Length == 0, "unwritable icon fallback outside EXE folder");
            } finally { File.SetAttributes(good,FileAttributes.Normal); }
            Environment.SetEnvironmentVariable("HTTPS_PROXY","http://127.0.0.1:1");
            Environment.SetEnvironmentVariable("NO_PROXY","");
            var proxy = new Network(false);
            string key = "f568912870a4684f9ec76277a1a404dda6bab213";
            bool failed = false;
            try { proxy.Download(440,ref key); } catch (IOException) { failed=true; }
            Check(failed,"invalid proxy test");
        }
    }
}
