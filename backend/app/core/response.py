"""统一响应封装。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class ApiResponse(BaseModel, Generic[T]):
    code: int = 0
    message: str = "ok"
    data: T | None = None
    detail: Any = None


class PageData(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int
    total_pages: int = Field(ge=0)


def ok(data: Any = None, message: str = "ok") -> dict[str, Any]:
    return {"code": 0, "message": message, "data": data, "detail": None}


def page(items: list[Any], total: int, page_no: int, page_size: int) -> dict[str, Any]:
    total_pages = (total + page_size - 1) // page_size if page_size else 0
    return ok(
        {
            "items": items,
            "total": total,
            "page": page_no,
            "page_size": page_size,
            "total_pages": total_pages,
        }
    )
