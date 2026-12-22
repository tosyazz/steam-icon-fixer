using System;
using System.Collections.Generic;
using System.IO;
using System.Net;
using System.Net.Security;
using System.Net.Sockets;
using System.Security.Authentication;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;

namespace SteamIcons
{
    // Only probe known Steam image hosts. No endpoint or file name comes from the command line.
    static class CdnProbe
    {
        const int MaxBytes = 512 * 1024;
        static readonly string SamplePath = Network.AppPath(440, "f568912870a4684f9ec76277a1a404dda6bab213");
        static readonly Network Direct = new Network(true);
        static readonly string[] DohServices = { "https://dns.alidns.com/resolve", "https://dns.google/resolve" };

        static void CloseTcp(object s) { ((TcpClient)s).Close(); }
        static bool KnownHost(string host) { return Array.IndexOf(Network.Nodes, host) >= 0; }
        static void Spawn(ParameterizedThreadStart work, object state) { new Thread(work) { IsBackground = true }.Start(state); }

        // Known SHA-256 of AppID 440 icon: 697d6419d133a0b13e8b0ea10aaa82655c0abe86094cb249f5e417dcf20b3523
        static bool Valid(byte[] image, int offset, int count)
        {
            if (image == null || count <= 0 || !Steam.ValidIcon(image, offset, count)) return false;
            using (var sha = SHA256.Create()) {
                byte[] h = sha.ComputeHash(image, offset, count);
                return BitConverter.ToUInt64(h, 0) == 0xb1a033d119647d69UL &&
                       BitConverter.ToUInt64(h, 8) == 0x6582aa0aa10e8b3eUL &&
                       BitConverter.ToUInt64(h, 16) == 0x49b24c0986be0a5cUL &&
                       BitConverter.ToUInt64(h, 24) == 0x23350bf2dc17e4f5UL;
            }
        }

        internal static bool Healthy(string host)
        {
            if (!KnownHost(host)) return false;
            try {
                byte[] img = Direct.Get("https://" + host + SamplePath, MaxBytes, 5000);
                return Valid(img, 0, img.Length);
            } catch (Exception) { return false; }
        }

        internal static bool PublicV4(string address)
        {
            IPAddress ip;
            if (address == null || !IPAddress.TryParse(address, out ip) || ip.AddressFamily != AddressFamily.InterNetwork ||
                address != ip.ToString()) return false;
            byte[] b = ip.GetAddressBytes();
            int a = b[0], c = b[1], d = b[2];
            return !(a == 0 || a == 10 || a == 127 || a >= 224 || (a == 169 && c == 254) ||
                (a == 172 && c >= 16 && c <= 31) || (a == 100 && c >= 64 && c <= 127) ||
                (a == 192 && (c == 168 || c == 0 || (c == 88 && d == 99))) ||
                (a == 198 && (c == 18 || c == 19 || (c == 51 && d == 100))) || (a == 203 && c == 0 && d == 113));
        }

        static string[] Addresses(string host, string service)
        {
            try {
                string json = Encoding.UTF8.GetString(Direct.Get(service + "?name=" + host + "&type=A", 65536, 4000));
                var obj = (Dictionary<string, object>)new JavaScriptSerializer().DeserializeObject(json);
                if (Convert.ToInt32(obj["Status"]) != 0) return new string[0];
                var answers = new List<string>(2);
                foreach (Dictionary<string, object> record in (object[])obj["Answer"]) {
                    if (Convert.ToInt32(record["type"]) != 1) continue;
                    string ip = record["data"] as string;
                    if (PublicV4(ip) && !answers.Contains(ip)) answers.Add(ip);
                    if (answers.Count == 2) break;
                }
                return answers.ToArray();
            } catch (Exception) { return new string[0]; }
        }

        // Preserve SNI and certificate verification for the original name when testing an IP.
        static bool Verify(string host, string address)
        {
            if (!PublicV4(address)) return false;
            try {
                using (var tcp = new TcpClient(AddressFamily.InterNetwork))
                using (new Timer(CloseTcp, tcp, 6500, Timeout.Infinite)) {
                    tcp.ReceiveTimeout = tcp.SendTimeout = 5000;
                    tcp.Connect(IPAddress.Parse(address), 443);
                    using (var tls = new SslStream(tcp.GetStream(), false))
                    using (var data = new MemoryStream(32768)) {
                        tls.AuthenticateAsClient(host, null, SslProtocols.Tls12, true);
                        var request = Encoding.ASCII.GetBytes("GET " + SamplePath +
                            " HTTP/1.0\r\nHost: " + host + "\r\nAccept-Encoding: identity\r\nConnection: close\r\n\r\n");
                        tls.Write(request, 0, request.Length);
                        byte[] chunk = new byte[16384];
                        int n;
                        while ((n = tls.Read(chunk, 0, chunk.Length)) > 0) {
                            if (data.Length + n > MaxBytes) return false;
                            data.Write(chunk, 0, n);
                        }
                        byte[] raw = data.GetBuffer();
                        int len = (int)data.Length;
                        string header = Encoding.ASCII.GetString(raw, 0, len < 16384 ? len : 16384);
                        int split = header.IndexOf("\r\n\r\n", StringComparison.Ordinal);
                        if (split < 0 || !(header.StartsWith("HTTP/1.1 200 ", StringComparison.Ordinal) ||
                                           header.StartsWith("HTTP/1.0 200 ", StringComparison.Ordinal))) return false;
                        return Valid(raw, split + 4, len - split - 4);
                    }
                }
            } catch (Exception) { return false; }
        }

        // Shared bounded parallel runner using dedicated background threads (avoids ThreadPool starvation).
        sealed class Worker
        {
            readonly string host;
            readonly string[] input, answers;
            readonly Func<string, object, string> work;
            readonly object ctx;
            readonly List<string> seen;
            string winner;
            int pending;
            bool closed;

            internal Worker(string[] input, Func<string, object, string> work, object ctx)
            {
                this.input = input; this.work = work; this.ctx = ctx;
                answers = new string[input.Length]; pending = input.Length;
            }

            internal Worker(string host) { this.host = host; seen = new List<string>(3); pending = DohServices.Length; }

            void Finish(int slot = -1, string value = null)
            {
                lock (this) {
                    if (closed) return;
                    if (slot >= 0) answers[slot] = value;
                    else if (value != null && winner == null) { winner = value; Monitor.Pulse(this); }
                    if (--pending == 0) Monitor.Pulse(this);
                }
            }

            string Wait(int timeout)
            {
                int deadline = Environment.TickCount + timeout;
                lock (this) {
                    while (pending > 0 && winner == null) {
                        int left = deadline - Environment.TickCount;
                        if (left <= 0) break;
                        Monitor.Wait(this, left);
                    }
                    closed = true;
                    return winner;
                }
            }

            internal string[] RunBatch(int timeout)
            {
                if (pending > 0) {
                    for (int i = 0; i < input.Length; i++) Spawn(StepBatch, i);
                    Wait(timeout);
                }
                return answers;
            }

            void StepBatch(object state)
            {
                int i = (int)state;
                string value = null;
                try { value = work(input[i], ctx); }
                catch (Exception) { }
                Finish(i, value);
            }

            internal string RunRace()
            {
                for (int i = 0; i < DohServices.Length; i++) Spawn(Query, DohServices[i]);
                return Wait(11500);
            }

            void Query(object state)
            {
                try {
                    foreach (string ip in Addresses(host, (string)state)) {
                        bool launch = false;
                        lock (this) {
                            if (winner == null && !closed && seen.Count < 3 && !seen.Contains(ip)) {
                                seen.Add(ip); pending++; launch = true;
                            }
                        }
                        if (launch) Spawn(Check, ip);
                    }
                } finally { Finish(); }
            }

            void Check(object state)
            {
                string ip = (string)state;
                bool ok = false;
                try {
                    bool skip;
                    lock (this) skip = winner != null || closed;
                    if (!skip) ok = Verify(host, ip);
                } finally { Finish(-1, ok ? ip : null); }
            }
        }

        // Match answers to their inputs; missing or late answers remain null.
        internal static string[] Batch(string[] input, int timeout, Func<string, object, string> work, object ctx)
        {
            return new Worker(input, work, ctx).RunBatch(timeout);
        }

        internal static string Alternative(string host)
        {
            return KnownHost(host) ? new Worker(host).RunRace() : null;
        }
    }
}
