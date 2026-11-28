#!/usr/bin/env python3
"""xhs_web.py — 小红书 Web 端纯 Python 协议（完全脱机，无需 App / frida / 手机连接）

能力：
  · 扫码登录（手机扫二维码，纯 HTTP）
  · 账号信息
  · 搜索 / 笔记详情 / 首页
  · 评论（发 / 回复 / 删 / 点赞）
  · 点赞笔记 / 关注用户

原理：Web 端用 x-s / x-s-common / x-rap-param 签名，纯 Python 可算，不需要 shield。

用法：
  python3 xhs_web.py login                 # 扫码登录
  python3 xhs_web.py me                    # 账号信息
  python3 xhs_web.py search "关键词"        # 搜索笔记
  python3 xhs_web.py detail <note_id> <xsec_token>   # 笔记详情
  python3 xhs_web.py comment <note_id> "内容"        # 发评论
  python3 xhs_web.py like <note_id>        # 点赞笔记

注意：同一时刻只跑一个进程（并发会 406）
"""
import asyncio
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WEB = HERE / "web"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(WEB))

# 国内站点不走代理
for _k in ("https_proxy", "http_proxy", "all_proxy",
           "HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY"):
    os.environ.pop(_k, None)

# config.py 用相对路径，必须 chdir
os.chdir(WEB)

from request.web.xhs_session import create_xhs_session

COOKIE_FILE = HERE / "web_session.txt"
QR_DIR = HERE / "qr"


def _silence():
    try:
        from loguru import logger
        logger.remove()
    except Exception:
        pass


def _load_session_value():
    """从 web_session.txt 取 web_session cookie 值"""
    if not COOKIE_FILE.exists():
        return None
    txt = COOKIE_FILE.read_text().strip()
    for part in txt.split(";"):
        part = part.strip()
        if part.startswith("web_session="):
            return part.split("=", 1)[1]
    return None


async def _client():
    _silence()
    ws = _load_session_value()
    return await create_xhs_session(web_session=ws) if ws else await create_xhs_session()


async def cmd_login():
    _silence()
    QR_DIR.mkdir(exist_ok=True)
    s = await create_xhs_session()
    print("✅ session 已创建（x-s 纯 Python）")

    r = await s.request(
        "post",
        url="https://edith.xiaohongshu.com/api/sns/web/v1/login/qrcode/create",
        json={"qr_type": 1, "qr_material": "qrcode"},
    )
    d = json.loads(await r.text())
    if d.get("code") != 0:
        print(f"❌ 创建二维码失败: {d}")
        await s.close_session()
        return False

    q = d["data"]
    qr_id, code, url = q["qr_id"], q["code"], q["url"]
    print(f"✅ 二维码已创建  qr_id={qr_id}  code={code}")

    try:
        import qrcode
        img = QR_DIR / "login.png"
        qrcode.make(url).save(str(img))
        print(f"📱 二维码: {img}")
        os.system(f'open "{img}" 2>/dev/null')
    except Exception as e:
        print(f"⚠️ 生成图片失败: {e}")
        print(f"   手动访问: {url}")

    print("\n请用小红书 App 扫码并确认...\n")
    last = None
    for i in range(180):
        await asyncio.sleep(1)
        try:
            r2 = await s.request(
                "get",
                url="https://edith.xiaohongshu.com/api/sns/web/v1/login/qrcode/status",
                params={"qr_id": qr_id, "code": code},
            )
            st = json.loads(await r2.text())
        except Exception as e:
            if i % 10 == 0:
                print(f"  [{i}s] 重试中: {e}")
            continue

        status = (st.get("data") or {}).get("code_status")
        if status != last:
            print(f"  [{i}s] code_status={status}  (0=待扫 1=已扫待确认 2=成功 3=过期)")
            last = status
        elif i % 10 == 0:
            print(f"  [{i}s] code_status={status}")

        if str(status) == "2":
            print("\n✅ 扫码登录成功！")
            try:
                ck = [f"{c.key}={c.value}" for c in s._session.cookie_jar]
                COOKIE_FILE.write_text("; ".join(ck))
                print(f"🍪 cookie 已保存 {len(ck)} 条 -> {COOKIE_FILE}")
            except Exception as e:
                print(f"  cookie 保存失败: {e}")
            try:
                r3 = await s.apis.auth.get_self_simple_info()
                print(f"账号: {(await r3.text())[:300]}")
            except Exception:
                pass
            await s.close_session()
            return True
        if str(status) == "3":
            print("\n❌ 二维码已过期，请重新运行")
            await s.close_session()
            return False

    print("\n⏱ 超时（3 分钟）")
    await s.close_session()
    return False


async def cmd_me():
    s = await _client()
    r = await s.apis.auth.get_self_simple_info()
    print((await r.text())[:800])
    await s.close_session()


async def cmd_search(kw):
    s = await _client()
    r = await s.apis.note.search_notes(kw, page=1, page_size=10)
    print((await r.text())[:2000])
    await s.close_session()


async def cmd_detail(note_id, xsec_token):
    s = await _client()
    r = await s.apis.note.note_detail(note_id, xsec_token)
    print((await r.text())[:3000])
    await s.close_session()


async def cmd_comment(note_id, content):
    s = await _client()
    r = await s.apis.comments.create_comment(note_id, content)
    print((await r.text())[:800])
    await s.close_session()


async def cmd_like(note_id):
    s = await _client()
    r = await s.apis.note.like_note(note_id)
    print((await r.text())[:800])
    await s.close_session()


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "login"
    if cmd == "login":
        sys.exit(0 if asyncio.run(cmd_login()) else 1)
    elif cmd == "me":
        asyncio.run(cmd_me())
    elif cmd == "search":
        asyncio.run(cmd_search(sys.argv[2] if len(sys.argv) > 2 else "美食"))
    elif cmd == "detail":
        asyncio.run(cmd_detail(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else ""))
    elif cmd == "comment":
        asyncio.run(cmd_comment(sys.argv[2], sys.argv[3]))
    elif cmd == "like":
        asyncio.run(cmd_like(sys.argv[2]))
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
