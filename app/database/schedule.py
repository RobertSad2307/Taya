"""
Работа с расписанием занятий.
"""
from __future__ import annotations

from typing import Any

import aiosqlite

from app.core.config import TIMEZONE
from app.database.db import DB_PATH

DAYS_RU = {
    1: "Понедельник",
    2: "Вторник", 
    3: "Среда",
    4: "Четверг",
    5: "Пятница",
    6: "Суббота",
    7: "Воскресенье",
}


async def add_class(
    day_of_week: int,
    start_time: str,
    end_time: str,
    subject: str,
    classroom: str | None = None,
    teacher: str | None = None,
) -> int:
    """Добавляет занятие в расписание. Возвращает ID."""
    if not 1 <= day_of_week <= 7:
        raise ValueError("День недели должен быть от 1 (Пн) до 7 (Вс).")

    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """
            INSERT INTO class_schedule (day_of_week, start_time, end_time, subject, classroom, teacher)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (day_of_week, start_time, end_time, subject, classroom, teacher),
        )
        await db.commit()
        return cursor.lastrowid


async def get_schedule(day_of_week: int | None = None) -> list[dict[str, Any]]:
    """Возвращает расписание. Если day_of_week указан — только этот день."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row

        if day_of_week is not None:
            cursor = await db.execute(
                """
                SELECT * FROM class_schedule
                WHERE day_of_week = ? AND is_active = 1
                ORDER BY start_time
                """,
                (day_of_week,),
            )
        else:
            cursor = await db.execute(
                """
                SELECT * FROM class_schedule
                WHERE is_active = 1
                ORDER BY day_of_week, start_time
                """
            )

        rows = await cursor.fetchall()
        return [dict(row) for row in rows]


async def delete_class(class_id: int) -> bool:
    """Удаляет занятие из расписания."""
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "DELETE FROM class_schedule WHERE id = ?",
            (class_id,),
        )
        await db.commit()
        return cursor.rowcount > 0


async def clear_schedule() -> int:
    """Очищает всё расписание. Возвращает количество удалённых."""
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("DELETE FROM class_schedule")
        await db.commit()
        return cursor.rowcount


async def get_today_schedule() -> list[dict[str, Any]]:
    """Возвращает расписание на сегодня."""
    from datetime import datetime
    today = datetime.now()
    day_of_week = today.isoweekday()  # 1=Пн ... 7=Вс
    return await get_schedule(day_of_week=day_of_week)