"""
小红书 iOS 9.55 脱机客户端（纯 Python 协议层）

- 协议层：域名 / UA / header 顺序 / 待签数据拼接，全部纯 py，已逆向确认
- shield：由 `build_sign_input` 构造待签数据，再由 signer 产出
  · signer=None          -> 不带签名（仅公开接口可用，实测 200）
  · signer=obtain_shield -> 通过 App 取签名（工程可用，非纯 py）

实测边界（Round 36 端到端验证）：
  GET  www.xiaohongshu.com/api/sns/v1/system_service/config  -> 200 code=0（无需签名）
  GET  www.xiaohongshu.com/api/sns/v6/homefeed?num=20&category=homefeed_recommend
       + shield -> 200 {"msg":"登录已过期","result":-100}   <- 签名通过，只差登录态
  POST edith.../api/sns/web/v1/homefeed -> 406（Web 接口走 Kong，需 x-s/x-t，不是 shield）
"""
import json
import hashlib
import urllib.request
import urllib.error
import ssl
from urllib.parse import urlsplit, urlencode

# 两个域名分工（Round 36-37 实测）：
#   EDITH_HOST: /api/sns/v1/system_service/config 等公开接口（无签名可访问）
#   WWW_HOST  : /api/sns/v6/homefeed 等业务接口（需 shield 签名）
EDITH_HOST = "https://edith.xiaohongshu.com"
WWW_HOST   = "https://www.xiaohongshu.com"
BASE = WWW_HOST
UA = ("discover/9.55 (iPhone; iOS 16.6.1; Scale/3.00) Resolution/1125*2436 "
      "Version/9.55 Build/9550815 Device/(Apple Inc.;iPhone10,3)")


def build_sign_input(url: str, headers: dict, body: bytes = b"") -> bytes | None:
    """复刻 sub_100C03AA0。返回 None 表示长度不足 17，不签名。"""
    u = urlsplit(url)
    buf = bytearray(u.path.encode())
    if u.query:
        buf += u.query.encode()
    for k in sorted(k for k in headers if k[:1] in ("x", "X")):
        v = headers[k]
        if isinstance(v, str) and v:
            buf += v.encode()
    if body:
        buf += body
    return bytes(buf) if len(buf) >= 17 else None


def sha1_hex(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()


class XHSClient:
    def __init__(self, signer=None, cookie: str | None = None, timeout: int = 15):
        self.signer = signer
        self.timeout = timeout
        self.ctx = ssl.create_default_context()
        self.ctx.check_hostname = False
        self.ctx.verify_mode = ssl.CERT_NONE
        self.base_headers = {
            "User-Agent": UA,
            "Accept": "*/*",
            "Accept-Language": "zh-Hans-CN;q=1",
            
        }
        if cookie:
            self.base_headers["Cookie"] = cookie

    def _call(self, method: str, path: str, params: dict | None = None,
              body: dict | None = None, extra: dict | None = None, host: str | None = None):
        url = (host or BASE) + path
        if params:
            url += "?" + urlencode(params)

        payload = None
        hdrs = dict(self.base_headers)
        if body is not None:
            payload = json.dumps(body, separators=(",", ":")).encode()
            hdrs["Content-Type"] = "application/json;charset=utf-8"
        if extra:
            hdrs.update(extra)

        if self.signer is not None:
            signed = self.signer(method, url, payload)
            if isinstance(signed, dict):
                hdrs.update({k: v for k, v in signed.items() if isinstance(v, str)})

        req = urllib.request.Request(url, data=payload, headers=hdrs, method=method)
        try:
            r = urllib.request.urlopen(req, timeout=self.timeout, context=self.ctx)
            return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace")


if __name__ == "__main__":
    import sys, os
    signer = None
    if "--sign" in sys.argv:
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            from app_signer import AppSigner
            signer = AppSigner().sign
            print("[signer] App 在线，已接入 shield 签名字典")
        except Exception as e:
            print("[signer] 不可用:", e)
    c = XHSClient(signer=signer)
    print("config ->", c._call("GET", "/api/sns/v1/system_service/config", host=EDITH_HOST)[0])
    print("feed   ->", c._call("GET", "/api/sns/v6/homefeed",
                               params={"num": 20, "category": "homefeed_recommend"})[0])
