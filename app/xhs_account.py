"""
小红书 账号模块（登录 / 个人信息 / 资料修改）

依赖 shield 模板：从 mitmproxy 实时抓包得到的完整 headers 集合
  live_shield.json  -> 由 py/mitm_addons/shield_live.py 自动累积

接口（从 discover 9.55 二进制提取）：
  扫码登录:
    POST /api/sns/v1/user/login/mp/get_qrcode     获取二维码
    GET  /api/sns/v1/user/login/qrcode/status     轮询扫码状态
  验证码登录:
    POST /api/sns/v4/user/login/code              手机号+验证码
    POST /api/sns/v1/system_service/shield_sms_check/send_code   发验证码
  账号:
    GET  /api/sns/v3/user/me                      个人信息
    POST /api/sns/v1/user/profile_pre_edit        改昵称/签名
    POST /api/sns/v1/user/upload_head_image       改头像
    GET  /api/sns/v2/user/desc/keywords           签名关键词
"""
import json, os, time, ssl, http.client, gzip
from urllib.parse import urlencode, quote

HERE = os.path.dirname(os.path.abspath(__file__))
LIVE = os.path.join(HERE, "live_shield.json")
SESSION = os.path.join(HERE, "session.json")
EDITH = "edith.xiaohongshu.com"
UA = ("discover/9.55 (iPhone; iOS 16.6.1; Scale/3.00) Resolution/1125*2436 "
      "Version/9.55 Build/9550815 Device/(Apple Inc.;iPhone10,3)")

# ────────────────────────── 底层 ──────────────────────────
def _load_live():
    if not os.path.exists(LIVE):
        raise RuntimeError(f"缺少 {LIVE}；请先运行 mitmdump addon 并在 App 里操作一次")
    d = json.load(open(LIVE, encoding="utf-8"))
    return {k: v for k, v in d.items() if v.get("headers")}

def _tpl_for(method, path, live=None):
    """shield 绑定精确 path+query，按前缀找最匹配的模板"""
    live = live or _load_live()
    exact = live.get(f"{method.upper()} {path}")
    if exact: return exact
    pre = path.split("?")[0]
    cands = [v for k, v in live.items()
             if k.startswith(f"{method.upper()} {pre}") and v["host"] == EDITH]
    if cands: return max(cands, key=lambda v: v["ts"])
    raise RuntimeError(
        f"没有 {method} {pre} 的 shield 模板。\n"
        f"请先在 App 里手动触发一次该操作（这样 mitmproxy 才能抓到对应的 shield），"
        f"然后再运行本脚本。")

def _send(method, host, path, headers, body=None, timeout=20):
    ctx = ssl.create_default_context(); ctx.check_hostname=False; ctx.verify_mode=ssl.CERT_NONE
    conn = http.client.HTTPSConnection(host, 443, context=ctx, timeout=timeout)
    conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
    for k, v in headers.items():
        if not v or k.lower() in ("host", "content-length"): continue
        conn.putheader(k, v)
    data = None
    if body is not None:
        if isinstance(body, dict):
            ct = headers.get("content-type", "")
            if "x-www-form-urlencoded" in ct:
                data = urlencode(body).encode()
            else:
                data = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode()
                headers.setdefault("content-type", "application/json;charset=utf-8")
        else:
            data = body if isinstance(body, (bytes, bytearray)) else str(body).encode()
    if data: conn.putheader("content-length", str(len(data)))
    conn.putheader("host", host)
    conn.endheaders()
    if data: conn.send(data)
    r = conn.getresponse(); raw = r.read()
    if "gzip" in (r.headers.get("Content-Encoding") or ""):
        try: raw = gzip.decompress(raw)
        except Exception: pass
    conn.close()
    return r.status, raw.decode("utf-8", "replace")

# ────────────────────────── 会话 ──────────────────────────
class Account:
    def __init__(self):
        self.session = {}
        if os.path.exists(SESSION):
            try: self.session = json.load(open(SESSION, encoding="utf-8"))
            except Exception: self.session = {}

    def save_session(self):
        json.dump(self.session, open(SESSION, "w"), ensure_ascii=False, indent=1)

    def _headers(self, method, path, extra=None):
        """完全使用 App 抓到的原始 headers（含 x-mini-* 登录态），不做任何覆盖"""
        tpl = _tpl_for(method, path)
        h = dict(tpl["headers"])
        self._tpl_path = tpl.get("path") or path
        if extra: h.update(extra)
        return h, time.time() - tpl["ts"]

    def call(self, method, path, body=None, extra_hdr=None, use_tpl_path=True):
        h, age = self._headers(method, path, extra_hdr)
        actual = self._tpl_path if use_tpl_path else path
        st, txt = _send(method, EDITH, actual, h, body)
        return st, txt, age

    # ─────── 扫码登录 ───────
    def qr_login(self, poll=2, timeout=180):
        """
        扫码登录：
          1) 取二维码
          2) 保存 qr 图 / 链接给用户扫
          3) 轮询状态
          4) 成功后保存 common_params
        """
        print("[1/3] 获取二维码 ...")
        st, txt, age = self.call("POST", "/api/sns/v1/user/login/mp/get_qrcode", body={})
        print(f"  -> {st} {txt[:300]}")
        if st != 200: return False
        try: d = json.loads(txt)
        except Exception: return False
        data = d.get("data") or {}
        qr = data.get("qr_id") or data.get("qrId") or data.get("code") or ""
        url = data.get("url") or data.get("qr_url") or data.get("qrcode") or ""
        print(f"  qr_id = {qr}")
        print(f"  url   = {url}")
        if url:
            print(f"  >>> 用小红书 App 扫描这个链接对应的二维码：{url}")
        self.session["qr_id"] = qr
        self.save_session()

        print("[2/3] 等待扫码 ...")
        t0 = time.time()
        while time.time() - t0 < timeout:
            time.sleep(poll)
            st, txt, age = self.call("GET", f"/api/sns/v1/user/login/qrcode/status?qr_id={quote(qr)}")
            try: dd = json.loads(txt)
            except Exception: continue
            code = dd.get("code", dd.get("result"))
            stat = (dd.get("data") or {}).get("status") or (dd.get("data") or {}).get("code")
            print(f"  [poll] code={code} status={stat} {txt[:120]}")
            if code == 0 and stat in (2, "2", "confirmed", "success"):
                print("[3/3] 登录成功")
                info = dd.get("data") or {}
                if info.get("common_params"):
                    self.session["common_params"] = info["common_params"]
                for k in ("id_token", "sid", "user_id", "red_id"):
                    if info.get(k): self.session[k] = info[k]
                self.save_session()
                return True
        print("  超时")
        return False

    # ─────── 验证码登录 ───────
    def send_sms(self, phone: str, area="86"):
        st, txt, age = self.call("POST", "/api/sns/v1/system_service/shield_sms_check/send_code",
                                 body={"phone": phone, "zone": area})
        print(f"[send_code] {st} {txt[:200]}")
        return st, txt

    def sms_login(self, phone: str, code: str, area="86"):
        st, txt, age = self.call("POST", "/api/sns/v4/user/login/code",
                                 body={"phone": phone, "code": code, "zone": area})
        print(f"[login/code] {st} {txt[:300]}")
        return st, txt

    # ─────── 个人信息 ───────
    def self_info(self):
        st, txt, age = self.call("GET", "/api/sns/v3/user/me")
        if st == 200:
            try:
                d = json.loads(txt).get("data") or {}
                self.session["profile"] = {
                    "user_id": d.get("user_id") or d.get("userid"),
                    "red_id": d.get("red_id"),
                    "nickname": d.get("nickname"),
                    "desc": d.get("desc"),
                    "avatar": d.get("images") or d.get("imageb") or d.get("avatar"),
                    "fans": d.get("fans"), "follows": d.get("follows"),
                }
                self.save_session()
            except Exception: pass
        return st, txt

    # ─────── 资料修改 ───────
    def edit_profile(self, nickname=None, desc=None):
        body = {}
        if nickname is not None: body["nickname"] = nickname
        if desc is not None: body["desc"] = desc
        st, txt, age = self.call("POST", "/api/sns/v1/user/profile_pre_edit", body=body)
        print(f"[profile_pre_edit] {st} {txt[:300]}")
        return st, txt

    def upload_avatar(self, image_path: str):
        """上传头像：先拿上传许可，再传图，再提交"""
        if not os.path.exists(image_path):
            raise FileNotFoundError(image_path)
        blob = open(image_path, "rb").read()
        print(f"[avatar] 本地图片 {len(blob)} 字节")
        st, txt, age = self.call("POST", "/api/sns/v1/user/upload_head_image",
                                 body={"image": blob.hex()})
        print(f"[upload_head_image] {st} {txt[:300]}")
        return st, txt


if __name__ == "__main__":
    import sys
    a = Account()
    cmd = sys.argv[1] if len(sys.argv) > 1 else "info"
    if cmd == "qr":
        a.qr_login()
    elif cmd == "info":
        st, txt = a.self_info()
        print(f"status {st}")
        print(json.dumps(a.session.get("profile") or {}, ensure_ascii=False, indent=1))
        print(txt[:400])
    elif cmd == "edit":
        nick = sys.argv[2] if len(sys.argv) > 2 else None
        desc = sys.argv[3] if len(sys.argv) > 3 else None
        a.edit_profile(nickname=nick, desc=desc)
    elif cmd == "avatar":
        a.upload_avatar(sys.argv[2])
    else:
        print("用法: python3 xhs_account.py [qr|info|edit <nickname> <desc>|avatar <path>]")
