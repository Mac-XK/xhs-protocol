"""
小红书本地脱机协议 —— 最终实现

原理（全部经真机验证，2026-11-28）：
  1. 登录态装在 xy-common-params 里（id_token + sid + did + gid + deviceId），长期有效
  2. 签名盾是 shield header，与「完整 headers 集合」绑定，有效期实测 >= 180s
  3. x-mini-s1/s2/sig/nsig/mua/gid 必须全部保留（服务器做组合校验）
  4. 只要 shield 新鲜，纯 Python 可以直接发 GET/POST

数据来源：
  - live_shield.json : mitmproxy addon 实时抓取的完整请求（含全部 headers）
  - profile.json     : 身份凭证（id_token/sid/did/gid/deviceId）

工作流：
  [刷新]  App 在后台自动请求 -> mitmproxy addon 写入 live_shield.json
  [使用]  本模块读取最新的完整 headers，替换 path/query/body 后发出
"""
import json, os, time, ssl, http.client, gzip

HERE = os.path.dirname(os.path.abspath(__file__))
LIVE = os.path.join(HERE, "live_shield.json")

# shield 与这些 header 绑定，必须原样保留
BOUND_HEADERS = [
    "user-agent", "xy-common-params", "xy-platform-info",
    "x-mini-s1", "x-mini-s2", "x-mini-sig", "x-mini-nsig", "x-mini-mua", "x-mini-gid",
    "x-legacy-did", "x-net-core", "xy-direction", "xy-scene", "xy-business-params",
    "accept", "accept-language", "accept-encoding", "referer", "cookie", "mode", "x-raw-ptr",
]

def _load_live():
    if not os.path.exists(LIVE): raise RuntimeError(f"缺少 {LIVE}，请先运行 mitmdump addon")
    d = json.load(open(LIVE, encoding="utf-8"))
    # 只保留带完整 headers 的记录
    return {k: v for k, v in d.items() if v.get("headers")}

def _template(live=None, prefer_host="edith.xiaohongshu.com"):
    """取一条最新的完整记录作为 header 模板"""
    live = live or _load_live()
    cands = [v for v in live.values() if v["host"] == prefer_host] or list(live.values())
    if not cands: raise RuntimeError("没有可用的 header 模板")
    return max(cands, key=lambda v: v["ts"])


def request(method, host, path, params=None, body=None, template=None, timeout=15):
    """
    发请求。**shield 严格绑定 path+query**，因此：
      - 若 live_shield.json 里有该 (method, path) 的记录，直接用它的 headers
      - 否则必须让 App 先请求一次该接口，才能拿到对应 shield
    params 会拼进 path 用于查找匹配的模板。
    """
    from urllib.parse import urlencode
    if params:
        path = path + ("&" if "?" in path else "?") + urlencode(params)
    live = _load_live() if template is None else None
    tpl = template
    if tpl is None:
        key = f"{method.upper()} {path}"
        if key in live:
            tpl = live[key]
        else:
            # 退化为「同 host 且 path 前缀相同」的记录
            cands = [v for k2, v in live.items()
                     if k2.startswith(f"{method.upper()} {path.split('?')[0]}")]
            if not cands:
                raise RuntimeError(f"没有 {method} {path} 的 shield；需要 App 先请求一次该接口")
            tpl = max(cands, key=lambda v: v["ts"])
    hdrs = dict(tpl["headers"])
    data = None
    if body is not None:
        if isinstance(body, dict):
            ct = hdrs.get("content-type","")
            if "x-www-form-urlencoded" in ct:
                data = urlencode(body).encode()
            else:
                data = json.dumps(body, ensure_ascii=False, separators=(",",":")).encode()
                hdrs["content-type"] = "application/json;charset=utf-8"
        else:
            data = body if isinstance(body,(bytes,bytearray)) else str(body).encode()
    ctx = ssl.create_default_context(); ctx.check_hostname=False; ctx.verify_mode=ssl.CERT_NONE
    conn = http.client.HTTPSConnection(host, 443, context=ctx, timeout=timeout)
    conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
    for k, v in hdrs.items():
        if not v or k.lower() in ("host","content-length"): continue
        conn.putheader(k, v)
    if data: conn.putheader("content-length", str(len(data)))
    conn.putheader("host", host)
    conn.endheaders()
    if data: conn.send(data)
    r = conn.getresponse(); raw = r.read()
    if "gzip" in (r.headers.get("Content-Encoding") or ""):
        try: raw = gzip.decompress(raw)
        except Exception: pass
    conn.close()
    return r.status, raw.decode("utf-8","replace"), (time.time() - tpl["ts"])

# ── 按原始记录重放（shield 绑定精确 path+query）──
def replay_prefix(prefix, method="GET"):
    """在 live_shield.json 里找以 prefix 开头的记录并原样重放"""
    from replay import replay as _rp
    live = _load_live()
    for k, v in live.items():
        if k.startswith(f"{method.upper()} {prefix}"):
            st, txt = _rp(v)
            return st, txt, time.time() - v["ts"]
    raise RuntimeError(f"没有 {method} {prefix}* 的 shield；需要 App 先请求一次该接口")

# ── 常用接口（shield 需 App 先请求过一次）──
def me():            return replay_prefix("/api/sns/v3/user/me")
def posted():        return replay_prefix("/api/sns/v4/note/user/posted")
def collections():   return replay_prefix("/api/sns/v1/note/collection/list")
def explore():       return replay_prefix("/api/sns/v5/recommend/user/explore")
def navigator():     return replay_prefix("/api/sns/v1/content/navigator")
def listed():        return [k for k in _load_live().keys()]

if __name__ == "__main__":
    live = _load_live()
    print(f"可用模板: {len(live)} 条")
    tpl = _template()
    print(f"最新模板 age={time.time()-tpl['ts']:.0f}s host={tpl['host']}")
    print()
    for name, fn in (("user/me", me), ("user/posted", posted),
                     ("collection/list", collections), ("recommend/explore", explore)):
        st, txt, age = fn()
        print(f"{'OK ' if st==200 else '   '}{st} age={age:.0f}s {name:18s} {txt[:90]}")
