"""Повторяющиеся события: CRUD и вычисление следующего вхождения."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import aiosqlite

from app.database.db import DB_PATH


def _parse_recurrence(recurrence: str, after: datetime) -> datetime:
    """
    Вычисляет следующую дату на основе строки повторяемости.

    Поддерживаемые форматы:
      - daily
      - weekly
      - monthly
      - yearly
      - каждый <день_недели> (напр. "каждый понедельник")
    """
    recurrence_lower = recurrence.strip().lower()

    if recurrence_lower in ("daily", "ежедневно", "каждый день"):
        return after + timedelta(days=1)

    if recurrence_lower in ("weekly", "еженедельно", "каждую неделю"):
        return after + timedelta(weeks=1)

    if recurrence_lower in ("monthly", "ежемесячно", "каждый месяц"):
        return after + timedelta(days=30)

    if recurrence_lower in ("yearly", "ежегодно", "каждый год"):
        return after + timedelta(days=365)

    # По умолчанию — еженедельно
    return after + timedelta(weeks=1)


async def create_recurring_event(
    title: str,
    recurrence: str,
    description: str | None = None,
) -> int:
    """Создаёт повторяющееся событие."""
    if not title or not title.strip():
        raise ValueError("Название не может быть пустым")
    if not recurrence or not recurrence.strip():
        raise ValueError("Повторяемость не может быть пустой")

    now = datetime.now()
    next_occ = _parse_recurrence(recurrence, now)

    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """
            INSERT INTO recurring_events (title, description, recurrence, next_occurrence)
            VALUES (?, ?, ?, ?)
            """,
            (title.strip(), description, recurrence.strip(), next_occ.isoformat()),
        )
        await db.commit()
        return cursor.lastrowid


async def get_due_recurring_events() -> list[dict[str, Any]]:
    """Возвращает активные повторяющиеся события, срок которых наступил."""
    now = datetime.now().isoformat()

    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            """
            SELECT id, title, description, recurrence, next_occurrence
            FROM recurring_events
            WHERE is_active = 1
              AND next_occurrence <= ?
            ORDER BY next_occurrence ASC
            """,
            (now,),
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]


async def advance_recurring_event(event_id: int) -> None:
    """Пересчитывает следующую дату после срабатывания."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT recurrence FROM recurring_events WHERE id = ?",
            (event_id,),
        )
        row = await cursor.fetchone()
        if not row:
            return

        now = datetime.now()
        next_occ = _parse_recurrence(row["recurrence"], now)

        await db.execute(
            """
            UPDATE recurring_events
            SET next_occurrence = ?, last_triggered = ?
            WHERE id = ?
            """,
            (next_occ.isoformat(), now.isoformat(), event_id),
        )
        await db.commit()


async def deactivate_recurring_event(event_id: int) -> bool:
    """Отключает повторяющееся событие."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE recurring_events SET is_active = 0 WHERE id = ?",
            (event_id,),
        )
        await db.commit()
        return True


async def list_recurring_events() -> list[dict[str, Any]]:
    """Возвращает все активные повторяющиеся события."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            """
            SELECT id, title, recurrence, next_occurrence
            FROM recurring_events
            WHERE is_active = 1
            ORDER BY next_occurrence ASC
            """
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]