"""AI 提供方：默认离线启发式引擎，可选 OpenAI 兼容接口。

AI 模块为独立扩展：
  - 默认 AI_ENABLED=false 时完全离线，不发起任何外部请求；
  - 所有产出都是"建议"，写入正式资产必须经过人工审核。
"""
from __future__ import annotations

import json
import re
from typing import Any, Protocol

import httpx

from app.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class AIProvider(Protocol):
    name: str

    def analyze(self, context: dict[str, Any]) -> dict[str, Any]: ...

    def suggest_cases(self, context: dict[str, Any]) -> list[dict[str, Any]]: ...

    def summarize(self, context: dict[str, Any]) -> str: ...


class LocalHeuristicProvider:
    """离线规则引擎：给出可解释的确定性建议，绝不臆造业务规则。"""

    name = "local-heuristic"

    CATEGORY_RULES = [
        (r"login|signin|auth|token|oauth", "认证鉴权"),
        (r"order|trade|payment|pay|checkout", "交易支付"),
        (r"user|member|profile|account", "用户中心"),
        (r"search|list|query|feed", "检索列表"),
        (r"upload|file|media|image", "文件资源"),
        (r"notify|message|push", "消息通知"),
    ]
    PARAM_RULES = [
        (r"token|authorization|secret", "身份凭证，需关注过期与刷新"),
        (r"page|limit|size|offset|cursor", "分页参数，需关注边界与游标连续性"),
        (r"id$|user_id|order_id", "资源标识，需关注越权与不存在场景"),
        (r"phone|mobile|email", "联系方式，需关注格式校验与隐私合规"),
        (r"amount|price|num|count", "数值参数，需关注负数与精度"),
        (r"status|type|state", "枚举参数，需关注非法枚举值"),
    ]

    def analyze(self, context: dict[str, Any]) -> dict[str, Any]:
        path = str(context.get("path_template") or "")
        method = str(context.get("method") or "GET")
        params: list[dict[str, Any]] = context.get("parameters") or []
        text = path.lower()
        category = "通用接口"
        for pattern, label in self.CATEGORY_RULES:
            if re.search(pattern, text):
                category = label
                break
        usages: list[dict[str, str]] = []
        for p in params:
            name = str(p.get("name", "")).lower()
            usage = "用途待人工确认"
            for pattern, desc in self.PARAM_RULES:
                if re.search(pattern, name):
                    usage = desc
                    break
            usages.append({"name": p.get("name", ""), "usage": usage, "inferred": usage != "用途待人工确认"})
        test_points = [
            "HTTP 状态码与响应结构校验",
            "必填参数缺失（需人工确认必填规则）",
            "参数类型错误与边界值",
        ]
        if method in ("POST", "PUT", "PATCH"):
            test_points.append("重复提交与幂等性")
        if "id" in text or any("id" in str(p.get("name", "")).lower() for p in params):
            test_points.append("资源不存在与越权访问")
        if any("token" in str(p.get("name", "")).lower() for p in params):
            test_points.append("Token 失效与过期")
        return {
            "category": category,
            "summary": f"{method} {path} 疑似用于{category}，基于路径与参数名推断，需人工确认。",
            "parameter_usages": usages,
            "test_points": test_points,
            "related_endpoints": context.get("related_endpoints") or [],
            "business_chain": "基于调用顺序的链路推测需人工确认",
            "confidence": "low" if category == "通用接口" else "medium",
            "requires_review": True,
        }

    def suggest_cases(self, context: dict[str, Any]) -> list[dict[str, Any]]:
        method = str(context.get("method") or "GET")
        suggestions: list[dict[str, Any]] = []
        for case_type, label, priority in (
            ("normal", "正常流程", "P1"),
            ("abnormal_status", "业务异常状态", "P2"),
            ("idempotency", "重复请求幂等性", "P2"),
            ("response_schema", "响应字段结构", "P2"),
        ):
            if case_type == "idempotency" and method == "GET":
                continue
            suggestions.append(
                {
                    "name": f"{context.get('method', '')} {context.get('path_template', '')} - {label}",
                    "case_type": case_type,
                    "priority": priority,
                    "request_config": context.get("base_request") or {},
                    "assertions": [
                        {"type": "status_code", "op": "eq", "expected": 200}
                    ],
                    "expected_response": "待人工确认业务预期",
                    "expected_confirmed": False,
                    "source": "ai",
                }
            )
        return suggestions

    def summarize(self, context: dict[str, Any]) -> str:
        total = int(context.get("total") or 0)
        passed = int(context.get("passed") or 0)
        failed = int(context.get("failed") or 0)
        rate = context.get("pass_rate", 0)
        lines = [
            f"本次执行共 {total} 条用例，通过 {passed} 条，失败 {failed} 条，通过率 {rate}%。",
        ]
        if failed:
            lines.append(f"失败集中在 {len(context.get('failed_endpoints') or [])} 个接口，建议优先排查高频失败接口。")
        else:
            lines.append("本次执行未发现失败用例。")
        lines.append("自动摘要基于执行统计，业务根因需人工确认。")
        return "\n".join(lines)


class OpenAICompatibleProvider:
    """可选：调用 OpenAI 兼容 /chat/completions，返回结构化 JSON。"""

    name = "openai-compatible"

    def __init__(self) -> None:
        self.base_url = settings.AI_BASE_URL.rstrip("/")
        self.api_key = settings.AI_API_KEY
        self.model = settings.AI_MODEL
        if not self.base_url or not self.api_key:
            raise ValueError("AI_BASE_URL 与 AI_API_KEY 必须配置")

    def _ask(self, system: str, user_payload: dict[str, Any]) -> dict[str, Any]:
        with httpx.Client(timeout=60) as client:
            resp = client.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                json={
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
                    ],
                    "response_format": {"type": "json_object"},
                    "temperature": 0.2,
                },
            )
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
            return json.loads(content)

    def analyze(self, context: dict[str, Any]) -> dict[str, Any]:
        data = self._ask(
            "你是接口测试专家。只输出 JSON，包含 category/summary/parameter_usages/"
            "test_points/related_endpoints/business_chain/confidence/requires_review。"
            "不得臆造业务规则，所有推断 requires_review=true。",
            context,
        )
        data.setdefault("requires_review", True)
        return data

    def suggest_cases(self, context: dict[str, Any]) -> list[dict[str, Any]]:
        data = self._ask(
            "你是接口测试专家。只输出 JSON 数组，每个元素包含 name/case_type/priority/"
            "request_config/assertions/expected_response/expected_confirmed(source=ai)。"
            "没有业务依据的预期必须 expected_confirmed=false。",
            context,
        )
        return data if isinstance(data, list) else []

    def summarize(self, context: dict[str, Any]) -> str:
        data = self._ask("你是测试报告分析师。只输出 JSON: {\"summary\": string}。", context)
        return str(data.get("summary", ""))


def get_provider() -> AIProvider:
    if settings.AI_ENABLED and settings.AI_PROVIDER == "openai_compatible":
        try:
            return OpenAICompatibleProvider()
        except Exception as exc:
            logger.warning("AI 外部提供方初始化失败，回退到本地引擎: %s", exc)
    return LocalHeuristicProvider()
