#!/usr/bin/env python3
"""
小红书 删除笔记

用法：
    python3 py/xhs_delete.py --list              列出自己的笔记
    python3 py/xhs_delete.py <note_id> [...]     删除指定笔记
    python3 py/xhs_delete.py --all-test          删除所有标题含"测试"的笔记

接口（从二进制提取）：
    GET  /api/sns/v1/note/delete?note_id=&oid=
    POST /api/sns/capa/postgw/note/delete   {"note_id":..., "oid":...}

注意：返回 100601「根据笔记ID列表批量查询笔记基础信息失败」时，
      通常是笔记仍在审核中，或账号触发风控（user/posted 返回 461）。
      等几分钟再试即可。
"""
import json, os, sys, time
from urllib.parse import urlencode

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def _uid():
    import xhs_profile as P
    d = P._me()
    return d.get("user_id") or d.get("userid")


def list_notes(uid=None):
    import xhs_comment as C
    uid = uid or _uid()
    p = {"num": 30, "page": 1, "page_size": 30,
         "source": "user_profile", "user_id": uid, "privacy_type": "2"}
    st, txt = C.call("GET", C.EDITH, "/api/sns/v4/note/user/posted?" + urlencode(p))
    try:
        d = json.loads(txt).get("data") or {}
        return st, (d.get("notes") or []), txt
    except Exception:
        return st, [], txt


def delete_one(nid, uid=None):
    import xhs_comment as C
    uid = uid or _uid()
    # 先试 v1
    st, txt = C.call("GET", C.EDITH,
                     "/api/sns/v1/note/delete?" + urlencode({"note_id": nid, "oid": uid}))
    if '"success":true' in txt or '"code":0' in txt:
        return st, txt, "v1"
    # 再试 postgw
    st2, txt2 = C.call("POST", C.EDITH, "/api/sns/capa/postgw/note/delete",
                       {"note_id": nid, "oid": uid})
    if '"success":true' in txt2 or '"code":0' in txt2:
        return st2, txt2, "postgw"
    return st, txt, "v1"


if __name__ == "__main__":
    args = sys.argv[1:]
    uid = _uid()
    print(f"oid = {uid}")
    if not args or args[0] == "--list":
        st, notes, raw = list_notes(uid)
        print(f"status={st}  笔记 {len(notes)} 条")
        for n in notes:
            print(f"  {n.get('id')}  {n.get('title')!r}  status={n.get('status')}")
        if st != 200:
            print(f"  (请求异常，可能触发风控) {raw[:150]}")
    elif args[0] == "--all-test":
        st, notes, raw = list_notes(uid)
        if st != 200 or not notes:
            print(f"拉不到列表（status={st}），无法批量删除。{raw[:120]}")
            sys.exit(1)
        targets = [n for n in notes if "测试" in (n.get("title") or "")]
        print(f"匹配 {len(targets)} 条")
        for n in targets:
            st2, txt2, via = delete_one(n.get("id"), uid)
            ok = '"success":true' in txt2 or '"code":0' in txt2
            print(f"  {'✓' if ok else ' '} {n.get('id')} via {via} -> {st2} {txt2[:90]}")
            time.sleep(2)
    else:
        for nid in args:
            st, txt, via = delete_one(nid, uid)
            ok = '"success":true' in txt or '"code":0' in txt
            print(f"  {'✓' if ok else ' '} {nid} via {via} -> {st} {txt[:120]}")
            time.sleep(2)
