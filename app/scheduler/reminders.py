"""
Планировщик напоминаний.

Периодически проверяет задачи и события в БД,
отправляя напоминания владельцу в Telegram.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

import aiosqlite

from app.core.config import ADMIN_ID, TIMEZONE
from app.core.logger import logger
from app.database.db import DB_PATH

from app.core.config import settings

# Интервал проверки (в секундах) — настраивается через .env
_CHECK_INTERVAL = settings.scheduler_check_interval
# Напоминание за N минут до события — настраивается через .env
_REMIND_BEFORE_MINUTES = settings.scheduler_remind_before_minutes
# Напоминание о задачах с дедлайном сегодня
_DUE_SOON_HOURS = 2


async def _get_upcoming_events(within_minutes: int = 30) -> list[dict[str, Any]]:
    """Возвращает события, которые начнутся в ближайшие N минут."""
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        async with aiosqlite.connect(DB_PATH) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                """
                SELECT id, title, description, start_at, location
                FROM events
                WHERE status = 'planned'
                  AND start_at IS NOT NULL
                  AND start_at <= datetime(?, ?)
                  AND start_at >= ?
                ORDER BY start_at ASC
                """,
                (f"+{within_minutes} minutes", now, now),
            )
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]
    except Exception:
        logger.exception("Scheduler: ошибка получения событий")
        return []


async def _get_overdue_tasks() -> list[dict[str, Any]]:
    """Возвращает задачи с просроченным дедлайном."""
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        async with aiosqlite.connect(DB_PATH) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                """
                SELECT id, title, description, due_at, priority, project_id
                FROM tasks
                WHERE status = 'planned'
                  AND due_at IS NOT NULL
                  AND due_at < ?
                ORDER BY due_at ASC
                LIMIT 20
                """,
                (now,),
            )
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]
    except Exception:
        logger.exception("Scheduler: ошибка получения задач")
        return []


async def _get_due_soon_tasks(within_hours: int = 2) -> list[dict[str, Any]]:
    """Возвращает задачи с дедлайном в ближайшие N часов."""
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        async with aiosqlite.connect(DB_PATH) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                """
                SELECT id, title, description, due_at, priority, project_id
                FROM tasks
                WHERE status = 'planned'
                  AND due_at IS NOT NULL
                  AND due_at <= datetime(?, ?)
                  AND due_at >= ?
                ORDER BY due_at ASC
                """,
                (f"+{within_hours} hours", now, now),
            )
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]
    except Exception:
        logger.exception("Scheduler: ошибка получения задач (due soon)")
        return []


def _format_time(iso_str: str | None) -> str:
    """Форматирует ISO-время для отображения."""
    if not iso_str:
        return "?"
    try:
        dt = datetime.fromisoformat(iso_str)
        return dt.strftime("%H:%M")
    except (ValueError, TypeError):
        return iso_str


async def check_and_notify(bot) -> str | None:
    """
    Проверяет события и задачи, возвращает текст напоминания или None.
    """
    messages: list[str] = []

    # События прямо сейчас / в ближайшие 15 минут
    events = await _get_upcoming_events(within_minutes=_REMIND_BEFORE_MINUTES)
    if events:
        lines = ["📅 Ближайшие события:"]
        for ev in events[:5]:
            time_str = _format_time(ev.get("start_at"))
            lines.append(f"  • {ev['title']} — {time_str}")
            if ev.get("location"):
                lines.append(f"    📍 {ev['location']}")
        messages.append("\n".join(lines))

    # Задачи с дедлайном в ближайшие 2 часа
    due_tasks = await _get_due_soon_tasks(within_hours=_DUE_SOON_HOURS)
    if due_tasks:
        lines = ["⏰ Задачи с дедлайном:"]
        for task in due_tasks[:5]:
            time_str = _format_time(task.get("due_at"))
            lines.append(f"  • {task['title']} — до {time_str}")
        messages.append("\n".join(lines))

    # Просроченные задачи
    overdue = await _get_overdue_tasks()
    if overdue:
        lines = ["🚨 Просроченные задачи:"]
        for task in overdue[:5]:
            time_str = _format_time(task.get("due_at"))
            lines.append(f"  • {task['title']} — было на {time_str}")
        messages.append("\n".join(lines))

    # Повторяющиеся события
    try:
        from app.database.recurring import get_due_recurring_events, advance_recurring_event
        due_recurring = await get_due_recurring_events()
        if due_recurring:
            lines = ["🔁 Повторяющиеся события:"]
            for ev in due_recurring[:5]:
                lines.append(f"  • {ev['title']} ({ev['recurrence']})")
                await advance_recurring_event(ev["id"])
            messages.append("\n".join(lines))
    except Exception:
        pass  # Не ломаем основной scheduler

    if not messages:
        return None

    return "\n\n".join(messages)


async def reminder_loop(bot) -> None:
    """
    Бесконечный цикл: раз в CHECK_INTERVAL секунд проверяет
    напоминания и отправляет их владельцу.
    """
    logger.info("Scheduler: запущен (интервал %dс)", _CHECK_INTERVAL)

    while True:
        try:
            text = await check_and_notify(bot)
            if text:
                from app.utils.tg_safe import safe_send_message
                sent = await safe_send_message(bot, ADMIN_ID, text)
                if sent:
                    logger.info("Scheduler: отправлено напоминание")
        except asyncio.CancelledError:
            logger.info("Scheduler: остановлен")
            raise
        except Exception:
            logger.exception("Scheduler: ошибка в цикле")

        await asyncio.sleep(_CHECK_INTERVAL)