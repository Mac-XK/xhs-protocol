#!/usr/bin/env python3
"""
小红书 评论（文本 / 表情）

用法：
    python3 py/xhs_comment.py feed                       # 拿首页笔记列表
    python3 py/xhs_comment.py list <note_id>             # 看评论
    python3 py/xhs_comment.py emojis                     # 列出可用评论表情
    python3 py/xhs_comment.py text <note_id> "内容"        # 发文本评论
    python3 py/xhs_comment.py emoji <note_id> <file_id>  # 发表情评论

接口（从 discover 9.55 提取 + 实测）：
    GET  /api/sns/v6/homefeed?num=&oid=&category=         拿 note_id（oid = 自己 userid）
    POST /api/sns/v1/interaction/comment/prepost          预校验（不真发）
    POST /api/sns/v1/interaction/comment/post             真发
    GET  /api/im/smiles/hot                               表情库（biz_to_file_id.comment = 80 个）
    GET  /api/sns/v4/note/comment?note_id=                评论列表

body 格式（实测）：
    文本：{"note_id": "...", "content": "你好"}
    表情：{"note_id": "...", "content": "", "emoji": "<file_id>"}
          -> prepost 返回 comment_content_type = "image"
"""
import json, os, sys, time, ssl, http.client, gzip, uuid
from urllib.parse import urlencode

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
EDITH = "edith.xiaohongshu.com"
WWW = "www.xiaohongshu.com"


def _headers(method, host, path, body_str):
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


def call(method, host, path, body=None):
    bs = json.dumps(body, ensure_ascii=False, separators=(",", ":")) if body is not None else ""
    h = _headers(method, host, path, bs)
    data = bs.encode() if bs else None
    if data is not None:
        h["content-type"] = "application/json;charset=utf-8"
    ctx = ssl.create_default_context(); ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    conn = http.client.HTTPSConnection(host, 443, context=ctx, timeout=20)
    conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
    for k, v in h.items():
        if not v or k.lower() in ("host", "content-length"):
            continue
        conn.putheader(k, v)
    if data is not None:
        conn.putheader("content-length", str(len(data)))
    conn.putheader("host", host)
    conn.endheaders()
    if data is not None:
        conn.send(data)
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


def feed(num=20):
    uid = my_uid()
    st, txt = call("GET", EDITH,
                   "/api/sns/v6/homefeed?" + urlencode({
                       "num": num, "oid": uid, "category": "homefeed_recommend"}))
    out = []
    try:
        for it in (json.loads(txt).get("data") or []):
            nid = it.get("id") or it.get("note_id")
            if nid:
                out.append({
                    "note_id": nid,
                    "title": (it.get("display_title") or it.get("title") or it.get("name") or "")[:36],
                    "user": (it.get("user") or {}).get("nickname", ""),
                    "likes": it.get("likes"),
                    "xsec_token": it.get("xsec_token", ""),
                })
    except Exception:
        pass
    return st, out, txt


def emojis():
    st, txt = call("GET", EDITH, "/api/im/smiles/hot")
    try:
        d = json.loads(txt).get("data") or {}
        ids = (d.get("biz_to_file_id") or {}).get("comment") or []
        models = d.get("file_id_to_model") or {}
        return st, [{"file_id": i,
                     "url": (models.get(i) or {}).get("file_name", ""),
                     "w": (models.get(i) or {}).get("width"),
                     "h": (models.get(i) or {}).get("height")} for i in ids]
    except Exception:
        return st, []


def comments(note_id, start=0, limit=20):
    return call("GET", EDITH, "/api/sns/v4/note/comment?" + urlencode({
        "note_id": note_id, "start": start, "limit": limit}))


def _form_post(path, form: dict):
    """form-urlencoded 方式 POST（v4/note/comment 用这个）"""
    body = urlencode(form)
    h = _headers("POST", EDITH, path, body)
    h["content-type"] = "application/x-www-form-urlencoded"
    data = body.encode()
    ctx = ssl.create_default_context(); ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    conn = http.client.HTTPSConnection(EDITH, 443, context=ctx, timeout=20)
    conn.putrequest("POST", path, skip_host=True, skip_accept_encoding=True)
    for k, v in h.items():
        if not v or k.lower() in ("host", "content-length"):
            continue
        conn.putheader(k, v)
    conn.putheader("content-length", str(len(data)))
    conn.putheader("host", EDITH)
    conn.endheaders(); conn.send(data)
    resp = conn.getresponse(); raw = resp.read()
    if "gzip" in (resp.headers.get("Content-Encoding") or ""):
        try: raw = gzip.decompress(raw)
        except Exception: pass
    conn.close()
    return resp.status, raw.decode("utf-8", "replace")


def emoji_names(save=True):
    """从 /api/im/emoji/config 拉全部表情 token（2653 个）"""
    st, txt = call("GET", EDITH, "/api/im/emoji/config")
    out = []
    try:
        d = json.loads(txt).get("data") or {}
        for tab in (d.get("tabs") or []):
            tn = tab.get("tabName", "")
            for col in (tab.get("collections") or []):
                for tup in (col.get("tuples") or []):
                    t = tup.get("text")
                    if t:
                        out.append({"text": t, "title": tup.get("title", ""), "tab": tn})
    except Exception:
        pass
    if save and out:
        json.dump(out, open(os.path.join(HERE, "emoji_names.json"), "w"),
                  ensure_ascii=False, indent=1)
    return st, out


def comment_text(note_id, content, page_session=None):
    """文本评论 / 表情评论（内容为 [xxx] token）—— form-urlencoded"""
    form = {
        "content": content,
        "copy_content": "false",
        "edit_time": "3591",
        "is_note_first_comment": "0",
        "is_sink": "0",
        "note_id": note_id,
        "page_session_id": page_session or str(uuid.uuid4()).upper(),
        "rich_text": "unknown",
        "scene": "note_detail",
        "source": "explore_feed&homefeed_recommend",
    }
    return _form_post("/api/sns/v4/note/comment", form)


def prepost(note_id, content="", emoji=None):
    b = {"note_id": note_id, "content": content}
    if emoji:
        b["emoji"] = emoji
    return call("POST", EDITH, "/api/sns/v1/interaction/comment/prepost", b)


def post(note_id, content="", emoji=None):
    """
    统一走 form-urlencoded /api/sns/v4/note/comment（已实测）
      文本评论: content = "你好"
      表情评论: content = "[偷笑R]"
    """
    if emoji:
        content = emoji if emoji.startswith("[") else f"[{emoji}]"
    return comment_text(note_id, content)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "feed"
    if cmd == "feed":
        st, items, raw = feed()
        print(f"status={st}  笔记 {len(items)} 条")
        for i, it in enumerate(items, 1):
            print(f"  {i:2d}. {it['note_id']}  {it['title']}  @{it['user']}  ♥{it['likes']}")
    elif cmd == "emojis":
        st, es = emojis()
        print(f"status={st}  评论表情 {len(es)} 个")
        for e in es[:10]:
            print(f"  {e['file_id']}  {e['w']}x{e['h']}  {e['url'][:70]}")
        json.dump(es, open(os.path.join(HERE, "emojis.json"), "w"), ensure_ascii=False, indent=1)
        print(f"\n已保存 -> py/emojis.json")
    elif cmd == "emojinames":
        st, es = emoji_names()
        print(f"status={st}  表情 token {len(es)} 个")
        for e in es[:15]:
            print(f"  {e['text']:16s} {e['title']}  ({e['tab']})")
        print("\n已保存 -> py/emoji_names.json")
    elif cmd == "list":
        st, txt = comments(sys.argv[2])
        print(f"status={st} {txt[:600]}")
    elif cmd == "text":
        note, content = sys.argv[2], sys.argv[3]
        st, txt = post(note, content)
        print(f"[text] {st}")
        print(txt[:600])
    elif cmd == "emoji":
        note, tok = sys.argv[2], sys.argv[3]
        st, txt = post(note, emoji=tok)
        print(f"[emoji {tok}] {st}")
        print(txt[:600])
    else:
        print(__doc__)
