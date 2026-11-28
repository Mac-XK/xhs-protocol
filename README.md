# 小红书协议逆向 — Web 端（纯脱机） + App 端（半脱机）

两套独立的协议实现，覆盖小红书绝大部分功能。

| 方案 | 类型 | 签名 | 需要手机 | 发笔记 |
|---|---|---|---|---|
| **Web 端** | **纯脱机** | `x-s` / `x-s-common`（纯 Python 算） | ❌ | ❌ |
| **App 端** | 半脱机 | `shield`（162B，必须 App 生成） | ✅ USB+越狱 | ✅ |

---

## 一、Web 端（纯脱机，推荐）

### 原理

小红书 Web 端（`edith.xiaohongshu.com/api/sns/web/*`）的签名是 `x-s` / `x-s-common` / `x-rap-param`，**纯 Python 可算**，不涉及 App 的 `shield`。

签名链：
```
x-s        = "XYS_" + base64(x0|x1|x2|x3|x4)    x3 是 144 字节自定义加密块
x-s-common = base64(fingerprint payload)
x-t        = 毫秒时间戳
x-rap-param= 可选（部分接口）
```

### 快速开始

```bash
pip install aiohttp loguru pydantic getuseragent pycryptodome xxhash qrcode pillow

# 1) 扫码登录（会弹出二维码）
python3 xhs_web.py login

# 2) 之后直接用
python3 xhs_web.py me
python3 xhs_web.py search "美食"
python3 xhs_web.py detail <note_id> <xsec_token>
python3 xhs_web.py like <note_id>
python3 xhs_web.py comment <note_id> "内容"
```

### Python 内调用

```python
import asyncio, sys, os
sys.path.insert(0, "web"); os.chdir("web")
from request.web.xhs_session import create_xhs_session

async def main():
    s = await create_xhs_session(web_session="YOUR_WEB_SESSION")
    # 首页
    r = await s.apis.note.get_homefeed(s.apis.note.homefeed_category_enum.FOOD)
    # 搜索
    r = await s.apis.note.search_notes("美食", page=1, page_size=10)
    # 评论
    r = await s.apis.comments.create_comment(note_id, "内容")
    # 点赞
    r = await s.apis.note.like_note(note_id)
    # 关注
    r = await s.apis.user.follow_user(user_id)
    await s.close_session()

asyncio.run(main())
```

### 覆盖的接口

| 分类 | 方法 |
|---|---|
| 登录 | `auth.scan_login()` / `pass_scan_124()` / `send_code()` |
| 账号 | `auth.get_self_simple_info()` |
| 笔记 | `note.get_homefeed()` / `note_detail()` / `search_notes()` / `search_user_notes()` / `like_note()` |
| 评论 | `comments.get_comments()` / `get_sub_comments()` / `create_comment()` / `reply_comment()` / `delete_comment()` / `like_comment()` |
| 用户 | `user.follow_user()` |

### 坑

1. **同一时刻只能跑一个进程** —— 并发会抢 `x-s` → 406
2. **国内域名不能走代理** —— `as.xiaohongshu.com` / `edith.xiaohongshu.com` 直连（脚本已自动清空代理环境变量）
3. **`a1` cookie 必须存在** —— 否则 `if not a1: return` 跳过签名 → 406
4. **Web 端没有发笔记接口** —— 这是产品限制

---

## 二、App 端（半脱机，需要 USB + 越狱）

### 原理

App 端签名是 `shield`（162 字节）：

```
shield = "XY" + base64(162B)
162B   = 8efe0007 + 3×SHA1(60) + 01 + payload(70) + tail(27)
payload = e7e7ea6da04c57 + sig1(20) + 4d6a + v66b(4) + sig2(20) + fe445a5e...(17)
```

其中 `sig1`/`sig2` 各 20 字节由 `sub_10D90DA70`（PBKDF2，23130 字符 OLLVM）+ `sub_10D8F5FF4` 生成，外面套 arm64e PAC + ObjC/Swift ARC —— **纯静态模拟收敛不了**。

**所以只能让 App 自己算**（frida RPC）。

### 硬性前提（缺一不可）

| 条件 | 说明 |
|---|---|
| iPhone 插 USB | frida 通过 USB 通信 |
| **手机必须越狱** | frida-server 需要 root |
| App `com.xingin.discover` 在运行 | shield 由它生成 |
| frida-server 在手机上跑 | `iproxy 2222 22` + ssh 到手机 |

### 快速开始

```bash
pip install frida frida-tools

# 手机：越狱 + 跑 frida-server（root）
# 电脑：
iproxy 2222 22 &
# 手机打开小红书 App，保持前台

cd app
python3 qrlogin.py       # 扫码登录
python3 xhs_menu.py      # 主菜单
```

### 覆盖的接口

| 功能 | 脚本 |
|---|---|
| 扫码登录 | `qrlogin.py` |
| 账号信息/编辑 | `xhs_account.py` / `xhs_profile.py` |
| 评论（发/回/删/赞）| `xhs_comment.py` |
| **发笔记** | `xhs_publish.py` |
| 删笔记 | `xhs_delete.py` |
| 换头像 | `avatar_upload.py` |
| 离线预热 | `xhs_offline.py` |

### 已知问题

1. **frida 会崩** —— App 有反调试，hook 几次后 `frida.TransportError: timeout`，重启 App 恢复
2. **shield 绑定 body** —— 每个 POST 必须实时调 App
3. **shield 复用 385 秒** —— 同 path+query+body 可预热，GET 能批量
4. **单会话** —— 脚本登录后手机该账号被踢下线

---

## 三、实测记录

```
Web 端（无 App / 无 frida / 无手机连接）:
  ✅ 扫码登录      code_status 0→1→2，cookie 15 条
  ✅ 账号信息      guest:false  red_id:95398191640  nickname:CodeK
  ✅ 首页 feed     25 条真实笔记
  ✅ 笔记详情      标题 + 完整正文
  ✅ 搜索          code:0 success:true
```

---

## 四、目录结构

```
.
├── xhs_web.py                    Web 端主入口
├── WEB_PROTOCOL.md               Web 端详细文档
├── web/                          x-s 签名算法（纯 Python）
│   ├── request/web/encrypt/          x-s / x-s-common / x-rap-param / a1 / websectiga
│   ├── request/web/apis/             auth / note / comments / user
│   └── units/                        hash / bitwise / encoding / symmetric
│
└── app/                          App 端（frida RPC）
    ├── README.md                     详细说明 + 前提条件
    ├── app_signer.py                 frida RPC 核心
    ├── qrlogin.py                    扫码登录
    ├── xhs_menu.py                   主菜单
    ├── xhs_publish.py                发笔记
    ├── xhs_account.py / xhs_profile.py / avatar_upload.py
    ├── xhs_comment.py / xhs_delete.py / xhs_offline.py
    ├── xhs_api.py / xhs_client.py
    ├── emoji_names.json              表情数据
    └── note_publish_template.json    发笔记请求模板
```

---

## 五、配置（凭证不上传）

仓库里只有 `.example` 模板，实际使用需自己填：

```bash
# Web 端
cp web_session.txt.example web_session.txt
# 扫码登录后自动填充

# App 端
cp app/session.json.example app/session.json
cp app/profile.json.example app/profile.json
cp app/device.json.example app/device.json
# 扫码登录后自动填充
```

**凭证文件已在 `.gitignore` 排除，不会被提交。**

---

## 六、两套方案怎么选

| 你的需求 | 用哪个 |
|---|---|
| 发笔记 | **必须 app/** |
| 换头像 | **必须 app/** |
| 读数据 / 搜索 / 评论 / 点赞 | web/（不用手机）|
| 手机不在身边 | web/ |
| 手机没越狱 | 只能 web/ |
| 要长期稳定 | web/（app 的 frida 会崩）|

---

## 七、逆向笔记

### App 端 shield 结构（已完全确认）

```
固定 113 字节（11 个真实样本逐字节一致）:
  raw[4:64]      = 3×SHA1 (60B)  设备指纹
  raw[64]        = 0x01
  payload[0:7]   = e7e7ea6da04c57
  payload[27:29] = 4d6a
  payload[53:70] = fe445a5e2439d5bfa68b609dd855d4d361

变化 49 字节:
  payload[7:27]  = sig1 (20B)
  payload[29:33] = v66b (4B, 纳秒时间戳低 32 位)
  payload[33:53] = sig2 (20B)
  tail 中 3 处   (5B)
```

### 已完全验证的算法

```
a8 = v66a + SHA1(SSK + v66a)      ← 4 次独立验证
a7 = SHA1(a6 + a8)                ← 4 次独立验证
xy_direction = MurmurHash3_32(userId, magic_num) % 100 + 1   ← 完整解出
```

### 四套引擎

| 引擎 | 函数 | 作用 |
|---|---|---|
| A | `sub_10D90DA70` + `sub_10D91281C/1291C` | HMAC/PBKDF2 → sig1 的 16 字节 |
| B | `sub_10D8F5300/5630/5FF4` | 自定义 hash（Swift Hasher 风格）|
| C | `sub_10D90DF64` | TLV 构造（159 字节）|
| D | `sub_10D90D41C` | 时间变换（0x1235）|

关键常量：
- HMAC key = `"data and output program are required"`（`0x115f083a0`）
- ctx 前缀 = `"video/ios/Video/"`（`0x1159ED590`）
- ctx seed = `0x87 = 135`（`0x115472BA8`）

### 未解决的问题

`sig1`/`sig2` 的 40 字节。已穷举 SHA1/MD5/SHA256/HMAC/MurmurHash/SipHash 的 35000+ 组合，无命中。最终定位在 `sub_10D90DA70` 的 OLLVM 状态机 + ObjC ARC 语义，纯静态模拟收敛不了。

**这是本项目唯一未完成的部分，也是 App 端必须连手机的原因。**

---

## 八、免责声明

本项目仅用于**个人账号**的技术研究与自动化，不得用于批量采集、商业用途或违反小红书用户协议的行为。使用者需自行承担账号风险。
