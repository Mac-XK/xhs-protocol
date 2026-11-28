#!/usr/bin/env python3
"""
小红书 本地脱机协议 —— 交互式主菜单

    python3 py/xhs_menu.py

启动后先检测登录态：
  - 已登录：显示账号信息，进入功能菜单
  - 未登录：显示登录/退出选项
"""
import json, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

SESSION = os.path.join(HERE, "session.json")
BACKUP_DIR = os.path.join(HERE, "backup")


# ─────────────── 会话管理 ───────────────
def load_session():
    try:
        return json.load(open(SESSION, encoding="utf-8"))
    except Exception:
        return None


def save_session(d):
    json.dump(d, open(SESSION, "w"), ensure_ascii=False, indent=1)


def backup_session(tag="manual"):
    if not os.path.exists(SESSION):
        return None
    os.makedirs(BACKUP_DIR, exist_ok=True)
    dst = os.path.join(BACKUP_DIR, f"session_{tag}_{int(time.time())}.json")
    try:
        json.dump(json.load(open(SESSION)), open(dst, "w"), ensure_ascii=False, indent=1)
        return dst
    except Exception:
        return None


def verify_login():
    """实时校验：能拉到 user/me 才算已登录"""
    sess = load_session()
    if not sess:
        return None, "本地无 session.json"
    try:
        import xhs_profile as P
        d = P._me()
        uid = d.get("user_id") or d.get("userid")
        if not uid:
            return None, "接口返回空（可能未登录或风控）"
        info = {
            "userid": uid,
            "red_id": d.get("red_id"),
            "nickname": d.get("nickname"),
            "desc": d.get("desc"),
            "fans": d.get("fans"),
            "follows": d.get("follows"),
            "local": sess,
        }
        return info, None
    except Exception as e:
        return None, f"校验失败: {e}"


# ─────────────── 功能 ───────────────
def do_login():
    print("\n[扫码登录] 生成二维码 ...")
    import qrlogin
    return qrlogin.main() == 0


def do_logout():
    sess = load_session()
    if not sess:
        print("当前没有登录记录")
        return
    bk = backup_session("logout")
    if bk:
        print(f"  已备份会话 -> {bk}")
    # 调用服务端 logout（失败也继续清本地）
    try:
        import xhs_comment as C
        sid = sess.get("session", "")
        st, txt = C.call("GET", C.EDITH,
                         f"/api/sns/v1/user/logout?ruleId=1&sessionExpiredReason=13&sid=session.{sid}")
        print(f"  服务端 logout -> {st} {txt[:120]}")
    except Exception as e:
        print(f"  服务端 logout 失败（忽略）: {e}")
    if os.path.exists(SESSION):
        os.remove(SESSION)
    print("  本地会话已清除")


def do_show():
    import xhs_profile as P
    d = P._me()
    if not d:
        print("取不到资料"); return
    print(f"  userid   = {d.get('user_id') or d.get('userid')}")
    print(f"  red_id   = {d.get('red_id')}")
    print(f"  nickname = {d.get('nickname')!r}")
    print(f"  desc     = {d.get('desc')!r}")
    print(f"  gender   = {d.get('gender')}")
    print(f"  location = {d.get('location')!r}")
    print(f"  avatar   = {(d.get('images') or '')[:80]}")
    print(f"  fans/follows/liked/collected = "
          f"{d.get('fans')}/{d.get('follows')}/{d.get('liked')}/{d.get('collected')}")


def do_nickname():
    v = input("  新昵称: ").strip()
    if not v: return
    import xhs_profile as P
    st, txt = P.set_field("nickname", v)
    print(f"  -> {txt[:160]}")
    if '"code":0' in txt:
        print(f"  当前: {(P._me() or {}).get('nickname')}")


def do_desc():
    v = input("  新简介: ").strip()
    if not v: return
    import xhs_profile as P
    st, txt = P.set_field("desc", v)
    print(f"  -> {txt[:160]}")
    if '"code":0' in txt:
        print(f"  当前: {(P._me() or {}).get('desc')}")


def do_avatar():
    p = input("  图片路径: ").strip()
    if not p or not os.path.exists(p):
        print("  文件不存在"); return
    import avatar_upload as A
    if not A.BIZ or not A.SCENE:
        print("  ⚠ 头像上传未就绪（缺 BIZ/SCENE，需要真机抓一次上传）")
        return
    st, txt = A.request_permit(image_path=p)
    print(f"  {st} {txt[:200]}")


def do_publish():
    import xhs_publish as PUB
    paths = input("  图片路径（多张用空格分隔）: ").strip().split()
    if not paths: return
    for p in paths:
        if not os.path.exists(p):
            print(f"  文件不存在: {p}"); return
    title = input("  标题: ").strip()
    desc = input("  正文: ").strip()
    print(f"\n  将发布 {len(paths)} 张图")
    ok = input("  确认发布? (y/N): ").strip().lower()
    if ok != "y": print("  已取消"); return
    if len(paths) == 1:
        PUB.publish(paths[0], title, desc)
    else:
        blobs = [open(p, "rb").read() for p in paths]
        st, addr, ids, permit = PUB.apply_permit(len(blobs))
        tok = permit.get("token", "")
        for i, (fid, blob) in enumerate(zip(ids, blobs)):
            st2, t2 = PUB.upload_file(addr, fid, blob, tok)
            print(f"    上传[{i}] -> {st2}")
        uid = PUB.my_uid()
        imgs = []
        for fid, blob in zip(ids, blobs):
            b = PUB.build_body(uid, fid, "", "")
            imgs.append(b["image_info"]["images"][0])
        body = PUB.build_body(uid, ids[0], title, desc)
        body["image_info"]["images"] = imgs
        bs = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
        h = PUB._shield_headers("POST", PUB.EDITH, "/api/sns/v2/note", bs)
        h["content-type"] = "application/json;charset=utf-8"
        st3, t3 = PUB._send("POST", PUB.EDITH, "/api/sns/v2/note", h, bs.encode())
        print(f"  发布 -> {st3} {t3[:300]}")


def do_comment():
    import xhs_comment as C
    sub = input("  1=文本 2=表情 3=笔记列表 4=表情列表 : ").strip()
    if sub == "3":
        st, items, raw = C.feed(10)
        print(f"  status={st}")
        for i, it in enumerate(items, 1):
            print(f"    {i:2d}. {it['note_id']}  {it['title']}  @{it['user']}  ♥{it['likes']}")
        return
    if sub == "4":
        st, es = C.emoji_names()
        print(f"  表情 {len(es)} 个，前 20：")
        for e in es[:20]:
            print(f"    {e['text']:16s} {e['title']}")
        return
    nid = input("  note_id: ").strip()
    if not nid: return
    if sub == "1":
        content = input("  评论内容: ").strip()
        st, txt = C.post(nid, content)
    else:
        tok = input("  表情 token（如 [偷笑R]）: ").strip()
        st, txt = C.post(nid, emoji=tok)
    print(f"  -> {st} {txt[:300]}")


def do_delete():
    import xhs_delete as D
    sub = input("  1=列出笔记 2=删全部测试 3=删指定ID : ").strip()
    if sub == "1":
        st, notes, raw = D.list_notes()
        print(f"  status={st}  {len(notes)} 条")
        for n in notes:
            print(f"    {n.get('id')}  {n.get('title')!r}")
        if st != 200: print(f"  (异常) {raw[:120]}")
    elif sub == "2":
        st, notes, raw = D.list_notes()
        targets = [n for n in notes if "测试" in (n.get("title") or "")]
        print(f"  匹配 {len(targets)} 条")
        for n in targets:
            st2, txt2, via = D.delete_one(n.get("id"))
            print(f"    {n.get('id')} via {via} -> {txt2[:80]}")
            time.sleep(2)
    elif sub == "3":
        nid = input("  note_id: ").strip()
        if nid:
            st, txt, via = D.delete_one(nid)
            print(f"  {via} -> {st} {txt[:150]}")


# ─────────────── 菜单 ───────────────
FUNCS = {
    "1": ("查看资料", do_show),
    "2": ("修改昵称", do_nickname),
    "3": ("修改简介", do_desc),
    "4": ("修改头像", do_avatar),
    "5": ("发布作品", do_publish),
    "6": ("评论", do_comment),
    "7": ("删除笔记", do_delete),
}

LOGOUT_KEY = "9"


def main():
    while True:
        os.system("clear" if os.name != "nt" else "cls")
        print("=" * 56)
        print("  小红书 本地脱机协议")
        print("=" * 56)
        info, err = verify_login()
        if info:
            print(f"  已登录: {info['nickname']}  ({info['red_id']})")
            print(f"          userid={info['userid']}")
            print(f"          粉丝 {info['fans']} / 关注 {info['follows']}")
            print("-" * 56)
            for k, (name, _) in FUNCS.items():
                print(f"  {k}. {name}")
            print(f"  {LOGOUT_KEY}. 退出登录（换号）")
            print("  0. 退出程序")
            print("-" * 56)
            c = input("请选择: ").strip()
            if c == "0":
                print("再见"); break
            if c == LOGOUT_KEY:
                do_logout()
                input("\n按回车继续...")
                continue
            if c in FUNCS:
                print(f"\n[{FUNCS[c][0]}]")
                try:
                    FUNCS[c][1]()
                except Exception as e:
                    print(f"  出错: {e}")
                input("\n按回车继续...")
        else:
            if err:
                print(f"  状态: 未登录 ({err})")
            else:
                print("  状态: 未登录")
            print("-" * 56)
            print("  1. 扫码登录")
            print("  2. 清空本地会话")
            print("  0. 退出程序")
            print("-" * 56)
            c = input("请选择: ").strip()
            if c == "0":
                print("再见"); break
            if c == "1":
                do_login()
                input("\n按回车继续...")
            elif c == "2":
                if os.path.exists(SESSION):
                    bk = backup_session("clear")
                    os.remove(SESSION)
                    print(f"  已清除本地会话" + (f"（备份 {bk}）" if bk else ""))
                else:
                    print("  本来就没有")
                input("\n按回车继续...")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n已中断")
