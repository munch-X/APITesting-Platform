"""输出侧安全工具：LIKE 通配符转义、文件名清洗、导出内容防注入。

约定：所有进入 SQL / HTML / 电子表格 / HTTP 响应头的外部数据都必须先经过本模块，
避免把「参数化查询」误当成「输出安全」——参数化能防 SQL 注入，但防不住
LIKE 通配符、HTML 标签、Excel 公式与响应头注入。
"""
from __future__ import annotations

import html
import re
from typing import Any

# SQL LIKE 的通配符与转义符；与 escape_like() 的 escape="\\" 配套
_LIKE_ESCAPE = "\\"
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]")
# Excel / CSV 公式注入起始字符（含制表符、回车等前导空白绕过）
_FORMULA_PREFIX = ("=", "+", "-", "@", "\t", "\r")


def escape_like(value: Any) -> str:
    """把用户输入转成 LIKE 的字面量模式，转义 % _ \\ 三个控制符。"""
    text = str(value if value is not None else "")
    return (
        text.replace(_LIKE_ESCAPE, _LIKE_ESCAPE * 2)
        .replace("%", _LIKE_ESCAPE + "%")
        .replace("_", _LIKE_ESCAPE + "_")
    )


def like_contains(value: Any) -> str:
    """构造 %keyword% 模式，关键字中的通配符被转义为字面量。"""
    return f"%{escape_like(value)}%"


def safe_filename(value: Any, fallback: str = "export") -> str:
    """仅保留安全文件名字符，用于 Content-Disposition，防止响应头注入。"""
    text = _SAFE_FILENAME_RE.sub("", str(value if value is not None else ""))
    return text[:120] or fallback


def html_text(value: Any) -> str:
    """HTML 导出时的统一文本转义。"""
    return html.escape(str(value if value is not None else ""), quote=True)


def excel_safe(value: Any) -> Any:
    """防止 Excel/LibreOffice 把单元格文本当作公式或 DDE 命令执行。

    对以 = + - @ 开头的字符串前置单引号（Excel 中显示为文本且不触发公式）；
    非字符串原样返回，数值/日期列不受影响。
    """
    if not isinstance(value, str):
        return value
    if not value:
        return value
    if value.lstrip(" \t\r\n").startswith(_FORMULA_PREFIX):
        return "'" + value
    return value
