"""Keyset pagination on (sort column, id), so equal values are never skipped."""

import base64
import json
import uuid
from datetime import date, datetime

from sqlalchemy import tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError


def _encode(value: object, row_id: uuid.UUID) -> str:
    text = value.isoformat() if isinstance(value, date) else str(value)
    return base64.urlsafe_b64encode(json.dumps([text, str(row_id)]).encode()).decode()


def _decode(cursor: str, column) -> tuple[object, uuid.UUID]:
    try:
        text, row_id = json.loads(base64.urlsafe_b64decode(cursor.encode()))
        kind = column.type.python_type
        value = kind.fromisoformat(text) if kind in (date, datetime) else text
        return value, uuid.UUID(row_id)
    except (ValueError, TypeError):
        raise ApiError(422, "Invalid cursor") from None


async def paginate(session: AsyncSession, query, model, column, limit: int,
                   cursor: str | None, descending: bool = False):
    if cursor:
        after = tuple_(*_decode(cursor, column))
        key = tuple_(column, model.id)
        query = query.where(key < after if descending else key > after)
    order = (column.desc(), model.id.desc()) if descending else (column.asc(), model.id.asc())
    rows = list(await session.scalars(query.order_by(*order).limit(limit + 1)))
    more, rows = len(rows) > limit, rows[:limit]
    next_cursor = _encode(getattr(rows[-1], column.key), rows[-1].id) if more else None
    return {"items": rows, "next_cursor": next_cursor}
