"""多端客户端画像：让接口采集、调试与用例生成不再只面向 Web 浏览器。

平台把「端」视为接口资产的一个维度：
- 录制端：不同端的代理配置、CA 信任方式、SSL Pinning 注意事项不同；
- 请求端：不同端默认携带的 User-Agent / 端标识头不同，调试与用例执行需要能模拟；
- 小程序端：微信客户端会注入特有头（如 Referer / X-WX-*），且要求 HTTPS 与合法域名。

本模块只提供**元数据与默认请求头**，不发起任何请求；具体请求由 debug_service /
执行器按 request_config.headers 发送，因此生成的用例天然带有端标识。
"""
from __future__ import annotations

from typing import Any

CLIENT_TYPES = ("web", "android", "ios", "miniapp", "h5", "other")

# 端标识头：便于被测服务按端分流，也便于平台在流量里区分来源
CLIENT_TYPE_HEADER = "X-Client-Type"

CLIENT_PROFILES: dict[str, dict[str, Any]] = {
    "web": {
        "name": "Web 浏览器",
        "en": "Web Browser",
        "description": "桌面浏览器访问的站点，HTTPS 证书由操作系统信任库管理。",
        "default_headers": {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/122.0 Safari/537.36",
            "Accept": "application/json, text/plain, */*",
            CLIENT_TYPE_HEADER: "web",
        },
        "proxy_setup": [
            "在浏览器或系统网络设置中配置 HTTP/HTTPS 代理为采集机地址与端口。",
            "访问 http://mitm.it 下载并安装 CA 证书，Chrome 需信任为『受信任的根证书颁发机构』。",
            "刷新页面，接口请求即进入「流量管理」。",
        ],
        "cert_setup": "浏览器访问 http://mitm.it 下载证书并加入系统信任库。",
        "notes": ["浏览器 HSTS 与证书固定（HPKP/Expect-CT）可能导致首次访问失败，建议用无痕窗口。"],
    },
    "h5": {
        "name": "移动 H5 / 内嵌 WebView",
        "en": "Mobile H5 / WebView",
        "description": "手机浏览器或 App 内嵌 WebView 打开的页面，信任链跟随宿主 App 或系统。",
        "default_headers": {
            "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1",
            "Accept": "application/json, text/plain, */*",
            CLIENT_TYPE_HEADER: "h5",
        },
        "proxy_setup": [
            "手机与采集机处于同一局域网，在 Wi-Fi 设置中把 HTTP 代理改为「手动」，填采集机 IP 与端口。",
            "手机浏览器访问 http://mitm.it 安装 CA 证书；Android 需在设置里信任用户 CA。",
            "打开 H5 页面，接口请求进入「流量管理」。",
        ],
        "cert_setup": "手机浏览器访问 http://mitm.it 安装描述文件/证书，并在系统设置中信任。",
        "notes": ["App 内嵌 WebView 可能启用证书固定，需在测试构建中关闭或换用可调试包。"],
    },
    "android": {
        "name": "Android 原生 App",
        "en": "Android Native App",
        "description": "Android 原生 App 的 HTTP/HTTPS 接口，常带 App 版本、设备号、渠道等自定义头。",
        "default_headers": {
            "User-Agent": "okhttp/4.12.0 (Android 14; Pixel 8)",
            "Accept": "application/json",
            CLIENT_TYPE_HEADER: "android",
            "X-App-Version": "1.0.0",
            "X-Device-Id": "test-device-android",
            "X-Os-Type": "android",
        },
        "proxy_setup": [
            "手机与采集机同一局域网；Wi-Fi → 修改网络 → 高级选项 → 代理「手动」，填采集机 IP 与端口。",
            "浏览器访问 http://mitm.it 下载证书并安装（Android 7+ 会装到『用户证书』）。",
            "Android 7+ 默认不信任用户 CA：需使用应用的 debug 构建（networkSecurityConfig 允许 user CA），或把证书装入系统证书分区（需 root）。",
            "启动 App 触发业务操作，接口请求进入「流量管理」。",
        ],
        "cert_setup": "安装 mitmproxy CA 到用户证书；App 需允许 user CA 或设备已 root 装入系统证书。",
        "notes": [
            "App 若启用 SSL Pinning / 证书绑定，普通代理无法解密，需测试包关闭校验或使用逆向工具。",
            "部分 App 走 HTTP/2、QUIC 或自研协议，采集前先确认 mitmproxy 能否解析。",
        ],
    },
    "ios": {
        "name": "iOS 原生 App",
        "en": "iOS Native App",
        "description": "iOS 原生 App 的接口，常带系统版本、机型、Bundle ID 等标识。",
        "default_headers": {
            "User-Agent": "APITesting-Platform/1.0 (iPhone; iOS 17.0; Scale/3.00)",
            "Accept": "application/json",
            CLIENT_TYPE_HEADER: "ios",
            "X-App-Version": "1.0.0",
            "X-Device-Id": "test-device-ios",
            "X-Os-Type": "ios",
        },
        "proxy_setup": [
            "iPhone 与采集机同一局域网；Wi-Fi → 配置代理 → 手动，填采集机 IP 与端口。",
            "Safari 访问 http://mitm.it 下载描述文件，在「设置 → 通用 → VPN 与设备管理」安装。",
            "关键一步：进入「设置 → 通用 → 关于本机 → 证书信任设置」，把 mitmproxy 根证书开启『完全信任』，否则 HTTPS 全部失败。",
            "启动 App 触发业务操作，接口请求进入「流量管理」。",
        ],
        "cert_setup": "安装描述文件后必须在『证书信任设置』中开启完全信任。",
        "notes": ["ATS（App Transport Security）与证书固定会拦截代理，需使用开发/调试构建。"],
    },
    "miniapp": {
        "name": "微信小程序 / 小程序",
        "en": "WeChat Mini Program",
        "description": "小程序通过 wx.request 等 API 发起请求，微信客户端注入 Referer 等头，且强制 HTTPS 与合法域名。",
        "default_headers": {
            "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 MicroMessenger/8.0.44 MiniProgramEnv/MiniProgram",
            "Accept": "application/json",
            "Content-Type": "application/json",
            CLIENT_TYPE_HEADER: "miniapp",
            "X-WX-Client": "miniprogram",
        },
        "proxy_setup": [
            "开发者工具：设置 → 代理设置 → 使用手动代理，填采集机 IP 与端口；先在工具内信任 mitmproxy CA。",
            "真机调试：手机 Wi-Fi 配置手动代理并安装 CA（iOS 需『证书信任设置』完全信任，Android 7+ 需 debug 包允许 user CA）。",
            "小程序后台需把被测域名配置为 request 合法域名；证书不匹配时开发者工具可临时勾选『不校验合法域名』，真机需真证书。",
            "在小程序内触发业务操作，wx.request 的接口进入「流量管理」。",
        ],
        "cert_setup": "微信开发者工具内信任 mitmproxy CA；真机按 iOS/Android 各自流程安装并完全信任。",
        "notes": [
            "wx.request 的 Referer 由微信注入且不可伪造，重放时需用环境变量或运行变量补齐业务鉴权头。",
            "小程序强制 HTTPS 且校验域名，采集环境建议用开发者工具 + 关闭域名校验，避免真机上报失败。",
            "登录态通常来自 wx.login → code2session，回放时优先通过环境变量注入 token/openid。",
        ],
    },
    "other": {
        "name": "其他端（桌面客户端 / IoT / 服务端）",
        "en": "Other Clients",
        "description": "桌面客户端、IoT 设备、服务间调用等，按实际情况配置代理与请求头。",
        "default_headers": {
            "Accept": "application/json",
            CLIENT_TYPE_HEADER: "other",
        },
        "proxy_setup": [
            "在客户端或系统网络设置中配置 HTTP/HTTPS 代理为采集机地址与端口。",
            "安装并信任 mitmproxy CA 证书。",
            "触发业务操作，接口请求进入「流量管理」。",
        ],
        "cert_setup": "按客户端所在平台安装并信任 CA 证书。",
        "notes": ["自定义协议或非 HTTP 流量不在当前采集插件支持范围内。"],
    },
}


def normalize(client_type: str | None) -> str | None:
    """归一化端型；未知值返回 None（调用方按不注入处理）。"""
    if not client_type:
        return None
    key = str(client_type).strip().lower()
    return key if key in CLIENT_PROFILES else None


def catalog() -> list[dict[str, Any]]:
    return [{"key": key, **{k: v for k, v in meta.items() if k != "proxy_setup"}}
            for key, meta in CLIENT_PROFILES.items()]


def profile(client_type: str | None) -> dict[str, Any] | None:
    key = normalize(client_type)
    return CLIENT_PROFILES.get(key) if key else None


def headers_for(client_type: str | None) -> dict[str, str]:
    """返回该端的默认请求头副本，供调试与用例生成注入。"""
    meta = profile(client_type)
    return dict(meta["default_headers"]) if meta else {}


def merge_headers(headers: dict[str, Any] | None, client_type: str | None) -> dict[str, Any]:
    """把端默认头合并进显式请求头；显式值优先，绝不覆盖用户填写的鉴权信息。"""
    merged = dict(headers_for(client_type))
    for key, value in (headers or {}).items():
        merged[str(key)] = value
    return merged


def setup_guide(client_type: str | None, proxy: str = "") -> dict[str, Any]:
    """给采集命令弹窗使用的分端接入指引。"""
    key = normalize(client_type) or "web"
    meta = CLIENT_PROFILES[key]
    steps = list(meta["proxy_setup"])
    if proxy:
        steps.insert(0, f"本次会话代理地址：{proxy}（把其中的 127.0.0.1 换成采集机实际 IP）。")
    return {
        "client_type": key,
        "name": meta["name"],
        "description": meta["description"],
        "proxy": proxy,
        "steps": steps,
        "cert_setup": meta["cert_setup"],
        "notes": list(meta["notes"]),
        "default_headers": dict(meta["default_headers"]),
    }
