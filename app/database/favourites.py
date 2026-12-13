"""
Избранные воспоминания: быстрая пометка и список.

Использует отдельную таблицу favourites,
связанную с memories по id.
"""
from __future__ import annotations

import aiosqlite

from app.database.db import DB_PATH


async def add_favourite(memory_id: int) -> bool:
    """Помечает воспоминание как избранное."""
    async with aiosqlite.connect(DB_PATH) as db:
        # Проверяем что воспоминание существует
        cursor = await db.execute(
            "SELECT 1 FROM memories WHERE id = ? AND is_active = 1",
            (memory_id,),
        )
        if not await cursor.fetchone():
            return False

        await db.execute(
            "INSERT OR IGNORE INTO favourites (memory_id) VALUES (?)",
            (memory_id,),
        )
        await db.commit()
        return True


async def remove_favourite(memory_id: int) -> bool:
    """Убирает воспоминание из избранного."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "DELETE FROM favourites WHERE memory_id = ?",
            (memory_id,),
        )
        await db.commit()
        return True


async def get_favourites(limit: int = 20) -> list[dict]:
    """Возвращает избранные воспоминания."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            """
            SELECT m.id, m.content, m.category, m.confidence, m.created_at
            FROM favourites f
            JOIN memories m ON m.id = f.memory_id
            WHERE m.is_active = 1
            ORDER BY f.created_at DESC
            LIMIT ?
            """,
            (limit,),
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]


async def is_favourite(memory_id: int) -> bool:
    """Проверяет, является ли воспоминание избранным."""
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT 1 FROM favourites WHERE memory_id = ?",
            (memory_id,),
        )
        return await cursor.fetchone() is not None