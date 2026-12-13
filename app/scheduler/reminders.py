"""
Планировщик напоминаний.

Периодически проверяет задачи и события в БД,
отправляя напоминания владельцу в Telegram.

Анти-спам:
- каждое напоминание отправляется не чаще одного раза в OVERDUE_REMIND_HOURS
  для конкретной задачи/события (in-memory трекер, переживает пока бот запущен)
- «due soon» предупреждение отправляется один раз на задачу
"""
from __future__ import annotations

import asyncio
import json
import os
from datetime import datetime, timezone
from pathlib import Path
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
# Как часто повторять уведомление об одной и той же просрочке (часов)
_OVERDUE_REMIND_HOURS = 24
# Сколько строк показывать в одном блоке
_MAX_LINES_PER_BLOCK = 7

# --- Анти-спам трекер: ключ -> ISO время последней отправки ---
# Хранится в файле, переживает перезапуски бота
_NOTIFICATIONS_FILE = Path(os.environ.get("TAYA_DATA_DIR", "G:/Taya/data")) / "notification_tracker.json"
_overdue_last_notified: dict[str, float] = {}  # в памяти (для обратной совместимости)
_last_notified: dict[str, str] = {}  # ключ -> ISO время


def _load_notification_tracker() -> None:
    """Загружает трекер уведомлений из файла при старте."""
    global _last_notified
    try:
        if _NOTIFICATIONS_FILE.exists():
            with open(_NOTIFICATIONS_FILE, "r", encoding="utf-8") as f:
                _last_notified = json.load(f)
            logger.info("Загружен трекер уведомлений: %d записей", len(_last_notified))
    except Exception as e:
        logger.warning("Не удалось загрузить трекер уведомлений: %s", e)
        _last_notified = {}


def _save_notification_tracker() -> None:
    """Сохраняет трекер уведомлений в файл."""
    try:
        _NOTIFICATIONS_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(_NOTIFICATIONS_FILE, "w", encoding="utf-8") as f:
            json.dump(_last_notified, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.warning("Не удалось сохранить трекер уведомлений: %s", e)


def _should_notify_key(key: str, cooldown_hours: float = 24) -> bool:
    """Проверяет, можно ли отправить уведомление по ключу (учитывая cooldown)."""
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    last_iso = _last_notified.get(key)
    if last_iso is None:
        return True
    try:
        last_dt = datetime.fromisoformat(last_iso)
        now_dt = datetime.fromisoformat(now_iso)
        delta_hours = (now_dt - last_dt).total_seconds() / 3600
        return delta_hours >= cooldown_hours
    except Exception:
        return True


def _mark_notified_key(key: str) -> None:
    """Отмечает ключ как отправленный (сохраняет в файл)."""
    _last_notified[key] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    _save_notification_tracker()


def _import_local_tz() -> Any:
    """Возвращает локальный таймзона-aware объект или None."""
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(TIMEZONE)
    except Exception:
        return None


_LOCAL_TZ = _import_local_tz()


def _parse_dt(iso_str: str | None) -> datetime | None:
    """Парсит ISO-строку в aware datetime (приводит к UTC)."""
    if not iso_str:
        return None
    try:
        dt = datetime.fromisoformat(iso_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except (ValueError, TypeError):
        return None


def _fmt_datetime(iso_str: str | None) -> str:
    """Форматирует ISO-дату в 'дд.мм чч:мм' (локальная таймзона)."""
    dt = _parse_dt(iso_str)
    if dt is None:
        return "—"
    if _LOCAL_TZ is not None:
        dt = dt.astimezone(_LOCAL_TZ)
    return dt.strftime("%d.%m %H:%M")


def _fmt_due(iso_str: str | None) -> str:
    """Человеческий формат дедлайна: 'сегодня 18:00', 'завтра', 'просрочено на 2 дн.'"""
    dt = _parse_dt(iso_str)
    if dt is None:
        return "без срока"
    now = datetime.now(timezone.utc)
    if _LOCAL_TZ is not None:
        dt_local = dt.astimezone(_LOCAL_TZ)
        now_local = now.astimezone(_LOCAL_TZ)
    else:
        dt_local, now_local = dt, now

    delta = dt_local - now_local
    days = delta.total_seconds() / 86400

    if delta.total_seconds() < 0:
        if days <= -1:
            n = int(-days)
            return f"🔴 просрочено на {n} " + _plural(n, "день", "дня", "дней")
        return f"🔴 просрочено ({dt_local.strftime('%d.%m %H:%M')})"
    if dt_local.date() == now_local.date():
        return f"🟠 сегодня {dt_local.strftime('%H:%M')}"
    if (dt_local.date() - now_local.date()).days == 1:
        return f"🟡 завтра {dt_local.strftime('%H:%M')}"
    if days <= 7:
        return f"🟢 через {(dt_local.date() - now_local.date()).days} дн., {dt_local.strftime('%d.%m %H:%M')}"
    return f"🟢 {dt_local.strftime('%d.%m.%Y %H:%M')}"


def _plural(n: int, one: str, few: str, many: str) -> str:
    """Русские склонения: 1 день / 2 дня / 5 дней."""
    if 1 < n % 100 < 5 and n % 10 != 1:
        return few
    if n % 10 == 1:
        return one
    return many


def _overdue_due_too(iso_str: str | None) -> str:
    """Насколько просрочена задача (для текста уведомления)."""
    dt = _parse_dt(iso_str)
    if dt is None:
        return ""
    now = datetime.now(timezone.utc)
    delta = now - dt
    hours = delta.total_seconds() / 3600
    if hours < 24:
        return f"{int(hours)} ч назад"
    days = int(delta.total_seconds() / 86400)
    return f"{days} " + _plural(days, "день", "дня", "дней") + " назад"


def _should_notify(key: str, cooldown_hours: float = _OVERDUE_REMIND_HOURS) -> bool:
    """Анти-спам: можно ли слать уведомление по ключу ещё раз."""
    import time as _time
    now = _time.monotonic()
    last = _overdue_last_notified.get(key)
    if last is None or (now - last) >= cooldown_hours * 3600:
        _overdue_last_notified[key] = now
        return True
    return False


def _mark_notified(key: str) -> None:
    import time as _time
    _overdue_last_notified[key] = _time.monotonic()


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
                SELECT id, title, description, due_at, priority, project_id, created_at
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
                SELECT id, title, description, due_at, priority, project_id, created_at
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
    """Форматирует ISO-время для отображения (оставлено для совместимости)."""
    if not iso_str:
        return "?"
    try:
        dt = datetime.fromisoformat(iso_str)
        return dt.strftime("%H:%M")
    except (ValueError, TypeError):
        return iso_str


def _prio_emoji(priority: Any) -> str:
    """Эмодзи приоритета: 🔴 высокий, 🟡 средний, 🟢 низкий."""
    try:
        p = int(priority)
    except (TypeError, ValueError):
        return ""
    if p >= 4:
        return "🔴"
    if p == 3:
        return "🟡"
    return "🟢"


async def check_and_notify(bot) -> str | None:
    """
    Проверяет события и задачи, возвращает текст напоминания или None.

    Каждое уведомление не повторяется чаще раза в _OVERDUE_REMIND_HOURS.
    """
    messages: list[str] = []

    # --- События прямо сейчас / в ближайшие N минут ---
    events = await _get_upcoming_events(within_minutes=_REMIND_BEFORE_MINUTES)
    if events:
        lines = ["📅 <b>События прямо сейчас:</b>"]
        shown = 0
        for ev in events[:_MAX_LINES_PER_BLOCK]:
            key = f"event:{ev['id']}:{ev.get('start_at')}"
            if not _should_notify(key, cooldown_hours=12):
                continue
            time_str = _fmt_datetime(ev.get("start_at"))
            lines.append(f"• <b>{ev['title']}</b> — {time_str}")
            if ev.get("location"):
                lines.append(f"   📍 {ev['location']}")
            shown += 1
        hidden = len(events) - shown
        if hidden > 0:
            lines.append(f"<i>…и ещё {hidden}</i>")
        messages.append("\n".join(lines))

    # --- Задачи с дедлайном в ближайшие 2 часа ---
    due_tasks = await _get_due_soon_tasks(within_hours=_DUE_SOON_HOURS)
    if due_tasks:
        lines = ["⏰ <b>Скоро дедлайн:</b>"]
        for task in due_tasks[:_MAX_LINES_PER_BLOCK]:
            due_str = _fmt_due(task.get("due_at"))
            prio = _prio_emoji(task.get("priority"))
            lines.append(f"{prio} #{task['id']} {task['title']} — {due_str}")

        messages.append("\n".join(lines))

    # --- Просроченные задачи (с анти-спамом, хранится в файле) ---
    overdue = await _get_overdue_tasks()
    if overdue:
        fresh: list[str] = []
        skipped = 0
        for task in overdue[:_MAX_LINES_PER_BLOCK]:
            # Анти-спам: ключ = id+due_at, cooldown 24ч
            key = f"overdue:{task['id']}:{task.get('due_at')}"
            if not _should_notify_key(key, cooldown_hours=_OVERDUE_REMIND_HOURS):
                skipped += 1
                continue
            _mark_notified_key(key)

            due_str = _fmt_due(task.get("due_at"))
            overdue_str = _overdue_due_too(task.get("due_at"))
            created_str = _fmt_datetime(task.get("created_at"))
            prio = _prio_emoji(task.get("priority"))
            fresh.append(
                f"{prio} #{task['id']} <b>{task['title']}</b>\n"
                f"   дедлайн: {due_str} · просрочено на {overdue_str}\n"
                f"   <i>создана: {created_str}</i>"
            )
        if fresh:
            header = "🚨 <b>Просроченные задачи:</b>"
            if skipped:
                header += f" <i>(без изменений: {skipped})</i>"
            messages.append(header + "\n" + "\n".join(fresh))

    # --- Повторяющиеся события ---
    try:
        from app.database.recurring import get_due_recurring_events, advance_recurring_event
        due_recurring = await get_due_recurring_events()
        if due_recurring:
            lines = ["🔁 <b>Повторяющиеся события:</b>"]
            for ev in due_recurring[:_MAX_LINES_PER_BLOCK]:
                lines.append(f"• {ev['title']} <i>({ev['recurrence']})</i>")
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
    _load_notification_tracker()  # загружаем трекер из файла при старте
    logger.info("Scheduler: запущен (интервал %dс)", _CHECK_INTERVAL)

    while True:
        try:
            text = await check_and_notify(bot)
            if text:
                from app.utils.tg_safe import safe_send_message
                sent = await safe_send_message(bot, ADMIN_ID, text, parse_mode="HTML")
                if sent:
                    logger.info("Scheduler: отправлено напоминание")
        except asyncio.CancelledError:
            logger.info("Scheduler: остановлен")
            raise
        except Exception:
            logger.exception("Scheduler: ошибка в цикле")

        await asyncio.sleep(_CHECK_INTERVAL)