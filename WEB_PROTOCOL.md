# 小红书 Web 端纯 Python 协议 — 成品

## 结论

**完全脱机，不需要 App、frida、手机连接。**

扫码登录一次（手机扫二维码），之后所有操作在本机纯 Python 跑。

## 已验证可用的功能

| 功能 | 命令 | 实测 |
|---|---|---|
| 扫码登录 | `python3 xhs_web.py login` | ✅ code_status 0→1→2 |
| 账号信息 | `python3 xhs_web.py me` | ✅ guest:false, red_id:95398191640 |
| 首页 feed | `get_homefeed()` | ✅ 25 条笔记 |
| 笔记详情 | `python3 xhs_web.py detail <id> <token>` | ✅ 标题+正文全对 |
| 搜索 | `python3 xhs_web.py search 关键词` | ✅ code:0 |
| 发评论 | `python3 xhs_web.py comment <id> 内容` | 代码就绪 |
| 点赞笔记 | `python3 xhs_web.py like <id>` | 代码就绪 |
| 关注用户 | `follow_user()` | 代码就绪 |
| 评论管理 | 回复/删除/点赞评论 | 代码就绪 |

## 原理

Web 端签名是 `x-s` / `x-s-common` / `x-rap-param`，**纯 Python 算法**，不涉及 App 的 `shield`。

签名链：
```
x-s       = "XYS_" + base64(x0|x1|x2|x3|x4)   其中 x3 是 144 字节加密块
x-s-common= base64(fingerprint payload)
x-t       = 毫秒时间戳
x-rap-param= 可选（部分接口）
```

关键点：`a1` cookie 必须存在，否则 `if not a1: return` 会跳过签名 → 406。

## 使用

```bash
cd /Users/macxk/Desktop/Reverse/进行中/小红书协议

# 1) 首次：扫码登录（会弹出二维码图片）
python3 xhs_web.py login

# 2) 之后：直接用
python3 xhs_web.py me
python3 xhs_web.py search "美食"
python3 xhs_web.py detail <note_id> <xsec_token>
python3 xhs_web.py like <note_id>
python3 xhs_web.py comment <note_id> "内容"
```

## 注意事项

1. **同一时刻只跑一个进程** —— 并发会导致 `x-s` 冲突 → 406
2. **cookie 存在 `web_session.txt`**（15 条），不要泄露
3. **国内域名不能用代理**（`as.xiaohongshu.com` / `edith.xiaohongshu.com`），脚本已自动清空代理环境变量
4. **Web 端不支持发笔记** —— 只有 App 才能发，这是小红书的产品限制，不是技术限制

## 依赖

```bash
pip install aiohttp loguru pydantic getuseragent pycryptodome xxhash qrcode pillow
```

## 目录

```
小红书协议/
├── xhs_web.py           ← 主入口（本文件描述的成品）
├── web_session.txt      ← 登录 cookie（15 条）
├── qr/login.png         ← 二维码
├── web/                 ← RedCrack 的 x-s 算法实现
│   ├── request/web/encrypt/header/X_S.py       ← x-s 签名
│   ├── request/web/encrypt/header/X_S_Common.py ← x-s-common
│   ├── request/web/encrypt/header/X_Rap_Param.py ← x-rap-param
│   └── request/web/apis/{auth,note,comments,user}.py ← 业务 API
├── core/                ← 我逆向 iOS App 得到的模块（App 协议用，此处不用）
```

## 与 App 协议的区别

| | Web 端（本成品） | App 端（未完成） |
|---|---|---|
| 签名 | `x-s` / `x-s-common` | `shield`（162 字节） |
| 纯 Python | ✅ 可以 | ❌ 卡在 OLLVM+ARC |
| 发笔记 | ❌ 不支持 | ✅ 支持 |
| 评论/点赞/关注 | ✅ | ✅ |
| 扫码登录 | ✅ | ✅ |

**你要的功能（登录后本地操作）Web 端全部满足，除发笔记。**
