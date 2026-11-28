#!/usr/bin/env python3
"""
小红书 扫码登录

用法：
    python3 py/qrlogin.py

流程：
    1. POST /api/qrcode/create                生成二维码
    2. 保存 qr_login.png 并自动打开
    3. POST /api/qrcode/status?qr_id&code&rule_id=0   轮询
         code_status: 0=未扫  1=已扫待确认  2=登录成功
    4. 落盘凭证到 session.json

前提：App 在运行（提供 shield 模板）
"""
import json, os, sys, time, ssl, http.client, gzip
from urllib.parse import urlencode

HERE = os.path.dirname(os.path.abspath(__file__))
LIVE = os.path.join(HERE, "live_shield.json")
PNG = os.path.join(HERE, "qr_login.png")
SESSION = os.path.join(HERE, "session.json")
HOST = "edith.xiaohongshu.com"


def _headers():
    if not os.path.exists(LIVE):
        sys.exit("缺少 live_shield.json —— 需要 App 先发出一次请求（mitmproxy 在抓）")
    live = json.load(open(LIVE, encoding="utf-8"))
    cands = [v for v in live.values()
             if v.get("host") == HOST and v.get("headers")]
    if not cands:
        sys.exit("没有可用的 shield 模板")
    tpl = max(cands, key=lambda v: v["ts"])
    age = time.time() - tpl["ts"]
    if age > 140:
        print(f"⚠ shield 模板已 {age:.0f}s，可能过期（实测有效期约 150s）")
        print("  若失败，请在 App 里随便划一下再重跑")
    return dict(tpl["headers"])


def _post(path, body=None, hdrs=None):
    h = hdrs or _headers()
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    conn = http.client.HTTPSConnection(HOST, 443, context=ctx, timeout=15)
    conn.putrequest("POST", path, skip_host=True, skip_accept_encoding=True)
    for k, v in h.items():
        if not v or k.lower() in ("host", "content-length"):
            continue
        conn.putheader(k, v)
    data = None
    if body is not None:
        data = json.dumps(body, separators=(",", ":")).encode()
        conn.putheader("content-type", "application/json;charset=utf-8")
    if data is not None:
        conn.putheader("content-length", str(len(data)))
    conn.putheader("host", HOST)
    conn.endheaders()
    if data is not None:
        conn.send(data)
    r = conn.getresponse()
    raw = r.read()
    if "gzip" in (r.headers.get("Content-Encoding") or ""):
        try:
            raw = gzip.decompress(raw)
        except Exception:
            pass
    conn.close()
    return r.status, raw.decode("utf-8", "replace")


def create():
    st, txt = _post("/api/qrcode/create", {})
    try:
        d = json.loads(txt)
    except Exception:
        sys.exit(f"create 返回非 JSON: {st} {txt[:200]}")
    resp = d.get("response") or {}
    if not resp.get("qr_id"):
        sys.exit(f"create 失败: {st} {txt[:300]}")
    return resp


def make_png(url):
    try:
        import qrcode
    except ImportError:
        os.system(f"{sys.executable} -m pip install --break-system-packages -q qrcode pillow")
        import qrcode
    qrcode.make(url).save(PNG)
    return PNG


def poll(qr_id, code, rule_id=0, hdrs=None):
    q = urlencode({"qr_id": qr_id, "code": code, "rule_id": rule_id})
    st, txt = _post(f"/api/qrcode/status?{q}", hdrs=hdrs)
    try:
        d = json.loads(txt)
    except Exception:
        return None, txt
    return (d.get("response") or {}).get("code_status"), txt


def main():
    print("=" * 60, flush=True)
    print("[1/4] 读取签名头（App 提供 shield 模板）", flush=True)
    h = _headers()
    print(f"      OK，{len(h)} 个 header", flush=True)

    print("[2/4] 向小红书申请二维码", flush=True)
    info = create()
    print(f"      qr_id = {info['qr_id']}", flush=True)

    print("[3/4] 生成二维码图片", flush=True)
    png = make_png(info["url"])
    print(f"      已保存: {png}", flush=True)
    try:
        import subprocess
        subprocess.Popen(["open", png])
        print("      已自动打开图片", flush=True)
    except Exception:
        print("      （自动打开失败，请手动打开上面的文件）", flush=True)

    print("[4/4] 等待扫码（最多 180 秒）", flush=True)
    print("-" * 60, flush=True)
    t0 = time.time()
    last = None
    while time.time() - t0 < 180:
        time.sleep(2)
        cs, txt = poll(info["qr_id"], info["code"], hdrs=h)
        if cs != last:
            label = {0: "未扫码", 1: "已扫码，请在手机上点「确认登录」", 2: "登录成功",
                     -1: "二维码失效", 3: "二维码失效"}.get(cs, f"未知({cs})")
            print(f"  [{int(time.time()-t0):3d}s] code_status={cs}  {label}", flush=True)
            last = cs
        if cs == 2:
            lr = (json.loads(txt).get("response") or {}).get("loginResult") or {}
            sess = dict(lr)
            sess["login_ts"] = time.time()
            sess["login_method"] = "qrcode"
            json.dump(sess, open(SESSION, "w"), ensure_ascii=False, indent=1)
            print("-" * 60, flush=True)
            print("=== 登录凭证 ===", flush=True)
            for k in ("userid", "red_id", "nickname", "desc",
                      "user_token", "session", "device_password"):
                if k in lr:
                    print(f"  {k:16s} = {lr[k]}", flush=True)
            print(f"\n已保存 -> {SESSION}", flush=True)
            return 0
        if cs in (3, -1):
            print("二维码失效或已被拒绝", flush=True)
            return 1
    print("超时（180s）", flush=True)
    return 1


if __name__ == "__main__":
    sys.exit(main())
