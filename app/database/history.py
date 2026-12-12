"""Слой истории диалога (журнал событий)."""
from __future__ import annotations

from typing import Any

import aiosqlite

from app.database.db import DB_PATH


async def log_event(
    event_type: str,
    content: str,
    source: str = "conversation",
) -> int:
    """Добавляет событие в историю."""

    if not event_type.strip() or not content.strip():
        raise ValueError("Тип события и содержание обязательны.")

    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """
            INSERT INTO history (event_type, content, source)
            VALUES (?, ?, ?)
            """,
            (event_type, content, source),
        )

        await db.commit()
        return cursor.lastrowid


async def get_history(limit: int = 20, event_type: str | None = None) -> list[Any]:
    """Получает последние события из истории."""

    if limit < 1:
        raise ValueError("Количество записей должно быть больше нуля.")

    async with aiosqlite.connect(DB_PATH) as db:
        if event_type:
            cursor = await db.execute(
                """
                SELECT id, event_type, content, source, created_at
                FROM history
                WHERE event_type = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (event_type, limit),
            )
        else:
            cursor = await db.execute(
                """
                SELECT id, event_type, content, source, created_at
                FROM history
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            )

        return await cursor.fetchall()