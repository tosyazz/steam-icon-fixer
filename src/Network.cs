using System;
using System.IO;
using System.Text;
using System.Net;
using System.Web.Script.Serialization;
using System.Collections.Generic;
using System.Threading;

namespace SteamIcons
{
    sealed class Network
    {
        const string Meta = "https://api.steamcmd.net/v1/info/";
        internal const string ProbeKey = "f568912870a4684f9ec76277a1a404dda6bab213";
        internal static readonly string[] Nodes = { "cdn.cloudflare.steamstatic.com", "cdn.fastly.steamstatic.com",
                                                    "cdn.akamai.steamstatic.com", "cdn.steamstatic.com" };
        readonly bool direct;
        readonly string proxy;

        internal Network(bool direct)
        {
            this.direct = direct;
            proxy = Environment.GetEnvironmentVariable("HTTPS_PROXY");
            ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
        }

        internal string Mode { get { return direct ? "忽略代理直连" :
            String.IsNullOrWhiteSpace(proxy) ? "系统代理设置" : "HTTPS_PROXY 环境变量"; } }

        IWebProxy GetProxy(Uri destination)
        {
            if (direct) return null;
            if (String.IsNullOrWhiteSpace(proxy)) return WebRequest.GetSystemWebProxy();
            foreach (string raw in (Environment.GetEnvironmentVariable("NO_PROXY") ?? "").Split(',')) {
                string entry = raw.Trim().TrimStart('.').ToLowerInvariant();
                if (entry == "*" || entry == destination.Host || destination.Host.EndsWith("." + entry)) return null;
            }
            Uri uri;
            if (!Uri.TryCreate(proxy.Contains("://") ? proxy : "http://" + proxy, UriKind.Absolute, out uri)
                || uri.Scheme != "http") throw new IOException("HTTPS_PROXY 无效，支持 HTTP 隧道代理");
            var result = new WebProxy(uri);
            if (uri.UserInfo.Length > 0) {
                string[] credentials = uri.UserInfo.Split(new[]{':'},2);
                result.Credentials = new NetworkCredential(Uri.UnescapeDataString(credentials[0]),
                    credentials.Length < 2 ? "" : Uri.UnescapeDataString(credentials[1]));
            }
            return result;
        }

        static string Explain(WebException e)
        {
            var response = e.Response as HttpWebResponse;
            if (response != null) {
                using (response) return "HTTP " + (int)response.StatusCode + " " + response.StatusDescription;
            }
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
            req.KeepAlive = false;
            req.CachePolicy = new System.Net.Cache.RequestCachePolicy(System.Net.Cache.RequestCacheLevel.NoCacheNoStore);
            req.AllowAutoRedirect = false;
            req.UserAgent = "SteamIconFixer/" + ProductInfo.Version;
            req.AutomaticDecompression = DecompressionMethods.GZip | DecompressionMethods.Deflate;
            try {
                using (var timer = new Timer(_ => req.Abort(), null, timeout + 500, Timeout.Infinite))
                using (var response = (HttpWebResponse)req.GetResponse())
                using (var body = response.GetResponseStream())
                using (var data = new MemoryStream()) {
                    if (response.StatusCode != HttpStatusCode.OK) throw new IOException("HTTP " + (int)response.StatusCode);
                    var b = new byte[16384];
                    int n;
                    while ((n = body.Read(b,0,b.Length)) != 0) {
                        if (data.Length + n > limit) throw new IOException("响应过大");
                        data.Write(b,0,n);
                    }
                    return data.ToArray();
                }
            } catch (WebException e) { throw new IOException(Mode + " · " + Explain(e)); }
        }

        string Query(uint id)
        {
            var j = new JavaScriptSerializer { MaxJsonLength = 8 << 20 };
            object o = j.DeserializeObject(Encoding.UTF8.GetString(Get(Meta + id, 8 << 20)));
            foreach (string part in new[] { "data", id.ToString(), "common", "clienticon" }) {
                var map = o as Dictionary<string, object>;
                if (map == null || !map.TryGetValue(part, out o)) throw new IOException("元数据中没有 clienticon");
            }
            if (!AppInfo.IsKey(o as string)) throw new IOException("第三方返回的图标标识无效");
            return ((string)o).ToLowerInvariant();
        }

        internal static string Url(string host, uint id, string key)
        {
            return "https://" + host + "/steamcommunity/public/images/apps/" + id + "/" + key + ".ico";
        }

        internal byte[] Download(uint id, ref string key)
        {
            bool known = AppInfo.IsKey(key);
            if (!known) key = Query(id);
            var errors = new HashSet<string>();
            bool missing = false;
            for (int pass = 0; pass <= 1; ++pass) {
                foreach (var host in Nodes) {
                    try {
                        byte[] data = Get(Url(host,id,key), Files.MaxIcon);
                        if (!Steam.ValidIcon(data)) throw new IOException("返回内容不是有效 ICO");
                        return data;
                    } catch (Exception e) {
                        missing |= e.Message.Contains("404");
                        errors.Add(e.Message);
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
