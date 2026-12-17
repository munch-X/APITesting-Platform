"""通用数据访问基类：分页、筛选、排序、软删除。业务路由不直接拼装 SQL。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel
from sqlalchemy import String, asc, desc, func, or_
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.core.safe import like_contains
from app.db.base import utcnow
from app.db.models import SoftDeleteMixin

ModelType = TypeVar("ModelType")
CreateSchemaType = TypeVar("CreateSchemaType", bound=BaseModel)
UpdateSchemaType = TypeVar("UpdateSchemaType", bound=BaseModel)


def _to_dict(obj: Any) -> dict[str, Any]:
    if isinstance(obj, BaseModel):
        return obj.model_dump(exclude_unset=True)
    if isinstance(obj, dict):
        return dict(obj)
    raise TypeError("输入必须是 Pydantic 模型或 dict")


class CRUDBase(Generic[ModelType, CreateSchemaType, UpdateSchemaType]):
    def __init__(self, model: type[ModelType]) -> None:
        self.model = model

    def _column(self, name: str):
        """仅返回模型声明的真实列，避免通过 getattr 拿到任意属性/关系对象。"""
        column = getattr(self.model, name, None)
        if column is None or name not in self.model.__table__.columns:
            return None
        return column

    def get(self, db: Session, object_id: int) -> ModelType:
        obj = db.get(self.model, object_id)
        if obj is None or (hasattr(obj, "is_deleted") and obj.is_deleted):
            raise NotFoundError(f"{self.model.__tablename__} 记录不存在")
        return obj

    def find(self, db: Session, object_id: int) -> ModelType | None:
        obj = db.get(self.model, object_id)
        if obj is None or (hasattr(obj, "is_deleted") and obj.is_deleted):
            return None
        return obj

    def list(
        self,
        db: Session,
        *,
        page: int = 1,
        page_size: int = 20,
        filters: dict[str, Any] | None = None,
        keyword: str | None = None,
        keyword_fields: tuple[str, ...] = (),
        sort_by: str | None = None,
        order: str = "desc",
        extra_predicates: list[Any] | None = None,
    ) -> tuple[list[ModelType], int]:
        query = db.query(self.model)
        if hasattr(self.model, "is_deleted"):
            query = query.filter(self.model.is_deleted.is_(False))
        for key, value in (filters or {}).items():
            column = self._column(key)
            if column is None or value is None or value == "":
                continue
            if isinstance(value, (list, tuple, set)):
                query = query.filter(column.in_(list(value)))
            elif isinstance(value, bool):
                query = query.filter(column.is_(value))
            elif isinstance(value, str) and ("%" in value or "_" in value):
                # 用户传入的 LIKE 模式也做转义，通配符不会被当成 SQL 结构
                query = query.filter(column.like(value, escape="\\"))
            else:
                query = query.filter(column == value)
        if keyword and keyword_fields:
            like = like_contains(keyword)
            conds = [
                column.cast(String).like(like, escape="\\")
                for f in keyword_fields
                if (column := self._column(f)) is not None
            ]
            if conds:
                query = query.filter(or_(*conds))
        for pred in extra_predicates or []:
            query = query.filter(pred)
        total = query.with_entities(func.count()).scalar() or 0
        sort_column = self._column(sort_by) if sort_by else None
        if sort_column is None and hasattr(self.model, "created_at"):
            sort_column = self.model.created_at
        if sort_column is not None:
            query = query.order_by(desc(sort_column) if order.lower() == "desc" else asc(sort_column))
        offset = max(0, (page - 1) * page_size)
        return query.offset(offset).limit(page_size).all(), total

    def create(self, db: Session, obj_in: CreateSchemaType | dict[str, Any]) -> ModelType:
        data = _to_dict(obj_in)
        obj = self.model(**data)
        db.add(obj)
        db.commit()
        db.refresh(obj)
        return obj

    def update(
        self, db: Session, db_obj: ModelType, obj_in: UpdateSchemaType | dict[str, Any]
    ) -> ModelType:
        data = _to_dict(obj_in)
        for key, value in data.items():
            if hasattr(db_obj, key) and key not in {"id", "created_at"}:
                setattr(db_obj, key, value)
        if hasattr(db_obj, "updated_at"):
            db_obj.updated_at = utcnow()
        db.add(db_obj)
        db.commit()
        db.refresh(db_obj)
        return db_obj

    def delete(self, db: Session, db_obj: ModelType) -> ModelType:
        if isinstance(db_obj, SoftDeleteMixin):
            db_obj.is_deleted = True
            db_obj.updated_at = utcnow()
        else:
            db.delete(db_obj)
        db.commit()
        return db_obj

    def count(self, db: Session, **filters: Any) -> int:
        query = db.query(func.count()).select_from(self.model)
        if hasattr(self.model, "is_deleted"):
            query = query.filter(self.model.is_deleted.is_(False))
        for key, value in filters.items():
            column = self._column(key)
            if column is not None:
                query = query.filter(column == value)
        return int(query.scalar() or 0)
