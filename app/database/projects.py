"""Слой проектов: CRUD-операции над таблицей projects."""
from __future__ import annotations

from typing import Any

import aiosqlite

from app.database.db import DB_PATH


VALID_PROJECT_STATUSES: set[str] = {
    "planned",
    "in_progress",
    "waiting",
    "completed",
    "cancelled",
}


async def create_project(
    title: str,
    description: str | None = None,
    priority: int = 3,
    status: str = "in_progress",
) -> int:
    if not isinstance(title, str) or not title.strip():
        raise ValueError("Название проекта не может быть пустым.")

    if not 1 <= priority <= 5:
        raise ValueError("Приоритет должен быть от 1 до 5.")

    if status not in VALID_PROJECT_STATUSES:
        raise ValueError("Неизвестный статус проекта.")

    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """
            INSERT INTO projects (title, description, priority, status)
            VALUES (?, ?, ?, ?)
            """,
            (title.strip(), description, priority, status),
        )

        await db.commit()
        return cursor.lastrowid


async def get_projects(status: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row

        if status is not None:
            if status not in VALID_PROJECT_STATUSES:
                raise ValueError("Неизвестный статус проекта.")

            cursor = await db.execute(
                """
                SELECT * FROM projects
                WHERE status = ?
                ORDER BY priority ASC, updated_at DESC
                LIMIT ?
                """,
                (status, limit),
            )
        else:
            cursor = await db.execute(
                """
                SELECT * FROM projects
                ORDER BY priority ASC, updated_at DESC
                LIMIT ?
                """,
                (limit,),
            )

        return [dict(row) for row in await cursor.fetchall()]


async def get_project_by_id(project_id: int) -> dict[str, Any] | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row

        cursor = await db.execute(
            "SELECT * FROM projects WHERE id = ?",
            (project_id,),
        )

        row = await cursor.fetchone()
        return dict(row) if row else None


async def delete_project(project_id: int) -> bool:
    """Удаляет проект из базы данных."""
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("DELETE FROM projects WHERE id = ?", (project_id,))
        await db.commit()
        return cursor.rowcount > 0


async def delete_all_projects() -> int:
    """Удаляет все проекты. Возвращает количество удалённых."""
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("DELETE FROM projects")
        await db.commit()
        return cursor.rowcount


async def update_project(
    project_id: int,
    title: str | None = None,
    description: str | None = None,
    priority: int | None = None,
    status: str | None = None,
) -> bool:
    if priority is not None and not 1 <= priority <= 5:
        raise ValueError("Приоритет должен быть от 1 до 5.")

    if status is not None and status not in VALID_PROJECT_STATUSES:
        raise ValueError("Неизвестный статус проекта.")

    async with aiosqlite.connect(DB_PATH) as db:
        updates: list[str] = []
        values: list[Any] = []

        if title is not None:
            if not title.strip():
                raise ValueError("Название проекта не может быть пустым.")
            updates.append("title = ?")
            values.append(title.strip())

        if description is not None:
            updates.append("description = ?")
            values.append(description)

        if priority is not None:
            updates.append("priority = ?")
            values.append(priority)

        if status is not None:
            updates.append("status = ?")
            values.append(status)

        if not updates:
            return False

        updates.append("updated_at = CURRENT_TIMESTAMP")
        values.append(project_id)

        cursor = await db.execute(
            f"""
            UPDATE projects
            SET {", ".join(updates)}
            WHERE id = ?
            """,
            values,
        )

        await db.commit()
        return cursor.rowcount > 0