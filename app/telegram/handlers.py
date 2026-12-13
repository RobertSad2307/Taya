"""Telegram-хендлеры: приём сообщений от владельца."""
from __future__ import annotations

import difflib
import json
import time
from datetime import datetime

from aiogram import Router, BaseMiddleware
from aiogram.types import Message, Update

from app.core.config import ADMIN_ID
from app.core.logger import logger
from app.services.message_batcher import MessageBatcher
from app.services.message_processor import get_pending_count

router = Router()
batcher = MessageBatcher(delay=2.5)

# Полный список команд для подсказок при опечатках
_ALL_COMMANDS = [
    "/status", "/help", "/tasks", "/projects", "/events", "/export",
    "/import", "/add", "/done", "/search", "/forget", "/stats",
    "/backup", "/ping", "/tags", "/tag", "/findtag", "/recurring",
    "/repeat", "/summary", "/del_all_tasks", "/del_task", "/del_all_projects",
    "/del_project", "/schedule", "/schedule_add", "/class", "/del_class",
    "/clear_schedule", "/cancel", "/menu", "/stop",
]


def _normalize_command(text: str) -> str:
    """Нормализует слеш-команду: strip + lower, убирает @botname.

    Применяется только если текст начинается со /. Обычные сообщения
    не трогаются — возвращаются как есть.
    """
    t = text.strip()
    # Telegram иногда отдаёт команду с невидимыми символами — чистим
    t = t.replace("\u200b", "").replace("\u00a0", " ")
    if not t.startswith("/"):
        return t
    # Убираем хвост вида /команда@botname (если есть)
    first_word = t.split(" ", 1)[0]
    if "@" in first_word:
        t = first_word.split("@", 1)[0] + t[len(first_word):]
    return t.lower()


def _suggest_command(name: str) -> str | None:
    """Подбирает ближайшую известную команду при опечатке."""
    matches = difflib.get_close_matches(name, _ALL_COMMANDS, n=1, cutoff=0.6)
    return matches[0] if matches else None


class TimingMiddleware(BaseMiddleware):
    """Логирует время обработки каждого сообщения."""

    async def __call__(self, handler, event, data):
        start = time.monotonic()
        try:
            return await handler(event, data)
        finally:
            elapsed = (time.monotonic() - start) * 1000
            if elapsed > 5000:
                logger.warning("Медленная обработка: %.0fms", elapsed)


router.message.middleware(TimingMiddleware())

# Простой uptime tracker
_start_time: float = time.monotonic()
_message_count: int = 0
_import_mode: bool = False
_pending_input_mode: str | None = None  # режим ожидания ввода от inline-кнопок

# --- Пошаговый визард добавления расписания ---
# Состояние: {"step": int, "day": int|None, "time": str|None}
# Шаги: 1=выбор дня (inline-кнопки), 2=выбор времени (inline-кнопки),
#       3=название предмета (текст), 4=аудитория (текст), 5=преподаватель (текст)
_schedule_wizard: dict | None = None

WIZARD_TIME_SLOTS = ["08:00", "09:00", "10:00", "11:00", "12:00", "13:00"]


def _start_schedule_wizard() -> None:
    """Запускает визард добавления расписания с нуля."""
    global _schedule_wizard
    _schedule_wizard = {"step": 1, "day": None, "time": None}


def _reset_schedule_wizard() -> None:
    """Сбрасывает состояние визарда."""
    global _schedule_wizard
    _schedule_wizard = None


def schedule_wizard_active() -> bool:
    """Активен ли сейчас визард расписания."""
    return _schedule_wizard is not None


@router.message()
async def receive_message(message: Message) -> None:
    user = message.from_user

    if user is None:
        return

    if message.chat.type != "private":
        return

    if user.id != ADMIN_ID:
        logger.warning("Отклонён посторонний пользователь: %s", user.id)
        return

    global _import_mode, _pending_input_mode, _message_count

    # Команды диагностики, помощи и быстрого управления.
    # Команда нормализуется (lower/strip, слеш необязателен,
    # срезается @botname), чтобы опечатки не ломали выполнение.
    if message.text:
        stripped = _normalize_command(message.text)
        handled = True
        if stripped == "/cancel":
            _pending_input_mode = None
            _reset_schedule_wizard()
            await message.answer("❌ Отменено.")
        elif stripped == "/stop":
            await handle_stop_command(message)
        elif stripped == "/status":
            await handle_status_command(message)
        elif stripped == "/help":
            await handle_help_command(message)
        elif stripped == "/tasks":
            await handle_tasks_command(message)
        elif stripped == "/projects":
            await handle_projects_command(message)
        elif stripped == "/events":
            await handle_events_command(message)
        elif stripped == "/export":
            await handle_export_command(message)
        elif stripped == "/import":
            await handle_import_command(message)
        elif stripped.startswith("/add "):
            await handle_add_task_command(message, stripped[5:].strip())
        elif stripped.startswith("/done "):
            await handle_done_command(message, stripped[6:].strip())
        elif stripped.startswith("/search "):
            await handle_search_command(message, stripped[8:].strip())
        elif stripped.startswith("/forget "):
            await handle_forget_command(message, stripped[8:].strip())
        elif stripped == "/stats":
            await handle_stats_command(message)
        elif stripped == "/backup":
            await handle_backup_command(message)
        elif stripped == "/ping":
            await message.answer("🏓 Pong!")
        elif stripped == "/tags":
            await handle_tags_command(message)
        elif stripped.startswith("/remember "):
            await handle_remember_command(message, stripped[10:].strip())
        elif stripped.startswith("/tag "):
            await handle_tag_command(message, stripped[5:].strip())
        elif stripped.startswith("/findtag "):
            await handle_findtag_command(message, stripped[9:].strip())
        elif stripped == "/recurring":
            await handle_recurring_command(message)
        elif stripped.startswith("/repeat "):
            await handle_repeat_command(message, stripped[8:].strip())
        elif stripped == "/summary":
            await handle_summary_command(message)
        elif stripped == "/del_all_tasks":
            await handle_delete_all_tasks_command(message)
        elif stripped.startswith("/del_task "):
            await handle_delete_task_command(message, stripped[10:].strip())
        elif stripped == "/del_all_projects":
            await handle_delete_all_projects_command(message)
        elif stripped.startswith("/del_project "):
            await handle_delete_project_command(message, stripped[13:].strip())
        elif stripped == "/schedule":
            await handle_schedule_command(message)
        elif stripped.startswith("/schedule_add") or stripped.startswith("/class"):
            # /class и /schedule_add — один и тот же парсер
            if stripped.startswith("/class"):
                await handle_add_schedule_command(message, stripped[7:].strip())
            else:
                await handle_add_schedule_command(message, stripped[14:].strip())
        elif stripped == "/del_class":
            await handle_delete_class_command(message)
        elif stripped == "/clear_schedule":
            await handle_clear_schedule_command(message)
        elif stripped.startswith("/"):
            # Неизвестная команда — подсказываем ближайшую известную
            suggestion = _suggest_command(stripped)
            if suggestion:
                await message.answer(
                    f"🤔 Команды `{stripped}` не знаю. "
                    f"Возможно, ты имел в виду {suggestion}?\n"
                    f"Полный список — /help", parse_mode="Markdown"
                )
            else:
                await message.answer(
                    "🤔 Не поняла команду. Список доступных команд — /help"
                )
        else:
            handled = False
        if handled:
            return

    # Обработка файла в режиме импорта
    if message.document and _import_mode:
        _import_mode = False
        await handle_import_file(message)
        return

    # Режимы ожидания ввода (установлены inline-кнопками меню)
    if _pending_input_mode and message.text:
        mode = _pending_input_mode
        _pending_input_mode = None  # сбрасываем сразу — одноразовый режим
        text = message.text.strip()
        if mode == "add_task":
            await handle_add_task_command(message, text)
        elif mode == "done_task":
            await handle_done_command(message, text)
        elif mode == "search":
            await handle_search_command(message, text)
        elif mode == "forget":
            await handle_forget_command(message, text)
        elif mode == "remember":
            await handle_remember_command(message, text)
        elif mode == "repeat_event":
            await handle_repeat_command(message, text)
        elif mode == "import":
            _import_mode = True
            await message.answer(
                "📥 Режим импорта включён.\n"
                "Отправь JSON-файл экспорта следующим сообщением."
            )
        elif mode == "delete_task":
            await handle_delete_task_command(message, text)
        elif mode == "delete_project":
            await handle_delete_project_command(message, text)
        elif mode == "add_schedule":
            await handle_add_schedule_command(message, text)
        return

    # Пошаговый визард расписания: текстовые шаги (предмет → аудитория → преподаватель)
    if _schedule_wizard is not None and message.text:
        await _advance_schedule_wizard(message)
        return

    if not message.text:
        await message.answer(
            "Пока я принимаю только текстовые сообщения."
        )
        return

    _message_count += 1
    logger.info("Получено новое сообщение от владельца (#%d)", _message_count)

    await batcher.add_message(message)


async def handle_help_command(message: Message) -> None:
    """Команда /help — список доступных команд."""
    help_text = (
        "🤖 Привет, я Тая!\n\n"
        "Просто напиши мне что-нибудь — я отвечу.\n\n"
        "Доступные команды:\n"
        "• /status — диагностика бота\n"
        "• /help — эта справка\n"
        "• /tasks — список активных задач\n"
        "• /projects — список активных проектов\n"
        "• /events — ближайшие события\n"
        "• /export — выгрузка всех данных в JSON\n"
        "• /import — восстановление из файла экспорта (пришли файл)\n"
        "• /add <название> — быстрое добавление задачи\n"
        "• /done <id> — завершить задачу\n"
        "• /search <запрос> — поиск в воспоминаниях\n"
        "• /forget <id> — удалить воспоминание\n"
        "• /stats — статистика по базе данных\n"
        "• /backup — бэкап базы данных\n"
        "• /remember <факт> — вручную сохранить в память\n"
        "• /ping — быстрая проверка\n"
        "• /tags — список тегов памяти\n"
        "• /tag <id> <тег> — тегировать воспоминание\n"
        "• /findtag <тег> — поиск воспоминаний по тегу\n"
        "• /schedule — расписание занятий\n"
        "• /schedule_add [день] [время] [предмет] — добавить занятие (текстом)\n"
        "• /class [день] [время] [предмет] [аудитория] [преп] — то же самое\n"
        "• /del_class — удалить занятие по ID\n"
        "• /clear_schedule — очистить всё расписание\n"
        "• /cancel — отменить ввод\n"
        "• /recurring — список повторяющихся событий\n"
        "• /repeat <название> — создать повторяющееся событие\n"
        "• /summary — краткая сводка по проектам и задачам\n"
        "• /del_task <id> — удалить задачу\n"
        "• /del_all_tasks — удалить ВСЕ задачи\n"
        "• /del_project <id> — удалить проект\n"
        "• /del_all_projects — удалить ВСЕ проекты\n"
        "• /schedule — твоё расписание занятий на неделю\n"
        "• /schedule_add — добавить занятие в расписание\n"
        "• /cancel — отменить текущий режим ввода\n"
        "• /menu — показать меню с кнопками\n"
        "• /stop — завершить все процессы бота\n\n"
        "Что я умею:\n"
        "• Отвечать на вопросы\n"
        "• Запоминать информацию о тебе\n"
        "• Управлять задачами и проектами\n"
        "• Работать с файлами в рабочей папке\n"
        "• Напоминать о событиях и дедлайнах"
    )
    await message.answer(help_text)


async def handle_tasks_command(message: Message) -> None:
    """Команда /tasks — быстрый список активных задач."""
    from app.database.tasks import get_tasks

    tasks = await get_tasks()
    active = [t for t in tasks if t[3] in ("planned", "in_progress", "waiting")]

    if not active:
        await message.answer("📝 Активных задач нет. Отдыхай!")
        return

    lines = ["📝 Активные:"]
    for t in active[:15]:
        # t = (id, title, description, status, priority, due_at, created_at, project_id)
        due = f" — до {t[5]}" if t[5] else ""
        lines.append(f"  {t[0]}. {t[1]}{due}")

    if len(active) > 15:
        lines.append(f"  ... и ещё {len(active) - 15}")

    await message.answer("\n".join(lines))


async def handle_add_task_command(message: Message, title: str) -> None:
    """Команда /add <название> — быстрое добавление задачи."""
    from app.database.tasks import create_task

    if not title:
        await message.answer("Использование: /add <название задачи>")
        return

    task_id = await create_task(title=title, priority=3)
    await message.answer(f"✅ Задача #{task_id} добавлена: {title}")


async def handle_delete_task_command(message: Message, task_id_str: str) -> None:
    """Команда /del_task <id> — удалить задачу из базы данных."""
    from app.database.tasks import delete_task

    if not task_id_str:
        await message.answer("Использование: /del_task <id задачи>")
        return

    try:
        task_id = int(task_id_str)
    except ValueError:
        await message.answer("ID задачи должен быть числом. Пример: /del_task 5")
        return

    deleted = await delete_task(task_id)
    if deleted:
        await message.answer(f"🗑 Задача #{task_id} удалена из базы.")
    else:
        await message.answer(f"🤔 Задача #{task_id} не найдена.")


async def handle_delete_all_tasks_command(message: Message) -> None:
    """Команда /del_all_tasks — удалить все задачи."""
    from app.database.tasks import delete_all_tasks

    count = await delete_all_tasks()
    if count > 0:
        await message.answer(f"🗑 Удалено задач: <b>{count}</b>\nТеперь база чиста! ✨", parse_mode="HTML")
    else:
        await message.answer("🤷 Задач и так нет — удалять нечего.")


async def handle_delete_project_command(message: Message, project_id_str: str) -> None:
    """Команда /del_project <id> — удалить проект."""
    from app.database.projects import delete_project

    if not project_id_str:
        await message.answer("Использование: /del_project <id проекта>")
        return

    try:
        project_id = int(project_id_str)
    except ValueError:
        await message.answer("ID проекта должен быть числом. Пример: /del_project 3")
        return

    deleted = await delete_project(project_id)
    if deleted:
        await message.answer(f"🗑 Проект #{project_id} удалён из базы.")
    else:
        await message.answer(f"🤔 Проект #{project_id} не найден.")


async def handle_delete_all_projects_command(message: Message) -> None:
    """Команда /del_all_projects — удалить все проекты."""
    from app.database.projects import delete_all_projects

    count = await delete_all_projects()
    if count > 0:
        await message.answer(f"🗑 Удалено проектов: <b>{count}</b>\nТеперь база чиста! ✨", parse_mode="HTML")
    else:
        await message.answer("🤷 Проектов и так нет — удалять нечего.")


async def handle_done_command(message: Message, task_id_str: str) -> None:
    """Команда /done <id> — быстрое завершение задачи."""
    from app.database.tasks import update_task_status, get_task_by_id

    if not task_id_str:
        await message.answer("Использование: /done <id задачи>")
        return

    try:
        task_id = int(task_id_str)
    except ValueError:
        await message.answer("ID задачи должен быть числом. Пример: /done 5")
        return

    task = await get_task_by_id(task_id)
    if task is None:
        await message.answer(f"Задача #{task_id} не найдена.")
        return

    updated = await update_task_status(task_id, "completed")
    if updated:
        await message.answer(f"✅ Задача #{task_id} завершена: {task['title']}")
    else:
        await message.answer(f"Не удалось завершить задачу #{task_id}.")


async def handle_projects_command(message: Message) -> None:
    """Команда /projects — список активных проектов."""
    from app.database.projects import get_projects

    projects = await get_projects()
    active = [p for p in projects if p["status"] in ("planned", "in_progress", "waiting")]

    if not active:
        await message.answer("📁 Активных проектов нет.")
        return

    lines = ["📁 Активные проекты:"]
    for p in active[:15]:
        prio = "🔴" if p["priority"] >= 4 else "🟡" if p["priority"] == 3 else "🟢"
        lines.append(f"  {prio} #{p['id']} {p['title']} ({p['status']})")

    if len(active) > 15:
        lines.append(f"  ... и ещё {len(active) - 15}")

    await message.answer("\n".join(lines))


async def handle_events_command(message: Message) -> None:
    """Команда /events — ближайшие события."""
    from app.database.events import get_events

    events = await get_events(limit=100)

    # Показываем будущие события (start_at в будущем или NULL)
    now = datetime.now().isoformat(timespec="seconds")
    upcoming = [e for e in events if e["start_at"] is None or e["start_at"] >= now]

    if not upcoming:
        await message.answer("📅 Ближайших событий нет.")
        return

    lines = ["📅 Ближайшие события:"]
    for e in upcoming[:10]:
        when = e["start_at"] or "без даты"
        loc = f" — {e['location']}" if e.get("location") else ""
        lines.append(f"  • {when}: {e['title']}{loc}")

    if len(upcoming) > 10:
        lines.append(f"  ... и ещё {len(upcoming) - 10}")

    await message.answer("\n".join(lines))


async def handle_export_command(message: Message) -> None:
    """Команда /export — выгрузка всех данных в JSON-файл."""
    import aiosqlite
    from app.database.db import DB_PATH

    try:
        async with aiosqlite.connect(DB_PATH) as db:
            db.row_factory = aiosqlite.Row

            export_data: dict = {"exported_at": datetime.now().isoformat()}

            for table in ("memories", "tasks", "projects", "events"):
                cursor = await db.execute(f"SELECT * FROM {table}")
                rows = await cursor.fetchall()
                export_data[table] = [dict(row) for row in rows]

        filename = f"taya_export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        filepath = f"G:/Taya/workspace/{filename}"

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(export_data, f, ensure_ascii=False, indent=2)

        counts = {t: len(v) for t, v in export_data.items() if t != "exported_at"}
        counts_str = ", ".join(f"{t}: {n}" for t, n in counts.items())

        from aiogram.types import FSInputFile
        await message.answer_document(
            FSInputFile(filepath),
            caption=f"📦 Экспорт данных\n{counts_str}",
        )
    except Exception as e:
        logger.exception("Ошибка экспорта")
        await message.answer(f"❌ Ошибка экспорта: {e}")


async def handle_import_command(message: Message) -> None:
    """Команда /import — восстановление данных из JSON-экспорта.

    Пользователь должен прислать файл экспорта следующим сообщением.
    """
    import app.telegram.handlers as _self_module
    _self_module._import_mode = True
    await message.answer(
        "📥 Отправь мне JSON-файл экспорта следующим сообщением, и я восстановлю данные."
    )


async def handle_summary_command(message: Message) -> None:
    """Команда /summary — краткая сводка по задачам и проектам."""
    from app.database.tasks import get_tasks
    from app.database.projects import get_projects
    from app.database.events import get_events

    tasks = await get_tasks()
    projects = await get_projects()
    events = await get_events(limit=50)

    active_tasks = [t for t in tasks if (t[3] if isinstance(t, (tuple, list)) else t.get("status")) in ("planned", "in_progress", "waiting")]
    active_projects = [p for p in projects if p["status"] in ("planned", "in_progress", "waiting")]

    # События на сегодня
    from datetime import datetime
    today = datetime.now().strftime("%Y-%m-%d")
    today_events = [e for e in events if e.get("start_at", "")[:10] == today]

    lines = [
        "📋 Сводка Таи:",
        f"  📝 Активных задач: {len(active_tasks)}",
        f"  📁 Активных проектов: {len(active_projects)}",
        f"  📅 Событий сегодня: {len(today_events)}",
    ]

    if active_projects:
        lines.append("\n  Проекты:")
        for p in active_projects[:5]:
            lines.append(f"    • {p['title']}")

    if today_events:
        lines.append("\n  Сегодня:")
        for e in today_events[:5]:
            lines.append(f"    • {e['title']}")

    await message.answer("\n".join(lines))


async def handle_recurring_command(message: Message) -> None:
    """Команда /recurring — список повторяющихся событий."""
    from app.database.recurring import list_recurring_events

    events = await list_recurring_events()

    if not events:
        await message.answer("🔁 Повторяющихся событий нет.")
        return

    lines = ["🔁 Повторяющиеся события:"]
    for ev in events[:15]:
        lines.append(f"  #{ev['id']} {ev['title']} ({ev['recurrence']}) → {ev['next_occurrence'][:10]}")

    await message.answer("\n".join(lines))


async def handle_repeat_command(message: Message, args: str) -> None:
    """Команда /repeat <название> — создать повторяющееся событие."""
    from app.database.recurring import create_recurring_event

    if not args:
        await message.answer("Использование: /repeat <название>\nПример: /repeat зарядка daily")
        return

    # Пытаемся разделить название и повторяемость
    parts = args.rsplit(maxsplit=1)
    if len(parts) == 2 and parts[1].lower() in (
        "daily", "weekly", "monthly", "yearly",
        "ежедневно", "еженедельно", "ежемесячно", "ежегодно",
    ):
        title, recurrence = parts
    else:
        title = args
        recurrence = "weekly"  # по умолчанию

    try:
        event_id = await create_recurring_event(title=title, recurrence=recurrence)
        await message.answer(f"🔁 Повторяющееся событие #{event_id} создано: {title} ({recurrence})")
    except Exception as e:
        await message.answer(f"❌ Ошибка: {e}")


async def handle_findtag_command(message: Message, tag_name: str) -> None:
    """Команда /findtag <тег> — поиск воспоминаний по тегу."""
    from app.database.tags import search_by_tag

    if not tag_name:
        await message.answer("Использование: /findtag <тег>")
        return

    results = await search_by_tag(tag_name, limit=10)

    if not results:
        await message.answer(f"🏷 По тегу \"{tag_name}\" ничего не найдено.")
        return

    lines = [f"🏷 Тег \"{tag_name}\": {len(results)} записей"]
    for row in results[:10]:
        if hasattr(row, "keys"):
            mem_id = row["id"]
            content = row["content"]
        else:
            mem_id = row[0]
            content = row[1]
        lines.append(f"  #{mem_id}: {content[:80]}")

    await message.answer("\n".join(lines))


async def handle_tag_command(message: Message, args: str) -> None:
    """Команда /tag <id> <тег> — тегирование воспоминания."""
    from app.database.tags import tag_memory

    parts = args.split(maxsplit=1)
    if len(parts) < 2:
        await message.answer("Использование: /tag <id> <тег>")
        return

    try:
        mem_id = int(parts[0])
    except ValueError:
        await message.answer("ID должен быть числом.")
        return

    tag_name = parts[1].strip()
    if not tag_name:
        await message.answer("Тег не может быть пустым.")
        return

    try:
        await tag_memory(mem_id, tag_name)
        await message.answer(f"🏷 Тег \"{tag_name}\" привязан к воспоминанию #{mem_id}")
    except Exception as e:
        await message.answer(f"❌ Ошибка: {e}")


async def handle_tags_command(message: Message) -> None:
    """Команда /tags — список тегов и их количество."""
    from app.database.tags import get_all_tags

    tags = await get_all_tags()

    if not tags:
        await message.answer("🏷 Тегов пока нет.")
        return

    lines = ["🏷 Теги памяти:"]
    for t in tags[:20]:
        lines.append(f"  {t['name']}: {t['count']} записей")

    if len(tags) > 20:
        lines.append(f"  ... и ещё {len(tags) - 20}")

    await message.answer("\n".join(lines))


async def handle_remember_command(message: Message, content: str) -> None:
    """Команда /remember <факт> — ручное сохранение в память."""
    from app.database.memory import save_memory

    if not content:
        await message.answer("Использование: /remember <что запомнить>")
        return

    try:
        mem_id = await save_memory(content=content, category="manual", confidence=1.0, source="command")
        await message.answer(f"🧠 Запомнила! ID: #{mem_id}")
    except Exception as e:
        await message.answer(f"❌ Ошибка: {e}")


async def handle_backup_command(message: Message) -> None:
    """Команда /backup — бэкап SQLite базы данных."""
    import aiosqlite
    import shutil
    from pathlib import Path
    from datetime import datetime
    from app.database.db import DB_PATH
    from aiogram.types import FSInputFile

    try:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = Path(f"G:/Taya/data/backup_{timestamp}.db")

        # Используем SQLite backup API для консистентности
        async with aiosqlite.connect(DB_PATH) as source:
            async with aiosqlite.connect(str(backup_path)) as dest:
                await source.execute("VACUUM INTO ?", [str(backup_path)])

        size_kb = backup_path.stat().st_size / 1024
        await message.answer_document(
            FSInputFile(str(backup_path)),
            caption=f"💾 Бэкап БД ({size_kb:.1f} KB)",
        )
    except Exception as e:
        logger.exception("Ошибка бэкапа")
        await message.answer(f"❌ Ошибка бэкапа: {e}")


async def handle_stats_command(message: Message) -> None:
    """Команда /stats — статистика по базе данных."""
    import aiosqlite
    from app.database.db import DB_PATH

    try:
        async with aiosqlite.connect(DB_PATH) as db:
            stats_lines = ["📊 Статистика базы данных:"]

            # Воспоминания по категориям
            cursor = await db.execute(
                "SELECT category, COUNT(*) as cnt FROM memories WHERE is_active = 1 GROUP BY category ORDER BY cnt DESC"
            )
            rows = await cursor.fetchall()
            if rows:
                stats_lines.append("\n🧠 Воспоминания:")
                for row in rows:
                    stats_lines.append(f"  {row[0]}: {row[1]}")

            # Задачи по статусам
            cursor = await db.execute(
                "SELECT status, COUNT(*) as cnt FROM tasks GROUP BY status ORDER BY cnt DESC"
            )
            rows = await cursor.fetchall()
            if rows:
                stats_lines.append("\n📝 Задачи:")
                for row in rows:
                    stats_lines.append(f"  {row[0]}: {row[1]}")

            # Проекты по статусам
            cursor = await db.execute(
                "SELECT status, COUNT(*) as cnt FROM projects GROUP BY status ORDER BY cnt DESC"
            )
            rows = await cursor.fetchall()
            if rows:
                stats_lines.append("\n📁 Проекты:")
                for row in rows:
                    stats_lines.append(f"  {row[0]}: {row[1]}")

            # События
            cursor = await db.execute("SELECT COUNT(*) FROM events")
            row = await cursor.fetchone()
            stats_lines.append(f"\n📅 Событий всего: {row[0] if row else 0}")

        await message.answer("\n".join(stats_lines))
    except Exception as e:
        await message.answer(f"❌ Ошибка: {e}")


async def handle_search_command(message: Message, query: str) -> None:
    """Команда /search <запрос> — поиск в воспоминаниях."""
    from app.database.memory import search_memories

    if not query:
        await message.answer("Использование: /search <запрос>")
        return

    results = await search_memories(query, limit=5)

    if not results:
        await message.answer(f"🔍 По запросу \"{query}\" ничего не найдено.")
        return

    lines = [f"🔍 Найдено {len(results)} записей:"]
    for row in results:
        # row может быть Row или tuple
        if hasattr(row, "keys"):
            mem_id = row["id"]
            content = row["content"]
        else:
            mem_id = row[0]
            content = row[1]
        lines.append(f"  #{mem_id}: {content[:100]}")

    await message.answer("\n".join(lines))


async def handle_forget_command(message: Message, mem_id_str: str) -> None:
    """Команда /forget <id> — мягкое отключение воспоминания."""
    from app.database.memory import deactivate_memory

    if not mem_id_str:
        await message.answer("Использование: /forget <id воспоминания>")
        return

    try:
        mem_id = int(mem_id_str)
    except ValueError:
        await message.answer("ID должен быть числом. Пример: /forget 5")
        return

    await deactivate_memory(mem_id)
    await message.answer(f"🗑 Воспоминание #{mem_id} отключено.")


async def handle_import_file(message: Message) -> None:
    """Обрабатывает входящий JSON-файл в режиме импорта."""
    from app.services.importer import import_from_file
    from pathlib import Path
    import tempfile

    try:
        file = await message.bot.get_file(message.document.file_id)
        # Скачиваем во временный файл
        tmp_path = Path(tempfile.gettempdir()) / f"taya_import_{message.document.file_id}.json"
        await message.bot.download_file(file.file_path, destination=str(tmp_path))

        counts = await import_from_file(tmp_path)

        # Удаляем временный файл
        tmp_path.unlink(missing_ok=True)

        counts_str = ", ".join(f"{t}: +{n}" for t, n in counts.items() if n > 0)
        await message.answer(f"✅ Импорт завершён!\n{counts_str or 'Ничего не импортировано (возможно, все записи уже существуют)'}")

    except Exception as e:
        logger.exception("Ошибка импорта файла")
        await message.answer(f"❌ Ошибка импорта: {e}")


async def handle_schedule_command(message: Message) -> None:
    """Команда /schedule — показать расписание на сегодня или всё."""
    from app.database.schedule import get_today_schedule, get_schedule, DAYS_RU

    try:
        # Пытаемся распарсить аргумент как день недели
        args = message.text.split(maxsplit=1)[1].strip().lower() if len(message.text.split()) > 1 else None
        
        day_map = {"понедельник": 1, "пн": 1, "вторник": 2, "вт": 2, "среда": 3, "ср": 3,
                   "четверг": 4, "чт": 4, "пятница": 5, "пт": 5, "суббота": 6, "сб": 6,
                   "воскресенье": 7, "вс": 7, "сегодня": 0}

        if args and args in day_map:
            day = day_map[args]
            if day == 0:  # сегодня
                schedule = await get_today_schedule()
                day_name = DAYS_RU[__import__('datetime').datetime.now().isoweekday()]
            else:
                schedule = await get_schedule(day_of_week=day)
                day_name = DAYS_RU[day]
        else:
            schedule = await get_schedule()
            day_name = None

        if not schedule:
            await message.answer("📅 Расписание пусто. Добавь занятия:\n/schedule_add [день] [время] [предмет]")
            return

        if day_name:
            lines = [f"📅 <b>Расписание: {day_name}</b>"]
        else:
            lines = ["📅 <b>Всё расписание:</b>"]

        current_day = None
        for cls in schedule:
            day = cls["day_of_week"]
            if day_name is None and day != current_day:
                current_day = day
                lines.append(f"\n<b>{DAYS_RU[day]}:</b>")
            
            time_range = f"{cls['start_time']}–{cls['end_time']}"
            subject = cls["subject"]
            classroom = f" 📍 {cls['classroom']}" if cls.get("classroom") else ""
            teacher = f" 👤 {cls['teacher']}" if cls.get("teacher") else ""
            lines.append(f"• {time_range} <b>{subject}</b>{classroom}{teacher}")

        await message.answer("\n".join(lines), parse_mode="HTML")

    except Exception as e:
        logger.exception("Ошибка расписания")
        await message.answer(f"❌ Ошибка: {e}")


async def handle_add_schedule_command(message: Message, args: str) -> None:
    """Команда /schedule_add <день> <время> <предмет> — добавить занятие."""
    from app.database.schedule import add_class

    if not args:
        await message.answer(
            "Использование: /schedule_add [день] [время] [предмет]\n"
            "Пример: /schedule_add пн 09:00 Математика\n"
            "Или: /schedule_add 1 09:00 Математика 101 Иванова"
        )
        return

    parts = args.split()
    if len(parts) < 3:
        await message.answer(
            "Использование: /schedule_add [день] [время] [предмет]\n"
            "Пример: /schedule_add пн 09:00 Математика"
        )
        return

    # Парсим день
    day_str = parts[0].lower()
    day_map = {"понедельник": 1, "пн": 1, "вторник": 2, "вт": 2, "среда": 3, "ср": 3,
               "четверг": 4, "чт": 4, "пятница": 5, "пт": 5, "суббота": 6, "сб": 6,
               "воскресенье": 7, "вс": 7}
    
    if day_str in day_map:
        day = day_map[day_str]
    else:
        try:
            day = int(day_str)
            if not 1 <= day <= 7:
                raise ValueError
        except ValueError:
            await message.answer("❌ Неверный день. Укажи: пн/вт/ср/чт/пт/сб/вс или 1-7")
            return

    # Парсим время
    time_str = parts[1]
    if ":" not in time_str:
        await message.answer("❌ Неверное время. Формат: ЧЧ:ММ (например 09:00)")
        return

    # Остальное — предмет (+ аудитория, преподаватель)
    subject = parts[2]
    classroom = parts[3] if len(parts) > 3 else None
    teacher = parts[4] if len(parts) > 4 else None

    try:
        class_id = await add_class(
            day_of_week=day,
            start_time=time_str,
            end_time="",  # пока пусто, можно дополнить
            subject=subject,
            classroom=classroom,
            teacher=teacher,
        )
        await message.answer(
            f"✅ Занятие #{class_id} добавлено в расписание!\n"
            f"📅 {DAYS_RU[day]} {time_str} — <b>{subject}</b>\n"
            f"📋 /schedule — посмотреть всё расписание",
            parse_mode="HTML"
        )
    except Exception as e:
        await message.answer(f"❌ Ошибка: {e}")


async def handle_delete_class_command(message: Message) -> None:
    """Команда /del_class <id> — удалить занятие из расписания."""
    from app.database.schedule import delete_class, get_schedule

    # Показываем расписание, чтобы пользователь знал ID
    schedule = await get_schedule()
    if not schedule:
        await message.answer("📅 Расписание пусто — удалять нечего.")
        return

    lines = []
    from app.database.schedule import DAYS_RU
    cur_day = None
    for cls in schedule:
        d = cls["day_of_week"]
        if d != cur_day:
            cur_day = d
            lines.append(f"<b>{DAYS_RU[d]}:</b>")
        lines.append(f"#{cls['id']} • {cls['start_time']} {cls['subject']}")

    # Если ID передан — удаляем
    text = message.text or ""
    import re as _re
    m = _re.search(r"/del_class(?:@\w+)?\s+(\d+)", text, _re.IGNORECASE)
    if not m:
        await message.answer(
            "🗑 Укажи ID занятия:\n/del_class <id>\n\nТекущее расписание:\n" + "\n".join(lines),
            parse_mode="HTML",
        )
        return

    class_id = int(m.group(1))
    ok = await delete_class(class_id)
    if ok:
        await message.answer(f"✅ Занятие #{class_id} удалено.")
    else:
        await message.answer(f"❌ Занятие #{class_id} не найдено.\n\nТекущее расписание:\n" + "\n".join(lines), parse_mode="HTML")


async def handle_clear_schedule_command(message: Message) -> None:
    """Команда /clear_schedule — очистить всё расписание."""
    from app.database.schedule import clear_schedule
    count = await clear_schedule()
    if count > 0:
        await message.answer(f"🗑 Расписание очищено. Удалено занятий: <b>{count}</b>", parse_mode="HTML")
    else:
        await message.answer("🤷 Расписание и так пусто.")


async def _advance_schedule_wizard(message: Message) -> None:
    """Продвигает пошаговый визард добавления расписания.

    Шаги: 3=название предмета, 4=аудитория, 5=преподаватель.
    Шаги 1-2 (день, время) обрабатываются inline-кнопками в menus.py.
    """
    global _schedule_wizard

    if _schedule_wizard is None:
        return

    text = message.text.strip()
    step = _schedule_wizard.get("step", 3)

    if step == 3:
        if not text or text.startswith("/"):
            await message.answer(
                "❌ Название предмета не может быть пустым.\n"
                "Отправь название следующим сообщением (или /cancel)."
            )
            return
        _schedule_wizard["subject"] = text
        _schedule_wizard["step"] = 4
        await message.answer(
            "✅ Предмет: <b>{}</b>\n\n"
            "📍 Шаг 4/5: отправь номер аудитории.\n"
            "Если аудитории нет — отправь «-». (или /cancel — отмена)"
            .format(text),
            parse_mode="HTML",
        )
    elif step == 4:
        _schedule_wizard["classroom"] = None if text in ("-", "—") else text
        _schedule_wizard["step"] = 5
        await message.answer(
            "✅ Шаг принят.\n\n"
            "👤 Шаг 5/5: отправь фамилию преподавателя.\n"
            "Если не указана — отправь «-». (или /cancel — отмена)"
        )
    elif step == 5:
        _schedule_wizard["teacher"] = None if text in ("-", "—") else text
        day = _schedule_wizard.get("day")
        time_str = _schedule_wizard.get("time")
        subject = _schedule_wizard.get("subject", "?")
        classroom = _schedule_wizard.get("classroom")
        teacher = _schedule_wizard.get("teacher")
        _reset_schedule_wizard()

        from app.database.schedule import add_class
        try:
            class_id = await add_class(
                day_of_week=day,
                start_time=time_str,
                end_time="",  # можно дополнить позже
                subject=subject,
                classroom=classroom,
                teacher=teacher,
            )
        except Exception as e:
            logger.exception("Ошибка визарда расписания")
            await message.answer(f"❌ Не удалось сохранить занятие: {e}")
            return

        from app.database.schedule import DAYS_RU
        lines = [
            f"✅ Занятие #{class_id} добавлено!",
            f"📅 <b>{DAYS_RU[day]}</b> в <b>{time_str}</b>",
            f"📚 {subject}",
        ]
        if classroom:
            lines.append(f"📍 Аудитория: {classroom}")
        if teacher:
            lines.append(f"👤 Преподаватель: {teacher}")
        lines.append("\n📋 /schedule — посмотреть всё расписание")
        await message.answer("\n".join(lines), parse_mode="HTML")
    else:
        # Неизвестный шаг — сбрасываем на всякий случай
        _reset_schedule_wizard()
        await message.answer("⚠️ Визард расписания сброшен. Начни заново: Меню → Расписание → ➕ Добавить")


async def handle_status_command(message: Message) -> None:
    """Команда /status — диагностика бота."""
    uptime_seconds = time.monotonic() - _start_time
    hours, remainder = divmod(int(uptime_seconds), 3600)
    minutes, seconds = divmod(remainder, 60)

    pending = get_pending_count()

    from app.utils.cache import BoundedTTLCache
    from app.services.intent_classifier import _cache as intent_cache

    status_lines = [
        "📊 <b>Статус Таи</b>",
        f"⏱ Uptime: {hours}ч {minutes}м {seconds}с",
        f"📨 Обработано сообщений: <b>{_message_count}</b>",
        f"🔄 Фоновых задач в очереди: {pending}",
        f"🧠 Кэш интентов: {len(intent_cache)} записей",
    ]

    from app.utils.metrics import llm_stats
    stats = llm_stats.summary()
    if stats["total_calls"] > 0:
        status_lines.append(
            f"📈 LLM-вызовы: <b>{stats['total_calls']}</b> (avg {stats['avg_latency_ms']:.0f}ms, "
            f"p95 {stats['p95_latency_ms']:.0f}ms, ошибок: {stats['total_errors']})"
        )

    # Проверка доступности LLM
    try:
        from app.services.llm_client import ask_llm, LLMUnavailableError
        start = time.monotonic()
        await ask_llm(prompt="ping", system_prompt="reply with: pong")
        latency = (time.monotonic() - start) * 1000
        status_lines.append(f"🤖 LLM: доступен ✅ ({latency:.0f}ms)")
    except LLMUnavailableError:
        status_lines.append("🤖 LLM: недоступен ❌")
    except Exception:
        status_lines.append("🤖 LLM: ошибка ❌")

    # Проверка БД
    try:
        import aiosqlite
        from app.database.db import DB_PATH
        async with aiosqlite.connect(DB_PATH) as db:
            cursor = await db.execute("SELECT COUNT(*) FROM memories WHERE is_active = 1")
            row = await cursor.fetchone()
            mem_count = row[0] if row else 0
        status_lines.append(f"💾 Активных воспоминаний: <b>{mem_count}</b>")
    except Exception:
        status_lines.append("💾 БД: ошибка доступа ❌")

    await message.answer("\n".join(status_lines), parse_mode="HTML")


async def handle_stop_command(message: Message) -> None:
    """Команда /stop — завершить все процессы бота."""
    import os
    import signal
    
    # Получаем список всех python-процессов, запускающих app.main
    killed = []
    try:
        # PowerShell: найти все процессы python с app.main в командной строке
        import subprocess
        result = subprocess.run(
            [
                "powershell",
                "-Command",
                "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*app.main*' -and $_.Name -like 'python*' } | Select-Object ProcessId"
            ],
            capture_output=True,
            text=True,
            timeout=10
        )
        
        if result.returncode == 0 and result.stdout.strip():
            pids = [line.strip() for line in result.stdout.strip().split('\n') if line.strip()]
            for pid in pids:
                try:
                    # Не убиваем сам себя
                    if int(pid) != os.getpid():
                        os.kill(int(pid), signal.SIGTERM)
                        killed.append(pid)
                except (ProcessLookupError, ValueError, OSError):
                    pass
    except Exception:
        pass
    
    if killed:
        await message.answer(
            f"🛑 Остановлено процессов: <b>{len(killed)}</b>\n"
            f"PID: {', '.join(killed[:10])}"
            + ("..." if len(killed) > 10 else ""),
            parse_mode="HTML"
        )
    else:
        await message.answer(
            "🤷 Не нашла других процессов app.main. "
            "Возможно, ты уже остановила всё вручную."
        )