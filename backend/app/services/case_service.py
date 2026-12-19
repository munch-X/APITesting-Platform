"""从接口资产生成候选测试用例。

设计依据：业界通用的黑盒测试设计方法（ISTQB / 经典测试设计技术），
覆盖 等价类划分、边界值分析、判定表、状态转换、场景法、幂等性、
契约测试、鲁棒性、安全性、性能 等维度。

重要原则：抓包只能证明"某参数出现过"，不能证明业务必填规则；
所有自动生成的预期结果都标记 expected_confirmed=False（待人工确认）。
每个用例的 request_config["_design"] 记录其设计方法论与理由，便于人工复核。
"""
from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.db.models import ApiEndpoint, ApiParameter, HttpFlow, TestCase

# ── 业界通用测试设计方法目录（前端通过 /cases/design-methods 拉取，避免两处维护） ──
DESIGN_METHODS: dict[str, dict[str, str]] = {
    "equivalence_partitioning": {
        "name": "等价类划分", "en": "Equivalence Partitioning",
        "description": "把输入域划分为有效/无效等价类，每类取一个代表值，用最少用例覆盖最多输入。",
        "typical_points": "有效类：类型合法代表值、布尔两值、选填省略；无效类：必填缺失、非法枚举、"
                          "格式错误、负数/零值、空白字符、空集合、越界值。",
    },
    "boundary_value": {
        "name": "边界值分析", "en": "Boundary Value Analysis",
        "description": "在等价类边界（最小值、最大值、刚越界）取点，缺陷高发于边界附近。",
        "typical_points": "经典取点 min-1 / min / min+1 / 0 / max-1 / max / max+1；字符串长度 "
                          "0/1/254/255/256；集合 0/1/上限/超限；分页首页与单页上限；多字节字符。",
    },
    "decision_table": {
        "name": "判定表法", "en": "Decision Table",
        "description": "枚举多个条件与动作的组合，覆盖参数间的耦合关系。",
    },
    "state_transition": {
        "name": "状态转换法", "en": "State Transition Testing",
        "description": "对有状态资源验证合法跃迁与非法跃迁（重复创建、冲突等）。",
    },
    "scenario": {
        "name": "场景法", "en": "Scenario Testing",
        "description": "按基本流/备选流/异常流组织用例，覆盖真实业务路径。",
    },
    "idempotency": {
        "name": "幂等性测试", "en": "Idempotency Testing",
        "description": "同一写操作重复提交多次，验证结果与单次一致、不产生重复资源。",
    },
    "contract": {
        "name": "契约测试", "en": "Contract Testing",
        "description": "校验状态码、响应结构与字段类型符合约定，接口变更时第一时间暴露。",
    },
    "robustness": {
        "name": "鲁棒性/容错", "en": "Robustness / Error Handling",
        "description": "注入空值、null、错误类型、超长值等异常输入，验证服务不崩溃且返回可控错误。",
    },
    "security": {
        "name": "安全性测试", "en": "Security Testing",
        "description": "验证鉴权缺失、Token 失效、注入攻击、越权访问等安全边界。",
    },
    "performance": {
        "name": "性能测试", "en": "Performance Testing",
        "description": "对单次请求设定响应时间基线，作为性能回归的轻量哨兵。",
    },
}

# (case_type, 中文标签, 方法论 key, 优先级)
# case_type 名称保留历史值（normal/missing_required/...）以兼容已有用例与测试。
# ⚠️ case_no 由模板序号生成，新增模板一律追加到列表末尾，插队会让已生成用例编号漂移并重号。
BASE_CASE_TEMPLATES: list[tuple[str, str, str, str]] = [
    ("normal", "正常场景（有效等价类）", "equivalence_partitioning", "P1"),
    ("missing_required", "必填参数缺失（无效等价类）", "equivalence_partitioning", "P1"),
    ("invalid_enum", "非法枚举值（无效等价类）", "equivalence_partitioning", "P2"),
    ("boundary_min", "边界值-最小值/下界", "boundary_value", "P2"),
    ("boundary_max", "边界值-最大值/上界", "boundary_value", "P2"),
    ("boundary", "参数超长边界值", "boundary_value", "P2"),
    ("wrong_type", "参数类型错误", "robustness", "P2"),
    ("empty_value", "空字符串", "robustness", "P2"),
    ("null_value", "null 值容错", "robustness", "P3"),
    ("special_chars", "特殊字符/注入串", "security", "P3"),
    ("permission", "未携带鉴权", "security", "P1"),
    ("token_invalid", "Token 失效", "security", "P1"),
    ("idempotency", "重复提交幂等性", "idempotency", "P2"),
    ("contract_status", "成功状态码契约", "contract", "P2"),
    ("contract_schema", "响应结构契约", "contract", "P2"),
    ("response_structure", "响应结构校验", "contract", "P2"),
    ("decision_combo", "多条件组合（判定表）", "decision_table", "P3"),
    ("state_conflict", "状态冲突/非法跃迁", "state_transition", "P2"),
    ("abnormal_flow", "异常业务流（资源不存在）", "scenario", "P2"),
    ("latency", "响应时延基线", "performance", "P3"),
]

# 追加的一批：等价类划分（有效/无效类细分）与边界值分析（经典 7 点法）的细分取点。
# 均沿用「只构造候选、预期待人工确认」原则，不臆造业务规则。
EXTENDED_CASE_TEMPLATES: list[tuple[str, str, str, str]] = [
    ("eq_valid_boolean_false", "有效等价类-布尔 false", "equivalence_partitioning", "P2"),
    ("eq_valid_optional_omitted", "有效等价类-选填参数省略", "equivalence_partitioning", "P2"),
    ("eq_invalid_format", "无效等价类-格式错误", "equivalence_partitioning", "P2"),
    ("eq_invalid_negative", "无效等价类-负数", "equivalence_partitioning", "P2"),
    ("eq_invalid_zero", "无效等价类-零值", "equivalence_partitioning", "P3"),
    ("eq_invalid_whitespace", "无效等价类-纯空白字符", "equivalence_partitioning", "P3"),
    ("eq_invalid_empty_collection", "无效等价类-空集合/空对象", "equivalence_partitioning", "P3"),
    ("boundary_min_minus", "健壮边界-刚低于下界 min-1", "boundary_value", "P2"),
    ("boundary_min_plus", "边界值-刚高于下界 min+1", "boundary_value", "P2"),
    ("boundary_max_minus", "边界值-刚低于上界 max-1", "boundary_value", "P2"),
    ("boundary_max_plus", "健壮边界-刚高于上界 max+1", "boundary_value", "P2"),
    ("boundary_length_max", "字符串长度边界-上限 255", "boundary_value", "P2"),
    ("boundary_length_over", "字符串长度边界-刚超上限 256", "boundary_value", "P2"),
    ("boundary_collection_single", "集合边界-单元素", "boundary_value", "P3"),
    ("boundary_pagination", "分页边界-首页/单页上限", "boundary_value", "P2"),
    ("boundary_unicode", "多字节字符边界-中文/emoji/组合字符", "boundary_value", "P3"),
]

CASE_TEMPLATES: list[tuple[str, str, str, str]] = BASE_CASE_TEMPLATES + EXTENDED_CASE_TEMPLATES
EXTENDED_CASE_TYPES: set[str] = {t[0] for t in EXTENDED_CASE_TEMPLATES}

# 边界点基于参数推断类型与常见工程约定，不代表业务规则
INT32_MIN, INT32_MAX = -2147483648, 2147483647
STRING_BOUNDARY_MAX = 255
PAGE_SIZE_BOUNDARY = 100

WRITE_METHODS = {"POST", "PUT", "PATCH"}


def design_method_catalog() -> list[dict[str, str]]:
    """供 API 返回的方法论目录。"""
    return [
        {"key": key, **meta} for key, meta in DESIGN_METHODS.items()
    ]


def get_endpoint(db: Session, endpoint_id: int) -> ApiEndpoint:
    ep = (
        db.query(ApiEndpoint)
        .filter(ApiEndpoint.id == endpoint_id, ApiEndpoint.is_deleted.is_(False))
        .first()
    )
    if ep is None:
        raise NotFoundError("接口资产不存在")
    return ep


def typed_sample(param: ApiParameter) -> Any:
    """根据推断类型构造一个安全样本值。"""
    raw = (param.sample_value or "").strip()
    t = param.data_type
    if t == "integer":
        try:
            return int(raw)
        except ValueError:
            return 1
    if t == "number":
        try:
            return float(raw)
        except ValueError:
            return 1.0
    if t == "boolean":
        return raw.lower() in ("true", "1", "yes")
    if t == "object":
        return {}
    if t == "array":
        return []
    return raw or "string"


def boundary_points(param: ApiParameter) -> dict[str, Any]:
    """给出经典边界值取点（BVA 七点法的子集）。

    取点只依赖参数推断类型与常见工程约定（int32 / 255 字符 / 100 条分页上限），
    **不能推断业务规则**；由这些点构造的用例预期结果一律待人工确认。
    key 采用 BVA 习惯命名：min_minus / min / min_plus / zero / max_minus /
    max / max_plus / empty / single，缺失的 key 表示该类型不适用此点。
    """
    t = param.data_type
    if t == "integer":
        return {
            "min_minus": INT32_MIN - 1, "min": INT32_MIN, "min_plus": INT32_MIN + 1,
            "zero": 0, "max_minus": INT32_MAX - 1, "max": INT32_MAX,
            "max_plus": INT32_MAX + 1,
        }
    if t == "number":
        return {
            "min_minus": -1e13, "min": -1e12, "min_plus": -999999999999.0,
            "zero": 0.0, "max_minus": 999999999999.0, "max": 1e12, "max_plus": 1e13,
        }
    if t == "boolean":
        return {"min": False, "max": True, "zero": False}
    if t == "array":
        return {
            "empty": [], "single": [1], "min": [],
            "max": list(range(STRING_BOUNDARY_MAX)),
            "max_plus": list(range(STRING_BOUNDARY_MAX + 1)),
        }
    if t == "object":
        return {"empty": {}, "single": {"k": "v"}, "min": {}, "max": {"k": "v"}}
    ch = "Z"
    return {
        "min": "", "min_plus": ch, "zero": "",
        "max_minus": ch * (STRING_BOUNDARY_MAX - 1),
        "max": ch * STRING_BOUNDARY_MAX,
        "max_plus": ch * (STRING_BOUNDARY_MAX + 1),
    }


def boundary_sample(param: ApiParameter, side: str) -> Any:
    """按参数推断类型给出边界值：下界(min) / 上界(max)。仅用于构造候选，预期待确认。"""
    return boundary_points(param)["min" if side == "min" else "max"]


def path_samples(endpoint: ApiEndpoint) -> dict[str, Any]:
    """为 {id}/{uuid}/{hex} 生成占位值。"""
    params = [p for p in endpoint.parameters if not p.is_deleted]
    values: dict[str, Any] = {}
    for name in re.findall(r"\{([^}]+)\}", endpoint.path_template):
        if name in values:
            continue
        param = next((p for p in params if p.location == "path" and p.name == name), None)
        if param:
            values[name] = typed_sample(param)
        elif name == "uuid":
            values[name] = "00000000-0000-4000-8000-000000000001"
        elif name == "hex":
            values[name] = "a" * 32
        else:
            values[name] = 1
    return values


def scheme_from_flows(db: Session, endpoint: ApiEndpoint) -> str:
    flow = (
        db.query(HttpFlow)
        .filter(HttpFlow.endpoint_id == endpoint.id, HttpFlow.is_deleted.is_(False))
        .order_by(HttpFlow.created_at.desc())
        .first()
    )
    return "http" if flow and flow.protocol in ("http", "ws") else "https"


def build_request_config(endpoint: ApiEndpoint, scheme: str = "https") -> dict[str, Any]:
    params = [p for p in endpoint.parameters if not p.is_deleted]
    query = {
        p.name: p.sample_value
        for p in params
        if p.location == "query" and p.sample_value
    }
    body = {p.name: typed_sample(p) for p in params if p.location == "body"}
    path = endpoint.path_template
    for name, value in path_samples(endpoint).items():
        path = path.replace("{" + name + "}", str(value))
    return {
        "method": endpoint.method,
        "scheme": scheme,
        "host": endpoint.host,
        "path": path,
        "path_template": endpoint.path_template,
        "query": query,
        "headers": {"Content-Type": "application/json"} if body else {},
        "body_type": "json" if body else "none",
        "body": body,
    }


def expected_status_from_flows(db: Session, endpoint: ApiEndpoint) -> int:
    flow = (
        db.query(HttpFlow)
        .filter(
            HttpFlow.endpoint_id == endpoint.id,
            HttpFlow.response_status.isnot(None),
            HttpFlow.is_deleted.is_(False),
        )
        .order_by(HttpFlow.created_at.desc())
        .first()
    )
    if flow and 200 <= flow.response_status < 400:
        return flow.response_status
    return 200


def _set_param(config: dict[str, Any], param: ApiParameter, value: Any) -> None:
    """把一个参数的新值写回请求配置的对应位置。"""
    if param.location == "body":
        config.setdefault("body", {})[param.name] = value
    elif param.location == "header":
        config.setdefault("headers", {})[param.name] = str(value)
    elif param.location == "query":
        config.setdefault("query", {})[param.name] = value if isinstance(value, str) else str(value)
    # path 参数在 URL 里，边界模板不改写路径，避免生成不可路由的请求


def _first_param(params: list[ApiParameter], types: set[str] | None = None) -> ApiParameter | None:
    for p in params:
        if types is None or p.data_type in types:
            return p
    return None


def _enum_sample(param: ApiParameter) -> Any:
    """非法枚举候选值：数值取越界值，字符串取不可能出现的哨兵值。"""
    if param.data_type in ("integer", "number"):
        return -999999
    if param.data_type == "boolean":
        return "not-a-boolean"
    return "__INVALID_ENUM__"


def _param_by_name(params: list[ApiParameter], pattern: str) -> ApiParameter | None:
    """按参数名语义挑选目标参数（格式、分页等场景中用于缩小范围）。"""
    return next((p for p in params if re.search(pattern, p.name, re.I)), None)


def _drop_param(config: dict[str, Any], param: ApiParameter) -> None:
    """从请求配置中移除参数，用于「选填参数省略」有效等价类。"""
    if param.location == "body":
        config.setdefault("body", {}).pop(param.name, None)
    elif param.location == "query":
        config.setdefault("query", {}).pop(param.name, None)
    elif param.location == "header":
        config.setdefault("headers", {}).pop(param.name, None)


def _apply_extended_template(
    case_type: str,
    config: dict[str, Any],
    mutable_params: list[ApiParameter],
    assertions: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """构造「等价类 / 边界值」细分模板的请求变体。

    返回 None 表示该接口缺少适用参数（调用方应跳过），否则返回预期说明、
    设计理由与写入 request_config._design 的复核元数据。所有取点都只是
    基于推断类型与常见工程约定的候选，业务预期一律待人工确认。
    """
    int_num = _first_param(mutable_params, {"integer", "number"})
    strp = _first_param(mutable_params, {"string"})
    coll = _first_param(mutable_params, {"array", "object"})
    boolp = _first_param(mutable_params, {"boolean"})
    anyp = _first_param(mutable_params)

    def result(expected_response: str, rationale: str, design: dict[str, str]) -> dict[str, Any]:
        return {"expected_response": expected_response, "rationale": rationale, "design": design}

    def slow_guard() -> None:
        """边界取点统一加一条宽松的耗时哨兵，避免异常输入拖垮服务端。"""
        assertions.append({"type": "response_time", "op": "lt", "expected": 10000})

    # ── 等价类划分：有效等价类 ──
    if case_type == "eq_valid_boolean_false":
        if boolp is None:
            return None
        _set_param(config, boolp, False)
        return result(
            "布尔型有效等价类的另一代表值 false 应被正常接受（待确认）",
            "等价类划分要求每个有效类至少取一个代表值；布尔型恰有 true / false 两个有效类。",
            {"equivalence_class": "有效等价类 / boolean=false", "target_param": boolp.name},
        )

    if case_type == "eq_valid_optional_omitted":
        target = next(
            (p for p in mutable_params if not (p.required_confirmed or p.required_inferred)), None
        )
        if target is None:
            return None
        _drop_param(config, target)
        return result(
            f"省略选填参数 {target.name} 应走默认值并返回正常结构（待确认）",
            "选填参数缺省与显式传值属于不同的有效等价类代表场景，用于覆盖默认值路径。",
            {"equivalence_class": "有效等价类 / 选填省略", "target_param": target.name},
        )

    # ── 等价类划分：无效等价类 ──
    if case_type == "eq_invalid_format":
        target = _param_by_name(
            mutable_params, r"email|mail|phone|mobile|date|time|uuid|url|link|ip|card|code"
        ) or strp or anyp
        if target is None:
            return None
        _set_param(config, target, "not-a-valid-format@@")
        assertions[0]["expected"] = 400
        return result(
            "格式串不符合约定时预期返回参数校验错误（待确认）",
            "按参数名推断格式约束（邮箱/手机号/日期/UUID/URL 等）并取一个明显的无效格式代表值；"
            "抓包无法证明格式规则，需人工确认。",
            {"equivalence_class": "无效等价类 / 格式错误", "target_param": target.name},
        )

    if case_type == "eq_invalid_negative":
        if int_num is None:
            return None
        _set_param(config, int_num, -1)
        assertions[0]["expected"] = 400
        return result(
            "数值参数取负数时预期被拒绝或按业务规则处理（待确认）",
            "负数是与正数不同的无效等价类，金额 / 数量 / 分页等参数在此类上缺陷高发。",
            {"equivalence_class": "无效等价类 / 负数", "target_param": int_num.name},
        )

    if case_type == "eq_invalid_zero":
        if int_num is None:
            return None
        _set_param(config, int_num, 0)
        return result(
            "零值是独立等价类，需确认业务是否允许 0（待确认）",
            "0 常是判定条件（大于 0 / 大于等于 0）的分界，必须单独取点验证。",
            {"equivalence_class": "无效等价类 / 零值", "target_param": int_num.name},
        )

    if case_type == "eq_invalid_whitespace":
        target = strp or anyp
        if target is None:
            return None
        _set_param(config, target, "   \t\n  ")
        assertions[0]["expected"] = 400
        return result(
            "纯空白字符预期被校验拦截或规范化处理（待确认）",
            "纯空白与空串、正常文本属于不同等价类，常暴露 trim 缺失与判空漏洞。",
            {"equivalence_class": "无效等价类 / 纯空白字符", "target_param": target.name},
        )

    if case_type == "eq_invalid_empty_collection":
        if coll is None:
            return None
        _set_param(config, coll, [] if coll.data_type == "array" else {})
        return result(
            "空集合 / 空对象应被正确处理或返回可控提示（待确认）",
            "空集合是非空集合之外的独立等价类，可暴露遍历、批量写入等空输入分支缺陷。",
            {"equivalence_class": "无效等价类 / 空集合", "target_param": coll.name},
        )

    # ── 边界值分析：经典七点取点 ──
    bva_keys = {
        "boundary_min_minus": ("min_minus", "刚低于下界 min-1"),
        "boundary_min_plus": ("min_plus", "刚高于下界 min+1"),
        "boundary_max_minus": ("max_minus", "刚低于上界 max-1"),
        "boundary_max_plus": ("max_plus", "刚高于上界 max+1"),
    }
    if case_type in bva_keys:
        target = int_num or strp
        if target is None:
            return None
        key, point_name = bva_keys[case_type]
        points = boundary_points(target)
        if key not in points:
            return None
        _set_param(config, target, points[key])
        slow_guard()
        return result(
            f"边界点 {point_name} 应被正确处理且不出现服务端错误（待确认）",
            "边界值分析的经典取点覆盖「刚入界 / 刚越界」；边界值由推断类型与 int32、"
            "255 字符等工程约定给出，不是业务规则，需人工确认。",
            {"boundary_point": key, "point_name": point_name, "target_param": target.name},
        )

    if case_type in ("boundary_length_max", "boundary_length_over"):
        if strp is None:
            return None
        key = "max" if case_type == "boundary_length_max" else "max_plus"
        _set_param(config, strp, boundary_points(strp)[key])
        slow_guard()
        return result(
            f"字符串长度取 {STRING_BOUNDARY_MAX if key == 'max' else STRING_BOUNDARY_MAX + 1} "
            "字符（上限 / 刚超上限）应被正确处理（待确认）",
            "长度边界按「最大值、刚超过最大值」两点取；255 是常见字段长度约定，需人工确认实际约束。",
            {"boundary_point": key, "point_name": "字符串长度上界", "target_param": strp.name},
        )

    if case_type == "boundary_collection_single":
        if coll is None:
            return None
        _set_param(config, coll, boundary_points(coll)["single"])
        slow_guard()
        return result(
            "集合仅含 1 个元素时应与多元素返回一致的结构（待确认）",
            "集合边界取 0 / 1 / 上限 / 超限，单元素是最易暴露单复数响应结构不一致的点。",
            {"boundary_point": "single", "point_name": "集合单元素", "target_param": coll.name},
        )

    if case_type == "boundary_pagination":
        targets = [
            p for p in mutable_params
            if re.search(r"page|offset|limit|size|cursor", p.name, re.I)
        ]
        if not targets:
            return None
        for p in targets:
            if re.search(r"limit|size", p.name, re.I):
                value: Any = PAGE_SIZE_BOUNDARY + 1
            elif re.search(r"cursor", p.name, re.I):
                value = ""
            else:
                value = 0
            _set_param(config, p, value)
        slow_guard()
        return result(
            "分页参数处于首页 / 刚超单页上限时结果应稳定可控（待确认）",
            "分页是典型数值边界：page=0 与 limit=上限+1 覆盖下界与刚越界，"
            f"{PAGE_SIZE_BOUNDARY} 为常见单页上限约定，需人工确认。",
            {"boundary_point": "page_min/limit_max_plus", "point_name": "分页边界",
             "target_param": ",".join(p.name for p in targets)},
        )

    if case_type == "boundary_unicode":
        if strp is None:
            return None
        _set_param(config, strp, "中文测试🙂é\u0301\u200b")
        slow_guard()
        return result(
            "中文 / emoji / 组合字符等多字节内容应被正确编码与截断（待确认）",
            "字符边界不仅看长度：字节数、码点数、组合字符与零宽字符会暴露编码、截断与存储长度问题。",
            {"boundary_point": "unicode_multibyte", "point_name": "多字节字符",
             "target_param": strp.name},
        )

    return None


def generate_from_endpoint(
    db: Session, endpoint_id: int, creator: str = "system", client_type: str | None = None
) -> list[TestCase]:
    from app.services.client_profiles import merge_headers, normalize

    endpoint = get_endpoint(db, endpoint_id)
    params = [p for p in endpoint.parameters if not p.is_deleted]
    base = build_request_config(endpoint, scheme_from_flows(db, endpoint))
    base_status = expected_status_from_flows(db, endpoint)
    body_params = [p for p in params if p.location == "body"]
    other_params = [
        p for p in params
        if p.location in ("query", "path", "header")
    ]
    mutable_params = body_params + [p for p in other_params if p.location != "path"]
    is_write = endpoint.method.upper() in WRITE_METHODS

    # 收集响应 schema（契约测试用）
    resp_schema = None
    for s in endpoint.schemas:
        if not s.is_deleted and s.direction == "response" and isinstance(s.structure, dict) and s.structure:
            resp_schema = s.structure
            break

    created: list[TestCase] = []
    for index, (case_type, label, method_key, priority) in enumerate(CASE_TEMPLATES, start=1):
        case_no = f"TC-{endpoint.id:05d}-{index:03d}"
        if db.query(TestCase.id).filter(TestCase.case_no == case_no).first():
            continue

        config = json.loads(json.dumps(base))
        # 按端型注入默认请求头，让生成的用例可直接在 Android/iOS/小程序等端语义下执行
        config["headers"] = merge_headers(config.get("headers"), client_type)
        assertions: list[dict[str, Any]] = [
            {"type": "status_code", "op": "eq", "expected": base_status}
        ]
        expected_response = "与正常响应结构一致（待业务确认）"
        rationale = DESIGN_METHODS[method_key]["description"]
        design_extra: dict[str, str] = {}
        skip = False

        if case_type == "normal":
            rationale = "有效等价类的代表值，作为其它用例的对比基线。"

        elif case_type == "missing_required":
            target = next((p for p in params if p.required_confirmed or p.required_inferred), None)
            if target is None or target.location == "path":
                skip = True
            else:
                _set_param(config, target, None)
                if target.location == "body":
                    config["body"].pop(target.name, None)
                elif target.location == "query":
                    config["query"].pop(target.name, None)
                else:
                    config["headers"].pop(target.name, None)
                assertions[0]["expected"] = 400
                expected_response = "预期返回参数校验错误（待业务确认）"

        elif case_type == "invalid_enum":
            target = next((p for p in mutable_params if re.search(
                "status|type|state|sort|direction|gender", p.name, re.I)), None)
            if target is None:
                target = _first_param(mutable_params)
            if target is None:
                skip = True
            else:
                _set_param(config, target, _enum_sample(target))
                assertions[0]["expected"] = 400
                expected_response = "预期拒绝非法枚举值并返回校验错误（待确认）"

        elif case_type in ("boundary_min", "boundary_max"):
            side = "min" if case_type.endswith("min") else "max"
            target = _first_param(mutable_params, {"integer", "number", "string", "boolean", "array", "object"})
            if target is None:
                skip = True
            else:
                _set_param(config, target, boundary_sample(target, side))
                assertions.append({"type": "response_time", "op": "lt", "expected": 10000})
                expected_response = f"边界值（{'下界' if side == 'min' else '上界'}）应被正确处理（待确认）"

        elif case_type == "boundary":
            value = "A" * 1024
            target = _first_param(mutable_params)
            if target is None:
                skip = True
            else:
                _set_param(config, target, value)
                assertions.append({"type": "response_time", "op": "lt", "expected": 10000})

        elif case_type == "wrong_type":
            target = _first_param(mutable_params)
            if target is None:
                skip = True
            else:
                _set_param(config, target, {"__wrong_type__": True})
                assertions[0]["expected"] = 400
                expected_response = "预期返回参数类型错误（待业务确认）"

        elif case_type == "empty_value":
            target = _first_param(mutable_params)
            if target is None:
                skip = True
            else:
                _set_param(config, target, "")

        elif case_type == "null_value":
            target = _first_param(mutable_params)
            if target is None:
                skip = True
            else:
                _set_param(config, target, None)
                expected_response = "null 输入应返回可控错误而非 500（待确认）"

        elif case_type == "special_chars":
            value = "<script>alert('xss')</script> & ' \" \\ /"
            target = _first_param(mutable_params)
            if target is None:
                skip = True
            else:
                _set_param(config, target, value)
                assertions[0]["expected"] = 400
                expected_response = "预期拒绝或安全转义注入串（待确认）"

        elif case_type == "permission":
            config["headers"] = {
                k: v for k, v in config["headers"].items() if k.lower() != "authorization"
            }
            assertions[0]["expected"] = 401
            expected_response = "预期未授权（待业务确认）"

        elif case_type == "token_invalid":
            config["headers"]["Authorization"] = "Bearer invalid-token-for-test"
            assertions[0]["expected"] = 401
            expected_response = "预期 Token 失效（待业务确认）"

        elif case_type == "idempotency":
            if not is_write:
                skip = True
            else:
                config["headers"]["Idempotency-Key"] = "idem-generated-test-key"
                assertions.append({"type": "json_field", "path": "$", "op": "exists", "expected": True})
                expected_response = "重复提交两次应返回一致结果且不产生重复资源（待人工比对确认）"
                rationale = "同一写操作重复执行两次并比对状态码与资源标识；此处仅构造请求，需人工重复执行验证。"

        elif case_type == "contract_status":
            assertions = [
                {"type": "status_code", "op": "gte", "expected": 200},
                {"type": "status_code", "op": "lt", "expected": 300},
            ]
            expected_response = "成功响应必须落在 2xx 区间（待确认）"

        elif case_type == "contract_schema":
            if resp_schema:
                assertions.append({"type": "schema", "op": "eq", "expected": resp_schema})
                expected_response = "响应结构应符合录制到的 Schema（待确认）"
            else:
                assertions.append({"type": "json_field", "path": "$", "op": "exists", "expected": True})
                expected_response = "缺少录制 Schema，仅校验响应为 JSON（待人工补充契约）"

        elif case_type == "response_structure":
            assertions.append({"type": "json_field", "path": "$", "op": "exists", "expected": True})

        elif case_type == "decision_combo":
            targets = mutable_params[:2]
            if len(targets) < 2:
                skip = True
            else:
                for t in targets:
                    _set_param(config, t, _enum_sample(t))
                assertions[0]["expected"] = 400
                expected_response = "多条件同时取异常值时预期返回校验错误（待确认）"

        elif case_type == "state_conflict":
            if not is_write:
                skip = True
            else:
                assertions[0]["expected"] = 409
                expected_response = "重复创建/非法状态跃迁预期返回冲突（待业务确认）"

        elif case_type == "abnormal_flow":
            path_names = re.findall(r"\{([^}]+)\}", endpoint.path_template)
            if path_names:
                missing = "999999999"
                config["path"] = config["path"].replace("{" + path_names[0] + "}", missing)
                config["path"] = re.sub(r"/(\d+)(?=/|$)", "/" + missing, config["path"], count=1)
            assertions[0]["expected"] = 404
            expected_response = "访问不存在的资源预期返回 404（待确认）"

        elif case_type == "latency":
            assertions.append({"type": "response_time", "op": "lt", "expected": 3000})
            expected_response = "单次响应时间应低于基线（默认 3000ms，待确认）"

        elif case_type in EXTENDED_CASE_TYPES:
            outcome = _apply_extended_template(case_type, config, mutable_params, assertions)
            if outcome is None:
                skip = True
            else:
                expected_response = outcome["expected_response"]
                rationale = outcome["rationale"]
                design_extra = outcome["design"]

        if skip:
            continue

        # 记录设计方法论元数据：前端展示 + 人工复核依据
        config["_design"] = {
            "method": method_key,
            "method_name": DESIGN_METHODS[method_key]["name"],
            "dimension": label,
            "rationale": rationale,
            "client_type": normalize(client_type) or "web",
            **design_extra,
        }

        case = TestCase(
            case_no=case_no,
            project_id=endpoint.project_id,
            endpoint_id=endpoint.id,
            name=f"{endpoint.method} {endpoint.path_template} - {label}",
            precondition=f"接口资产 #{endpoint.id} 存在；目标环境可用",
            method=endpoint.method,
            path=config["path"],
            request_config=config,
            expected_status=assertions[0].get("expected"),
            expected_response=expected_response,
            assertions=assertions,
            priority=priority,
            case_type=case_type,
            expected_confirmed=False,
            enabled=True,
            source="generated",
            notes=f"[{DESIGN_METHODS[method_key]['name']}] {rationale}",
        )
        db.add(case)
        created.append(case)
    db.commit()
    return created
