#!/usr/bin/env python3
"""
小红书 头像上传

完整链路（对齐 App 的真实流程）：
  1) POST https://ros-upload.xiaohongshu.com/api/media/v1/upload/permit
       ?biz_name=<BIZ>&scene=<SCENE>&version=1&file_count=1
       Content-Type: multipart/form-data
       -> 返回上传地址 / token / imageId 相关字段
  2) 按 permit 返回的信息把文件 PUT/POST 到对象存储
  3) 拿到 imageId（形如 1040g2jo327tn90iome005pvv5qv2nlsg2cqil80）
  4) POST https://edith.xiaohongshu.com/api/sns/v2/user/info
       {"user_id":..., "key":"image", "value":"<imageId>"}

说明：第 1 步的 biz_name / scene 是 App 运行时决定的，值随版本变化。
   一旦抓到一次真实上传，把这两个值填进 BIZ / SCENE 即可永久复用。
"""
import json, os, ssl, sys, time, mimetypes, uuid, http.client, gzip

HERE = os.path.dirname(os.path.abspath(__file__))
ROS_HOST = "ros-upload.xiaohongshu.com"
PERMIT_PATH = "/api/media/v1/upload/permit"

# ↓↓↓ 抓到真实上传后填这里 ↓↓↓
BIZ = ""      # 例如 "user_head"
SCENE = ""    # 例如 "ios_user_profile_avatar"
# ↑↑↑

def _ctx():
    c = ssl.create_default_context(); c.check_hostname = False
    c.verify_mode = ssl.CERT_NONE
    return c

def _multipart(fields, files):
    bd = "----XHS" + uuid.uuid4().hex
    parts = []
    for k, v in fields.items():
        parts += [f"--{bd}".encode(),
                  f'Content-Disposition: form-data; name="{k}"'.encode(),
                  b"", str(v).encode()]
    for k, (fn, data, ct) in files.items():
        parts += [f"--{bd}".encode(),
                  f'Content-Disposition: form-data; name="{k}"; filename="{fn}"'.encode(),
                  f"Content-Type: {ct}".encode(), b"", data]
    parts.append(f"--{bd}--".encode())
    return b"\r\n".join(parts), bd

def _headers_for(host_path):
    """拿到 shield —— 与 xhs_profile 同一套机制"""
    import xhs_profile as P
    from app_signer import AppSigner
    t = P._tpl(); h = t["headers"]
    cp = h.get("xy-common-params", ""); pi = h.get("xy-platform-info", "")
    sg = AppSigner()
    r = sg.sign("POST", f"https://{ROS_HOST}{host_path}", "",
                {"xy-common-params": cp, "xy-platform-info": pi})
    sh = r.get("shield") if isinstance(r, dict) else None
    return {
        "user-agent": h.get("user-agent", ""),
        "xy-common-params": cp,
        "xy-platform-info": pi,
        "shield": sh or "",
        "accept": "*/*",
        "accept-encoding": "gzip",
    }

def request_permit(biz=None, scene=None, image_path=None):
    from urllib.parse import urlencode
    biz = biz or BIZ; scene = scene or SCENE
    if not biz or not scene:
        raise RuntimeError("BIZ / SCENE 未设置 —— 需要先抓到一次真实上传请求")
    q = urlencode({"biz_name": biz, "scene": scene, "version": "1", "file_count": "1"})
    path = f"{PERMIT_PATH}?{q}"
    files = {}
    if image_path and os.path.exists(image_path):
        data = open(image_path, "rb").read()
        ct = mimetypes.guess_type(image_path)[0] or "image/jpeg"
        files["file"] = (os.path.basename(image_path), data, ct)
    body, bd = _multipart({}, files)
    h = _headers_for(path)
    h["content-type"] = f"multipart/form-data; boundary={bd}"
    conn = http.client.HTTPSConnection(ROS_HOST, 443, context=_ctx(), timeout=30)
    conn.putrequest("POST", path, skip_host=True, skip_accept_encoding=True)
    for k, v in h.items():
        if not v or k.lower() in ("host", "content-length"):
            continue
        conn.putheader(k, v)
    conn.putheader("content-length", str(len(body)))
    conn.putheader("host", ROS_HOST)
    conn.endheaders(); conn.send(body)
    resp = conn.getresponse(); raw = resp.read()
    if "gzip" in (resp.headers.get("Content-Encoding") or ""):
        try: raw = gzip.decompress(raw)
        except Exception: pass
    conn.close()
    return resp.status, raw.decode("utf-8", "replace")

def set_avatar_field(image_id):
    import xhs_profile as P
    return P.set_field("image", image_id)

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__); sys.exit(1)
    st, txt = request_permit(image_path=sys.argv[1])
    print(f"[permit] {st} {txt[:400]}")
