using System;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Security;
using System.Net.Sockets;
using System.Security.Authentication;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Collections.Generic;

namespace SteamIcons
{
    // Only probe known Steam image hosts. No endpoint or file name comes from the command line.
    static class CdnProbe
    {
        const string SampleSha256 = "697d6419d133a0b13e8b0ea10aaa82655c0abe86094cb249f5e417dcf20b3523";
        const int MaxBytes = 512 * 1024;

        static string Sample(string host)
        {
            if (!Network.Nodes.Contains(host)) throw new InvalidDataException();
            return Network.Url(host, 440, Network.ProbeKey);
        }

        internal static bool Valid(byte[] image)
        {
            if (!Steam.ValidIcon(image)) return false;
            using (var sha = SHA256.Create())
                return Files.Same(BitConverter.ToString(sha.ComputeHash(image)).Replace("-",""),SampleSha256);
        }

        internal static bool Healthy(string host)
        {
            try {
                var net = new Network(true);
                return Valid(net.Get(Sample(host),MaxBytes,5000));
            } catch (Exception) { return false; }
        }

        internal static bool PublicV4(string address)
        {
            IPAddress ip;
            if (!IPAddress.TryParse(address,out ip) || ip.AddressFamily != AddressFamily.InterNetwork ||
                address != ip.ToString()) return false;
            byte[] b = ip.GetAddressBytes();
            int a=b[0], c=b[1], d=b[2];
            return !(a==0 || a==10 || a==127 || a>=224 || (a==169 && c==254) ||
                (a==172 && c>=16 && c<=31) || (a==100 && c>=64 && c<=127) ||
                (a==192 && (c==168 || c==0 || (c==88 && d==99))) ||
                (a==198 && (c==18 || c==19 || (c==51 && d==100))) || (a==203 && c==0 && d==113));
        }

        internal static string[] Addresses(string host, string service)
        {
            if (!Network.Nodes.Contains(host)) return new string[0];
            try {
                var net = new Network(true);
                string json = Encoding.UTF8.GetString(net.Get(service + "?name=" + host + "&type=A",65536,4000));
                var obj = (Dictionary<string,object>)new JavaScriptSerializer().DeserializeObject(json);
                if (Convert.ToInt32(obj["Status"]) != 0) return new string[0];
                var answers = new List<string>();
                foreach (Dictionary<string,object> record in (object[])obj["Answer"]) {
                    if (Convert.ToInt32(record["type"]) != 1) continue;
                    string ip = record["data"] as string;
                    if (PublicV4(ip) && !answers.Contains(ip)) answers.Add(ip);
                    if (answers.Count == 2) break;
                }
                return answers.ToArray();
            } catch (Exception) { return new string[0]; }
        }

        // Preserve SNI and certificate verification for the original name when testing an IP.
        internal static bool Verify(string host, string address)
        {
            if (!Network.Nodes.Contains(host) || !PublicV4(address)) return false;
            try {
                using (var tcp = new TcpClient(AddressFamily.InterNetwork))
                using (var deadline = new Timer(_ => tcp.Close(),null,6500,Timeout.Infinite)) {
                    tcp.ReceiveTimeout = tcp.SendTimeout = 5000;
                    tcp.Connect(IPAddress.Parse(address),443);
                    using (var tls = new SslStream(tcp.GetStream(),false))
                    using (var data = new MemoryStream()) {
                        tls.AuthenticateAsClient(host,null,SslProtocols.Tls12,true);
                        var request = Encoding.ASCII.GetBytes("GET " + new Uri(Sample(host)).AbsolutePath +
                            " HTTP/1.0\r\nHost: " + host + "\r\nAccept-Encoding: identity\r\nConnection: close\r\n\r\n");
                        tls.Write(request,0,request.Length);
                        byte[] chunk = new byte[16384];
                        int n;
                        while ((n=tls.Read(chunk,0,chunk.Length)) > 0) {
                            if (data.Length+n>MaxBytes) return false;
                            data.Write(chunk,0,n);
                        }
                        byte[] raw = data.ToArray();
                        string header = Encoding.ASCII.GetString(raw,0,Math.Min(raw.Length,16384));
                        int split = header.IndexOf("\r\n\r\n",StringComparison.Ordinal);
                        if (split<0 || !(header.StartsWith("HTTP/1.1 200 ") || header.StartsWith("HTTP/1.0 200 "))) return false;
                        return Valid(raw.Skip(split+4).ToArray());
                    }
                }
            } catch (Exception) { return false; }
        }

        // Match answers to their inputs; missing or late answers remain null.
        internal static T[] Batch<T>(IList<string> input, int timeout, Func<string,T> work) where T : class
        {
            var jobs = new Task<T>[input.Count];
            var answers = new T[input.Count];
            for (int i=0; i<input.Count; i++)
                jobs[i] = Task.Factory.StartNew(state => work((string)state),input[i]);
            Task.WaitAll(jobs, timeout);
            for (int i=0; i<jobs.Length; i++)
                if (jobs[i].Status == TaskStatus.RanToCompletion) answers[i] = jobs[i].Result;
            return answers;
        }

        internal static string Alternative(string host)
        {
            var ips = new List<string>();
            string[] services = { "https://dns.alidns.com/resolve", "https://dns.google/resolve" };
            foreach (var group in Batch(services,5500,url=>Addresses(host,url))) {
                if (group == null) continue;
                foreach (string ip in group) if (ips.Count < 3 && !ips.Contains(ip)) ips.Add(ip);
            }
            foreach (string address in Batch(ips,7300,ip=>Verify(host,ip) ? ip : null))
                if (address != null) return address;
            return null;
        }
    }
}
