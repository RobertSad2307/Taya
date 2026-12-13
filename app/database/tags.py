"""Слой тегов для воспоминаний: many-to-many связь."""
from __future__ import annotations

import aiosqlite

from app.database.db import DB_PATH


async def get_or_create_tag(name: str) -> int:
    """Возвращает id тега, создавая при необходимости."""
    name = name.strip().lower()
    if not name:
        raise ValueError("Тег не может быть пустым")

    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("SELECT id FROM tags WHERE name = ?", (name,))
        row = await cursor.fetchone()

        if row:
            return row[0]

        cursor = await db.execute("INSERT INTO tags (name) VALUES (?)", (name,))
        await db.commit()
        return cursor.lastrowid


async def tag_memory(memory_id: int, tag_name: str) -> None:
    """Привязывает тег к воспоминанию."""
    tag_id = await get_or_create_tag(tag_name)

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR IGNORE INTO memory_tags (memory_id, tag_id) VALUES (?, ?)",
            (memory_id, tag_id),
        )
        await db.commit()


async def untag_memory(memory_id: int, tag_name: str) -> None:
    """Удаляет тег из воспоминания."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            DELETE FROM memory_tags
            WHERE memory_id = ?
              AND tag_id = (SELECT id FROM tags WHERE name = ?)
            """,
            (memory_id, tag_name.strip().lower()),
        )
        await db.commit()


async def get_memory_tags(memory_id: int) -> list[str]:
    """Возвращает список тегов воспоминания."""
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """
            SELECT t.name FROM tags t
            JOIN memory_tags mt ON mt.tag_id = t.id
            WHERE mt.memory_id = ?
            ORDER BY t.name
            """,
            (memory_id,),
        )
        rows = await cursor.fetchall()
        return [row[0] for row in rows]


async def search_by_tag(tag_name: str, limit: int = 20) -> list:
    """Ищет воспоминания по тегу."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            """
            SELECT m.id, m.content, m.category, m.confidence, m.created_at
            FROM memories m
            JOIN memory_tags mt ON mt.memory_id = m.id
            JOIN tags t ON t.id = mt.tag_id
            WHERE t.name = ?
              AND m.is_active = 1
            ORDER BY m.updated_at DESC
            LIMIT ?
            """,
            (tag_name.strip().lower(), limit),
        )
        return await cursor.fetchall()


async def get_all_tags() -> list[dict]:
    """Возвращает все теги с количеством воспоминаний."""
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """
            SELECT t.name, COUNT(mt.memory_id) as cnt
            FROM tags t
            LEFT JOIN memory_tags mt ON mt.tag_id = t.id
            LEFT JOIN memories m ON m.id = mt.memory_id AND m.is_active = 1
            GROUP BY t.id
            HAVING cnt > 0
            ORDER BY cnt DESC
            """
        )
        rows = await cursor.fetchall()
        return [{"name": row[0], "count": row[1]} for row in rows]