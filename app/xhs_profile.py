#!/usr/bin/env python3
"""
小红书 个人资料修改

用法：
    python3 py/xhs_profile.py show
    python3 py/xhs_profile.py nickname 新昵称
    python3 py/xhs_profile.py desc 新简介
    python3 py/xhs_profile.py avatar 图片路径

原理（已实测通过）：
    header 只需 4 件：user-agent / xy-common-params / xy-platform-info / shield
    shield 由 App 的 +[XYSSHandle reqAuthorityWithHeaders:request:bodyData:] 生成
    body 格式：{"user_id": ..., "key": "<字段>", "value": "<值>"}
    接口：POST https://edith.xiaohongshu.com/api/sns/v2/user/info
"""
import json, os, sys, ssl, http.client, gzip, time

HERE = os.path.dirname(os.path.abspath(__file__))
LIVE = os.path.join(HERE, "live_shield.json")
HOST = "edith.xiaohongshu.com"
INFO_PATH = "/api/sns/v2/user/info"
ME_PATH = "/api/sns/v3/user/me"


def _tpl():
    live = json.load(open(LIVE, encoding="utf-8"))
    cands = [v for v in live.values()
             if v.get("host") == HOST and v.get("headers")]
    if not cands:
        sys.exit("没有可用的 header 模板（需 App 先发一次请求）")
    return max(cands, key=lambda v: v["ts"])


def _ctx_headers(shield):
    t = _tpl()
    h = t["headers"]
    return {
        "user-agent": h.get("user-agent", ""),
        "xy-common-params": h.get("xy-common-params", ""),
        "xy-platform-info": h.get("xy-platform-info", ""),
        "shield": shield,
        "accept": "*/*",
        "accept-encoding": "gzip",
    }, t


def _send(method, path, body_str=None, extra=None):
    from app_signer import AppSigner
    t = _tpl()
    h = t["headers"]
    cp = h.get("xy-common-params", "")
    pi = h.get("xy-platform-info", "")
    url = f"https://{HOST}{path}"
    sg = AppSigner()
    r = sg.sign(method, url, body_str or "", {"xy-common-params": cp, "xy-platform-info": pi})
    shield = r.get("shield") if isinstance(r, dict) else None
    if not shield:
        raise RuntimeError("签名失败（App 未运行？）")
    hdrs, _ = _ctx_headers(shield)
    if extra:
        hdrs.update(extra)
    ctx = ssl.create_default_context(); ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    conn = http.client.HTTPSConnection(HOST, 443, context=ctx, timeout=20)
    conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
    for k, v in hdrs.items():
        if not v or k.lower() in ("host", "content-length"):
            continue
        conn.putheader(k, v)
    data = body_str.encode() if body_str else None
    if data is not None:
        conn.putheader("content-length", str(len(data)))
    conn.putheader("host", HOST)
    conn.endheaders()
    if data is not None:
        conn.send(data)
    resp = conn.getresponse(); raw = resp.read()
    if "gzip" in (resp.headers.get("Content-Encoding") or ""):
        try:
            raw = gzip.decompress(raw)
        except Exception:
            pass
    conn.close()
    return resp.status, raw.decode("utf-8", "replace")


def _me():
    st, txt = _send("GET", ME_PATH)
    try:
        return json.loads(txt).get("data") or {}
    except Exception:
        return {}


def show():
    d = _me()
    print(f"  userid   = {d.get('user_id') or d.get('userid')}")
    print(f"  red_id   = {d.get('red_id')}")
    print(f"  nickname = {d.get('nickname')!r}")
    print(f"  desc     = {d.get('desc')!r}")
    print(f"  gender   = {d.get('gender')}")
    print(f"  avatar   = {d.get('images')}")
    print(f"  fans/follows/liked = {d.get('fans')}/{d.get('follows')}/{d.get('liked')}")


def set_field(key, value):
    d = _me()
    uid = d.get("user_id") or d.get("userid")
    if not uid:
        raise RuntimeError("取不到 user_id，先确认登录态")
    body = json.dumps({"user_id": uid, "key": key, "value": value},
                      ensure_ascii=False, separators=(",", ":"))
    st, txt = _send("POST", INFO_PATH, body,
                    extra={"content-type": "application/json;charset=utf-8"})
    print(f"[{key}] -> {st} {txt[:300]}")
    return st, txt


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "show"
    if cmd == "show":
        show()
    elif cmd == "nickname":
        set_field("nickname", sys.argv[2])
        print(); show()
    elif cmd == "desc":
        set_field("desc", sys.argv[2])
        print(); show()
    elif cmd == "avatar":
        set_field("image", sys.argv[2])
        print(); show()
    else:
        print(__doc__)
