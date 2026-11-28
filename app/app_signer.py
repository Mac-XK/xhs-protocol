"""
AppSigner —— 通过 Frida RPC 让已运行的 App 产出 shield（签名插槽实现）

用法:
    from app_signer import AppSigner
    signer = AppSigner()
    hdrs = signer.sign("GET", "https://edith.xiaohongshu.com/api/sns/v1/system_service/config")
    # hdrs -> {"shield": "XYjv...", ...}

说明：这是「签名 oracle」实现。协议层（URL/header/body/拼接顺序）100% 纯 py，
只有 shield 这层加密由 App 完成。纯 py 复刻 shield 需要先对 sub_10D90DF64
等 6 个 OLLVM 平坦化函数去混淆。
"""
import json

RPC_JS = r"""
var _objc_msgSend = Module.getGlobalExportByName("objc_msgSend");
function cls(n){ return new NativeFunction(Module.getGlobalExportByName("objc_getClass"),'pointer',['pointer'])(Memory.allocUtf8String(n)); }
function sel(n){ return new NativeFunction(Module.getGlobalExportByName("sel_registerName"),'pointer',['pointer'])(Memory.allocUtf8String(n)); }
function NSS(x){ return new NativeFunction(_objc_msgSend,'pointer',['pointer','pointer','pointer'])(cls("NSString"), sel("stringWithUTF8String:"), Memory.allocUtf8String(x)); }
function C3(c,s,a,b){ return new NativeFunction(_objc_msgSend,'pointer',['pointer','pointer','pointer','pointer'])(c, sel(s), a, b); }
function toStr(ns){ try { if(!ns||ns.isNull()) return null; var p = new NativeFunction(_objc_msgSend,'pointer',['pointer','pointer'])(ns, sel("UTF8String")); return p.isNull()?null:p.readUtf8String(); } catch(e){ return null; } }

rpc.exports = {
  sign: function(method, url, bodyStr, headerPairs) {
    var urlObj = C3(cls("NSURL"), "URLWithString:", NSS(url), ptr(0));
    var req = C3(cls("NSMutableURLRequest"), "requestWithURL:", urlObj, ptr(0));
    var setm = new NativeFunction(_objc_msgSend,'void',['pointer','pointer','pointer']);
    setm(req, sel("setHTTPMethod:"), NSS(method));

    var hdr = new NativeFunction(_objc_msgSend,'pointer',['pointer','pointer'])(cls("NSMutableDictionary"), sel("dictionary"));
    var setk = new NativeFunction(_objc_msgSend,'void',['pointer','pointer','pointer','pointer']);
    var pairs = JSON.parse(headerPairs);
    for (var i=0;i<pairs.length;i++) { setk(hdr, sel("setObject:forKey:"), NSS(pairs[i][1]), NSS(pairs[i][0])); }

    var bodyPtr = ptr(0);
    if (bodyStr && bodyStr.length) {
      var bs = NSS(bodyStr);
      bodyPtr = new NativeFunction(_objc_msgSend,'pointer',['pointer','pointer','long'])(bs, sel("dataUsingEncoding:"), 4);
    }

    var fn = new NativeFunction(_objc_msgSend,'pointer',['pointer','pointer','pointer','pointer','pointer']);
    var r = fn(cls("XYSSHandle"), sel("reqAuthorityWithHeaders:request:bodyData:"), hdr, req, bodyPtr);
    if (r.isNull()) return null;
    return toStr(r);
  }
};
"""


class AppSigner:
    def __init__(self, bundle_id="com.xingin.discover"):
        import frida
        self.frida = frida
        self.dev = frida.get_usb_device(timeout=15)
        apps = [a for a in self.dev.enumerate_applications() if a.identifier == bundle_id]
        if not apps or not apps[0].pid:
            raise RuntimeError("App 未运行，请先打开小红书")
        self.session = self.dev.attach(apps[0].pid)
        self.script = self.session.create_script(RPC_JS)
        self.script.load()

    def sign(self, method: str, url: str, body: bytes | None = None,
             headers: dict | None = None) -> dict:
        pairs = [[k, str(v)] for k, v in (headers or {}).items()]
        bs = body.decode() if isinstance(body, (bytes, bytearray)) else (body or "")
        shield = self.script.exports_sync.sign(method, url, bs, json.dumps(pairs))
        return {"shield": shield} if shield else {}

    def close(self):
        try:
            self.session.detach()
        except Exception:
            pass


if __name__ == "__main__":
    sg = AppSigner()
    out = sg.sign("GET", "https://edith.xiaohongshu.com/api/sns/v1/system_service/config",
                  headers={"X-XHS-TraceId": "81226b30a98c426e9df337084b602dd3",
                           "x-b3-traceid": "d055fd43f7591cc4",
                           "x-xray-traceid": "d1100dd2a7e136b85e399271869e53b9"})
    print(out)
    sg.close()
