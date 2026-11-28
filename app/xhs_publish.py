#!/usr/bin/env python3
"""
小红书 发图文笔记

用法：
    python3 py/xhs_publish.py <图片路径> "标题" "正文"

完整链路（真机抓包实测，2026-11-28 发布成功 note_id=6b0a8198000000002b004e07）：

  1) 申请上传许可
     GET /api/media/v1/upload/capa/permit?bid=0&biz_name=&file_count=14
         &scene=notes_pre_post&version=1
     -> data.uploadTempPermits[0].fileIds[]   预分配的 fileId 列表

  2) 上传图片
     PUT https://ros-upload-ali.xiaohongshu.com/{fileId}
     Content-Type: application/octet-stream
     直接 PUT 原始二进制（无需额外签名头）

  3) 发布
     POST /api/sns/v2/note   application/json
     body = {image_info:{images:[...]}, common:{title,desc,note_id,type,...}}
     note_id 客户端生成：{userid}_{毫秒后9位}_{UUID}
"""
import json, os, sys, time, uuid, ssl, http.client, gzip, hashlib
from urllib.parse import urlencode

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
EDITH = "edith.xiaohongshu.com"
TPL = os.path.join(HERE, "note_publish_template.json")


def _ctx():
    c = ssl.create_default_context(); c.check_hostname = False
    c.verify_mode = ssl.CERT_NONE
    return c


def _shield_headers(method, host, path, body_str):
    import xhs_profile as P
    from app_signer import AppSigner
    t = P._tpl(); h = t["headers"]
    cp = h.get("xy-common-params", ""); pi = h.get("xy-platform-info", "")
    sg = AppSigner()
    r = sg.sign(method, f"https://{host}{path}", body_str,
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


def _send(method, host, path, headers, body_bytes=None, timeout=60):
    ctx = _ctx()
    conn = http.client.HTTPSConnection(host, 443, context=ctx, timeout=timeout)
    conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
    for k, v in headers.items():
        if not v or k.lower() in ("host", "content-length"):
            continue
        conn.putheader(k, v)
    if body_bytes is not None:
        conn.putheader("content-length", str(len(body_bytes)))
    conn.putheader("host", host)
    conn.endheaders()
    if body_bytes is not None:
        conn.send(body_bytes)
    resp = conn.getresponse(); raw = resp.read()
    if "gzip" in (resp.headers.get("Content-Encoding") or ""):
        try: raw = gzip.decompress(raw)
        except Exception: pass
    conn.close()
    return resp.status, raw.decode("utf-8", "replace")


def my_uid():
    import xhs_profile as P
    d = P._me()
    return d.get("user_id") or d.get("userid")


def apply_permit(count=1):
    """申请上传许可，返回 (uploadAddr, fileIds[])"""
    path = "/api/media/v1/upload/capa/permit?" + urlencode({
        "bid": "0", "biz_name": "", "file_count": str(count),
        "scene": "notes_pre_post", "version": "1"})
    h = _shield_headers("GET", EDITH, path, "")
    st, txt = _send("GET", EDITH, path, h)
    try:
        d = json.loads(txt)
        permits = ((d.get("data") or {}).get("uploadTempPermits") or [])
        if not permits:
            raise RuntimeError(f"permit 为空: {txt[:300]}")
        p = permits[0]
        addr = p.get("uploadAddr") or "ros-upload-ali.xiaohongshu.com"
        ids = p.get("fileIds") or []
        return st, addr, ids, p
    except Exception as e:
        raise RuntimeError(f"permit 解析失败: {st} {txt[:300]}")


def upload_file(upload_addr, file_id, data: bytes, token: str):
    """
    PUT 二进制到上传地址。
    只需 x-cos-security-token（permit 返回的 token），不需要 authorization 签名头。
    """
    h = {
        "x-cos-security-token": token,
        "content-type": "application/octet-stream",
        "accept": "*/*",
    }
    return _send("PUT", upload_addr, "/" + file_id, h, data, timeout=180)


def _note_id(uid):
    """客户端生成 note_id: {userid}_{9位}_{UUID大写}"""
    ts = str(int(time.time() * 1000))[-9:]
    return f"{uid}_{ts}_{str(uuid.uuid4()).upper()}"


def build_body(uid, file_id, title, desc, width=640, height=640, md5="", size=0):
    """按真机模板构造发布 body"""
    try:
        tpl = json.load(open(TPL, encoding="utf-8"))
    except Exception:
        tpl = {}

    img = {
        "metadata": {"cg_compiled": 0, "source": 1, "client_clipped": 0,
                     "border": {"value": "#FFFFFF", "is_intelligence": "0",
                                "ratio_type": "original",
                                "transform": {"center_x": 0.5, "center_y": 0.5,
                                              "rotation": 0, "scale": 1}}},
        "original_metadata": {"width": width, "height": height},
        "master_cloud_id": "",
        "extra_info_json": json.dumps({
            "md5": md5,
            "metaData": {"quality_info": {"upload_directly": "1", "reason": ""},
                         "createTime": str(int(time.time())),
                         "latitude": "0", "longitude": "0",
                         "shooting_time": str(int(time.time() * 1000)),
                         "live_shooting": 0},
            "image_metadata": {"vote_img": 0, "asset_type": "jpeg"}},
            ensure_ascii=False, separators=(",", ":")),
        "bucket": "unknown", "height": height, "uplaod_region": "unknown",
        "upload_channel": "ros", "width": width, "file_id": file_id,
    }

    common = {
        "post_loc": {"poi_id": "no"},
        "title": title,
        "privacy_info": {"type": 0, "op_type": 2},
        "capa_trace_info": {
            "templateJson": json.dumps(
                {"postSessionId": f"{uid}_{int(time.time())}_{str(uuid.uuid4()).upper()}"},
                ensure_ascii=False),
            "contextJson": json.dumps({"post_tool_type": 0}, ensure_ascii=False),
        },
        "type": "normal",
        "desc": desc,
        "source": json.dumps({"type": "home",
                              "extraInfo": {"subType": "home_feed", "track_id": "bar"}},
                             ensure_ascii=False, separators=(",", ":")),
        "post_locs": [],
        "goods_info": {},
        "business_binds": json.dumps({
            "optionRelationList": [
                {"relationList": [{"bizType": "SAVE_WATERMARK", "bizId": uid,
                                   "extraInfo": json.dumps({"switch": 1}, separators=(",", ":"))}],
                 "type": "SAVE_WATERMARK"},
                {"type": "COMMERCIAL", "relationList": []}]},
            ensure_ascii=False, separators=(",", ":")),
        "note_id": _note_id(uid),
    }
    return {"image_info": {"images": [img]}, "common": common}


def publish(image_path, title, desc):
    data = open(image_path, "rb").read()
    md5 = hashlib.md5(data).hexdigest()
    print(f"[1/3] 图片 {len(data)} 字节 md5={md5}")

    st, addr, ids, permit = apply_permit(1)
    if not ids:
        raise RuntimeError("没拿到 fileId")
    file_id = ids[0]
    print(f"[1/3] permit ok  uploadAddr={addr}")
    print(f"      file_id={file_id}")

    token = permit.get("token", "")
    st, txt = upload_file(addr, file_id, data, token)
    print(f"[2/3] 上传 -> {st} {txt[:140]}")
    if st != 200 and "already exists" not in txt:
        raise RuntimeError(f"上传失败: {st} {txt[:200]}")

    uid = my_uid()
    body = build_body(uid, file_id, title, desc, md5=md5, size=len(data))
    bs = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
    h = _shield_headers("POST", EDITH, "/api/sns/v2/note", bs)
    h["content-type"] = "application/json;charset=utf-8"
    st, txt = _send("POST", EDITH, "/api/sns/v2/note", h, bs.encode())
    print(f"[3/3] 发布 -> {st}")
    print(txt[:600])
    return st, txt


if __name__ == "__main__":
    if len(sys.argv) < 4:
        print(__doc__); sys.exit(1)
    publish(sys.argv[1], sys.argv[2], sys.argv[3])
