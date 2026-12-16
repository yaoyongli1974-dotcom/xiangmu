"""Offset pagination helpers (page/page_size + total) with an optional cursor."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Query
from pydantic import BaseModel, ConfigDict

from app.core.config import settings


@dataclass(frozen=True, slots=True)
class PageParams:
    page: int = 1
    page_size: int = 20

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size

    @property
    def limit(self) -> int:
        return self.page_size


def pagination_params(
    page: int = Query(1, ge=1, le=100000),
    page_size: int = Query(20, ge=1, le=settings.max_page_size),
) -> PageParams:
    return PageParams(page=page, page_size=page_size)


class Page[T](BaseModel):
    model_config = ConfigDict(from_attributes=True)

    items: list[T]
    page: int
    page_size: int
    total: int
    next_cursor: str | None = None


def build_page[T](
    items: list[T], total: int, params: PageParams, *, next_cursor: str | None = None
) -> Page[T]:
    return Page[T](
        items=items,
        page=params.page,
        page_size=params.page_size,
        total=total,
        next_cursor=next_cursor,
    )
