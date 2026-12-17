"""路由层通用依赖。"""
from __future__ import annotations

from typing import Any

from fastapi import Query


def pagination(
    page: int = Query(1, ge=1, description="页码，从 1 开始"),
    page_size: int = Query(20, ge=1, le=1000, description="每页条数（下拉全量场景上限 1000）"),
    # 只接受普通标识符；CRUDBase 还会再按模型列白名单校验，杜绝 getattr 任意属性
    sort_by: str | None = Query(None, pattern=r"^[A-Za-z_][A-Za-z0-9_]*$", description="排序字段名"),
    order: str = Query("desc", pattern="^(asc|desc)$", description="排序方向"),
) -> dict[str, Any]:
    return {"page": page, "page_size": page_size, "sort_by": sort_by, "order": order}
