using System;
using System.Collections.Generic;
using System.IO;
using System.Net;
using System.Net.Cache;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;

namespace SteamIcons
{
    sealed class Network
    {
        internal static readonly string[] Nodes = { "cdn.cloudflare.steamstatic.com", "cdn.fastly.steamstatic.com",
                                                    "cdn.akamai.steamstatic.com", "cdn.steamstatic.com" };
        static readonly RequestCachePolicy NoCache = new RequestCachePolicy(RequestCacheLevel.NoCacheNoStore);

        static Network()
        {
            ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
            if (ServicePointManager.DefaultConnectionLimit < 8) ServicePointManager.DefaultConnectionLimit = 8;
        }

        static void AbortRequest(object s) { ((HttpWebRequest)s).Abort(); }

        readonly bool direct;
        readonly string proxy;
        readonly string[] noProxy;
        IWebProxy cachedProxy;
        bool proxyReady;
        int preferredNode;

        internal Network(bool direct)
        {
            this.direct = direct;
            if (direct) return;
            proxy = Environment.GetEnvironmentVariable("HTTPS_PROXY");
            if (!String.IsNullOrWhiteSpace(proxy)) {
                string raw = Environment.GetEnvironmentVariable("NO_PROXY") ?? "";
                if (raw.Length > 0) noProxy = raw.Split(',');
            }
        }

        string Mode()
        {
            return direct ? "忽略代理直连" : String.IsNullOrWhiteSpace(proxy) ? "系统代理设置" : "HTTPS_PROXY 环境变量";
        }

        IWebProxy GetProxy(Uri destination)
        {
            if (direct) return null;
            if (noProxy != null) {
                for (int i = 0; i < noProxy.Length; i++) {
                    string entry = noProxy[i].Trim().TrimStart('.').ToLowerInvariant();
                    if (entry.Length > 0 && (entry == "*" || Files.Same(entry, destination.Host) ||
                        destination.Host.EndsWith("." + entry, StringComparison.OrdinalIgnoreCase))) return null;
                }
            }
            if (!proxyReady) {
                if (String.IsNullOrWhiteSpace(proxy)) cachedProxy = WebRequest.GetSystemWebProxy();
                else {
                    Uri uri;
                    if (!Uri.TryCreate(proxy.Contains("://") ? proxy : "http://" + proxy, UriKind.Absolute, out uri)
                        || uri.Scheme != "http") throw new IOException("HTTPS_PROXY 无效，支持 HTTP 隧道代理");
                    var result = new WebProxy(uri);
                    string ui = uri.UserInfo;
                    if (ui.Length > 0) {
                        int sep = ui.IndexOf(':');
                        result.Credentials = new NetworkCredential(
                            Uri.UnescapeDataString(sep < 0 ? ui : ui.Substring(0, sep)),
                            sep < 0 ? "" : Uri.UnescapeDataString(ui.Substring(sep + 1)));
                    }
                    cachedProxy = result;
                }
                proxyReady = true;
            }
            return cachedProxy;
        }

        static string Explain(WebException e)
        {
            var response = e.Response as HttpWebResponse;
            if (response != null) using (response) return "HTTP " + (int)response.StatusCode + " " + response.StatusDescription;
            switch (e.Status) {
                case WebExceptionStatus.NameResolutionFailure: return "DNS 解析失败，请检查网络和 DNS 设置";
                case WebExceptionStatus.ProxyNameResolutionFailure: return "代理 DNS 解析失败，请核对代理地址";
                case WebExceptionStatus.TrustFailure: return "TLS 证书异常，请检查系统时间或 HTTPS 拦截";
                case WebExceptionStatus.SecureChannelFailure: return "TLS 握手失败，请检查网络和代理";
                case WebExceptionStatus.Timeout:
                case WebExceptionStatus.RequestCanceled: return "请求超时，请检查网络与代理";
                case WebExceptionStatus.ConnectFailure: return "连接失败，请核对网络、代理端口和防火墙";
                default: return "网络错误 " + e.Status;
            }
        }

        internal byte[] Get(string url, int limit, int timeout = 8000)
        {
            var req = (HttpWebRequest)WebRequest.Create(url);
            req.Proxy = GetProxy(req.RequestUri);
            req.Timeout = req.ReadWriteTimeout = timeout;
            req.KeepAlive = !direct;
            req.CachePolicy = NoCache;
            req.AllowAutoRedirect = false;
            req.UserAgent = "SteamIconFixer/" + ProductInfo.Version;
            req.AutomaticDecompression = DecompressionMethods.GZip | DecompressionMethods.Deflate;
            try {
                using (new Timer(AbortRequest, req, timeout + 500, Timeout.Infinite))
                using (var response = (HttpWebResponse)req.GetResponse())
                using (var body = response.GetResponseStream())
                using (var data = new MemoryStream(response.ContentLength > 0 && response.ContentLength <= limit ? (int)response.ContentLength : 16384)) {
                    if (response.StatusCode != HttpStatusCode.OK) throw new IOException("HTTP " + (int)response.StatusCode);
                    var b = new byte[16384];
                    int n;
                    while ((n = body.Read(b, 0, b.Length)) != 0) {
                        if (data.Length + n > limit) throw new IOException("响应过大");
                        data.Write(b, 0, n);
                    }
                    return data.ToArray();
                }
            } catch (WebException e) { throw new IOException(Mode() + " · " + Explain(e)); }
        }

        string Query(uint id)
        {
            var j = new JavaScriptSerializer { MaxJsonLength = 8 << 20 };
            object o = j.DeserializeObject(Encoding.UTF8.GetString(Get("https://api.steamcmd.net/v1/info/" + id, 8 << 20)));
            foreach (string part in new[] { "data", id.ToString(), "common", "clienticon" }) {
                var map = o as Dictionary<string, object>;
                if (map == null || !map.TryGetValue(part, out o)) throw new IOException("元数据中没有 clienticon");
            }
            if (!AppInfo.IsKey(o as string)) throw new IOException("第三方返回的图标标识无效");
            return ((string)o).ToLowerInvariant();
        }

        internal static string AppPath(uint id, string key)
        {
            return "/steamcommunity/public/images/apps/" + id + "/" + key + ".ico";
        }

        internal static string Url(string host, uint id, string key)
        {
            return "https://" + host + AppPath(id, key);
        }

        internal byte[] Download(uint id, ref string key)
        {
            bool known = AppInfo.IsKey(key);
            if (!known) key = Query(id);
            var errors = new List<string>(4);
            bool missing = false;
            int start = preferredNode;
            for (int pass = 0; pass <= 1; ++pass) {
                for (int i = 0; i < Nodes.Length; ++i) {
                    int idx = (start + i) % Nodes.Length;
                    try {
                        byte[] data = Get(Url(Nodes[idx], id, key), Files.MaxIcon);
                        if (!Steam.ValidIcon(data)) throw new IOException("返回内容不是有效 ICO");
                        preferredNode = idx;
                        return data;
                    } catch (Exception e) {
                        missing |= e.Message.Contains("404");
                        if (!errors.Contains(e.Message)) errors.Add(e.Message);
                    }
                }
                if (pass != 0 || !known || !missing) break;
                string fresh = Query(id);
                if (fresh == key) break;
                key = fresh;
            }
            throw new IOException(String.Join(" / ", errors));
        }
    }
}
