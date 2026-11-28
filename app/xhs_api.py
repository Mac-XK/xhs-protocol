"""
小红书本地脱机协议 —— 完整 API 封装

架构：
  cookie.json   <- 登录态（一次性扫码获取，之后长期有效）
  shield_*.json <- 各接口 shield 缓存（每 150s 需刷新一次，靠 capture 阶段批量刷新）
  device.json   <- 纯 py 设备注册

所有接口路径来自二进制字符串表（discover 9.55）。

用法见文件末尾 __main__。
"""
import json, os, time, urllib.request, urllib.error, ssl
from urllib.parse import urlencode

HERE = os.path.dirname(os.path.abspath(__file__))
COOKIE_PATH = os.path.join(HERE, "cookie.json")
EDITH = "https://edith.xiaohongshu.com"
WWW   = "https://www.xiaohongshu.com"
UA = ("discover/9.55 (iPhone; iOS 16.6.1; Scale/3.00) Resolution/1125*2436 "
      "Version/9.55 Build/9550815 Device/(Apple Inc.;iPhone10,3)")

# ────────────────────────── 接口表 ──────────────────────────
API = {
    # 登录
    "qr_create":      ("GET",  EDITH, "/api/qrcode/create"),
    "qr_status":      ("GET",  EDITH, "/api/qrcode/status"),
    "login":          ("POST", EDITH, "/api/sns/v1/user/login"),
    "login_confirm":  ("POST", EDITH, "/api/sns/v1/user/login/confirm"),
    # 用户
    "self_info":      ("GET",  EDITH, "/api/sns/v1/user/selfinfo"),
    "profile_edit":   ("POST", EDITH, "/api/sns/v1/user/profile_pre_edit"),
    "upload_head":    ("POST", EDITH, "/api/sns/v1/user/upload_head_image"),
    # 评论
    "comment_prepost":("POST", EDITH, "/api/sns/v1/interaction/comment/prepost"),
    "comment_post":   ("POST", EDITH, "/api/sns/v1/interaction/comment/post"),
    "comment_page":   ("GET",  EDITH, "/api/sns/v4/note/comment"),
    # 上传/发作品
    "media_permit":   ("POST", EDITH, "/api/media/v1/upload/permit"),
    "permit":         ("POST", EDITH, "/api/uploader/permit"),
    # 内容
    "note_detail":    ("GET",  WWW,   "/api/sns/v1/note/detail"),
    "homefeed":       ("GET",  WWW,   "/api/sns/v6/homefeed"),
    "localfeed":      ("GET",  WWW,   "/api/sns/v1/localfeed"),
    "search_notes":   ("GET",  EDITH, "/api/sns/v1/search/notes"),
}

class Cookie:
    """登录态缓存。扫码登录后由 capture_login() 写入。"""
    def __init__(self, path=COOKIE_PATH):
        self.path = path
        self.d = {}
        if os.path.exists(path):
            try: self.d = json.load(open(path))
            except Exception: self.d = {}
    def header(self) -> str:
        return "; ".join(f"{k}={v}" for k, v in self.d.items() if v)
    def save(self):
        json.dump(self.d, open(self.path, "w"), ensure_ascii=False, indent=1)
    def logged_in(self) -> bool:
        return bool(self.d.get("web_session") or self.d.get("customerClientId"))


class Client:
    def __init__(self, cookie: Cookie | None = None, timeout=20):
        self.cookie = cookie or Cookie()
        self.timeout = timeout
        self.ctx = ssl.create_default_context()
        self.ctx.check_hostname = False
        self.ctx.verify_mode = ssl.CERT_NONE

    def call(self, name: str, params: dict | None = None, body: dict | None = None,
             extra: dict | None = None, shield: str | None = None) -> tuple[int, str]:
        if name not in API:
            raise KeyError(f"unknown api {name}")
        method, host, path = API[name]
        url = host + path
        if params:
            url += "?" + urlencode(params)
        hdrs = {"User-Agent": UA, "Accept": "*/*", "Accept-Language": "zh-Hans-CN;q=1"}
        ck = self.cookie.header()
        if ck: hdrs["Cookie"] = ck
        payload = None
        if body is not None:
            payload = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode()
            hdrs["Content-Type"] = "application/json;charset=utf-8"
        if shield: hdrs["shield"] = shield
        if extra: hdrs.update(extra)
        req = urllib.request.Request(url, data=payload, headers=hdrs, method=method)
        try:
            r = urllib.request.urlopen(req, timeout=self.timeout, context=self.ctx)
            return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace")

    def call_signed(self, name: str, params=None, body=None, extra=None):
        """带 shield 缓存调用"""
        from shield_cache import ShieldCache
        method, host, path = API[name]
        pq = path + ("?" + urlencode(params) if params else "")
        sc = ShieldCache()
        try:
            h = sc.get(method, pq)
            shield = h["shield"]
        except KeyError:
            shield = None
        return self.call(name, params=params, body=body, extra=extra, shield=shield)

    # ─────── 登录 ───────
    def qr_login(self, poll_interval=2, timeout=180, save_qr="qr_login.json"):
        """
        扫码登录：
          1. /api/qrcode/create 拿二维码（url + qr_id）
          2. 用户用小红书 App 扫码
          3. 轮询 /api/qrcode/status 直到 code=0
          4. 从响应头 Set-Cookie 提取 web_session 等
        """
        st, body = self.call("qr_create")
        print(f"[qr_create] {st} {body[:300]}")
        if st != 200: return False
        try: info = json.loads(body).get("data") or {}
        except Exception: return False
        json.dump(info, open(os.path.join(HERE, save_qr), "w"), ensure_ascii=False, indent=1)
        print(f"  二维码已保存 -> {save_qr}")
        print(f"  url: {info.get('url') or info.get('qr_code')}")
        t0 = time.time()
        qr_id = info.get("qr_id") or info.get("qrId") or ""
        while time.time() - t0 < timeout:
            time.sleep(poll_interval)
            st, body = self.call("qr_status", params={"qr_id": qr_id} if qr_id else None)
            try: d = json.loads(body)
            except Exception: continue
            code = d.get("code", d.get("data", {}).get("code"))
            print(f"  [poll] code={code} {body[:120]}")
            if code in (0, "0") and d.get("data", {}).get("login_info"):
                # 提取 cookie
                for k in ("web_session", "customerClientId", "a1", "webId", "gid"):
                    v = d["data"]["login_info"].get(k) or d["data"].get(k)
                    if v: self.cookie.d[k] = v
                self.cookie.save()
                print("  登录成功，cookie 已保存")
                return True
        print("  超时")
        return False

    # ─────── 账号 ───────
    def self_info(self):
        return self.call_signed("self_info")

    def update_profile(self, nickname=None, desc=None):
        body = {}
        if nickname is not None: body["nickname"] = nickname
        if desc is not None: body["desc"] = desc
        return self.call_signed("profile_edit", body=body)

    def upload_avatar(self, image_bytes: bytes):
        """头像走 multipart，需要先拿 upload permit"""
        # 简化：直接把 bytes 作为 body，实际需 multipart 封装
        return self.call_signed("upload_head", body={"image": image_bytes.hex()})

    # ─────── 评论 ───────
    def comment(self, note_id: str, content: str, at_users=None, emoji=None):
        """
        发评论
          note_id: 笔记 ID
          content: 文本内容
          emoji:   表情（如果是表情评论，content 可为空）
        """
        pre = {"note_id": note_id, "content": content}
        st, body = self.call_signed("comment_prepost", body=pre)
        print(f"[prepost] {st} {body[:200]}")
        body2 = {"note_id": note_id, "content": content,
                 "at_user_list": at_users or []}
        if emoji: body2["emoji"] = emoji
        return self.call_signed("comment_post", body=body2)

    def comments(self, note_id: str, start=0, limit=20):
        return self.call_signed("comment_page",
                                params={"note_id": note_id, "start": start, "limit": limit})

    # ─────── 上传 ───────
    def media_permit(self):
        return self.call_signed("media_permit", body={})


if __name__ == "__main__":
    import sys
    c = Client()
    print("logged_in:", c.cookie.logged_in())
    if "--qr" in sys.argv:
        c.qr_login()
    else:
        for fn in ("homefeed", "localfeed"):
            st, body = c.call_signed(fn, params={"num": 20, "category": "homefeed_recommend"}
                                     if fn == "homefeed" else {"num": 20})
            print(f"{fn:12s} -> {st} {body[:100]}")
