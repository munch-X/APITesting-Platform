"""SSRF 防护：仅允许显式授权的目标环境地址。

策略：
  1. 只允许 http/https，拒绝 URL 中携带 userinfo；
  2. 命中 ALLOWED_TARGET_HOSTS 白名单（支持 .example.com 后缀）时放行，
     但仍拒绝云元数据/受限 IP 字面量；
  3. 否则解析 DNS，拒绝环回/私网/链路本地/保留地址与云元数据地址；
  4. 调用方禁用自动跟随重定向，避免绕过校验（见 debug_service.send）。
"""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit

from app.config import settings
from app.core.errors import ForbiddenError

# 云元数据与常见内网探测地址（含 IPv6 链路本地元数据地址）
_METADATA_IPS = frozenset({
    "169.254.169.254", "169.254.170.2", "fd00:ec2::254",
    "100.100.100.200", "192.0.0.192", "metadata.google.internal",
})
MAX_URL_LENGTH = 2048


def _host_allowed(host: str) -> bool:
    host_l = host.lower().rstrip(".")
    for pattern in settings.ALLOWED_TARGET_HOSTS:
        p = pattern.strip().lower().lstrip("*").lstrip(".")
        if not p:
            continue
        if host_l == p or host_l.endswith("." + p):
            return True
    return False


def _assert_ip_allowed(ip_text: str, host: str) -> None:
    try:
        ip = ipaddress.ip_address(ip_text)
    except ValueError as exc:
        raise ForbiddenError("无法判定目标 IP 类型") from exc
    if str(ip) in _METADATA_IPS or host.lower() in _METADATA_IPS:
        raise ForbiddenError("云元数据地址被禁止")
    if (
        ip.is_private or ip.is_loopback or ip.is_link_local
        or ip.is_reserved or ip.is_multicast or ip.is_unspecified
    ):
        raise ForbiddenError(f"目标地址 {host} 解析到受限 IP {ip}，已拒绝（请配置目标白名单）")


def _assert_common(url: str, host: str, parsed) -> None:
    if len(url) > MAX_URL_LENGTH:
        raise ForbiddenError("目标 URL 过长")
    # http://user:pass@host 可用来混淆代理/日志与部分解析器，直接拒绝
    if parsed.username or parsed.password:
        raise ForbiddenError("目标 URL 不允许携带用户名或密码")
    # 形如 169.254.169.254 / [fd00:ec2::254] 的 IP 字面量，即使命中白名单也拒绝
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return
    if str(ip) in _METADATA_IPS:
        raise ForbiddenError("云元数据地址被禁止")


def resolve_and_validate(url: str) -> tuple[str, str]:
    """返回 (规范化 URL, host)；非法目标抛 ForbiddenError。"""
    try:
        parsed = urlsplit(url)
    except ValueError as exc:
        raise ForbiddenError(f"URL 解析失败: {exc}") from exc
    if parsed.scheme.lower() not in ("http", "https"):
        raise ForbiddenError("仅允许 http/https 协议")
    host = parsed.hostname
    if not host:
        raise ForbiddenError("URL 缺少主机名")
    _assert_common(url, host, parsed)
    if _host_allowed(host):
        # 白名单是管理员显式授权的目标环境（可能就是内网/本地 mock），
        # 不再做受限 IP 复核；DNS rebinding 风险由部署方通过可信 DNS 承担。
        # 云元数据 IP 字面量已在 _assert_common 中拒绝。
        return url, host
    if settings.ALLOW_PRIVATE_NETWORK:
        # 显式开启时由部署方承担内网访问风险，但云元数据地址始终禁止
        if host.lower() in _METADATA_IPS:
            raise ForbiddenError("云元数据地址被禁止")
        return url, host
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror as exc:
        raise ForbiddenError(f"域名解析失败: {exc}") from exc
    for info in infos:
        _assert_ip_allowed(info[4][0], host)
    return url, host
