"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None


class EntryPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class ActionPayload(BaseModel):
    action: str
    remark: str | None = None
    # 值班动作的操作上下文：值班员/班组用于签收归属与交割单留痕。
    operator: str | None = None
    crew: str | None = None
    received_at: str | None = None


class StocktakeOpenPayload(BaseModel):
    supply_station_id: int
    material: str
    counted_quantity: int = Field(ge=0)
    crew: str | None = None
    operator: str | None = None
    remark: str | None = None


class StocktakeClosePayload(BaseModel):
    operator: str | None = None
    crew: str | None = None


class ReceiptPayload(BaseModel):
    material_alloc_id: int
    crew: str | None = None
    operator: str | None = None
    received_at: str | None = None
    remark: str | None = None
