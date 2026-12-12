"""Слой событий (встречи, дедлайны, расписание)."""
from __future__ import annotations

from typing import Any

import aiosqlite

from app.database.db import DB_PATH


async def create_event(
    title: str,
    description: str | None = None,
    start_at: str | None = None,
    end_at: str | None = None,
    location: str | None = None,
    source: str = "conversation",
) -> int:
    """Создаёт новое событие в базе данных."""

    if not title or not title.strip():
        raise ValueError("Название события не может быть пустым")

    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """
            INSERT INTO events (
                title, description, start_at,
                end_at, location, source
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                title.strip(),
                description,
                start_at,
                end_at,
                location,
                source,
            ),
        )

        await db.commit()
        return cursor.lastrowid


async def get_events(limit: int = 50) -> list[dict[str, Any]]:
    """Возвращает последние события."""

    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row

        cursor = await db.execute(
            """
            SELECT * FROM events
            ORDER BY
                CASE WHEN start_at IS NULL THEN 1 ELSE 0 END,
                start_at ASC
            LIMIT ?
            """,
            (limit,),
        )

        rows = await cursor.fetchall()
        return [dict(row) for row in rows]