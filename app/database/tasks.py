"""Слой задач: CRUD-операции над таблицей tasks."""
from __future__ import annotations

from typing import Any

import aiosqlite

from app.database.db import DB_PATH


VALID_STATUSES: set[str] = {
    "planned",
    "in_progress",
    "waiting",
    "completed",
    "cancelled",
}


async def create_task(
    title: str,
    description: str | None = None,
    priority: int = 3,
    due_at: str | None = None,
    project_id: int | None = None,
) -> int:
    if not title or not title.strip():
        raise ValueError("Название задачи не может быть пустым.")

    if not 1 <= priority <= 5:
        raise ValueError("Приоритет должен быть от 1 до 5.")

    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """
            INSERT INTO tasks (
                title, description, priority, due_at, project_id
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (title.strip(), description, priority, due_at, project_id),
        )

        await db.commit()
        return cursor.lastrowid


async def get_tasks(status: str | None = None, project_id: int | None = None) -> list[Any]:
    async with aiosqlite.connect(DB_PATH) as db:
        query = """
            SELECT id, title, description, status,
                   priority, due_at, created_at, project_id
            FROM tasks
            WHERE 1 = 1
        """
        values: list[Any] = []

        if status is not None:
            if status not in VALID_STATUSES:
                raise ValueError("Неизвестный статус задачи.")

            query += " AND status = ?"
            values.append(status)

        if project_id is not None:
            query += " AND project_id = ?"
            values.append(project_id)

        query += " ORDER BY priority ASC, due_at ASC"

        cursor = await db.execute(query, values)
        return await cursor.fetchall()


async def get_task_by_id(task_id: int) -> dict[str, Any] | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row

        cursor = await db.execute(
            "SELECT * FROM tasks WHERE id = ?",
            (task_id,),
        )

        row = await cursor.fetchone()
        return dict(row) if row else None


async def update_task_status(task_id: int, new_status: str) -> bool:
    if new_status not in VALID_STATUSES:
        raise ValueError("Неизвестный статус задачи.")

    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """
            UPDATE tasks
            SET status = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (new_status, task_id),
        )

        await db.commit()
        return cursor.rowcount > 0


async def delete_task(task_id: int) -> bool:
    """Удаляет задачу из базы данных."""
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        await db.commit()
        return cursor.rowcount > 0


async def delete_all_tasks() -> int:
    """Удаляет все задачи. Возвращает количество удалённых."""
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("DELETE FROM tasks")
        await db.commit()
        return cursor.rowcount


async def update_task(
    task_id: int,
    title: str | None = None,
    description: str | None = None,
    priority: int | None = None,
    due_at: str | None = None,
    project_id: int | None = None,
) -> bool:
    if priority is not None and not 1 <= priority <= 5:
        raise ValueError("Приоритет должен быть от 1 до 5.")

    async with aiosqlite.connect(DB_PATH) as db:
        updates: list[str] = []
        values: list[Any] = []

        if title is not None:
            if not title.strip():
                raise ValueError("Название задачи не может быть пустым.")
            updates.append("title = ?")
            values.append(title.strip())

        if description is not None:
            updates.append("description = ?")
            values.append(description)

        if priority is not None:
            updates.append("priority = ?")
            values.append(priority)

        if due_at is not None:
            updates.append("due_at = ?")
            values.append(due_at)

        if project_id is not None:
            updates.append("project_id = ?")
            values.append(project_id)

        if not updates:
            return False

        updates.append("updated_at = CURRENT_TIMESTAMP")
        values.append(task_id)

        query = f"""
            UPDATE tasks
            SET {", ".join(updates)}
            WHERE id = ?
        """

        cursor = await db.execute(query, values)
        await db.commit()

        return cursor.rowcount > 0