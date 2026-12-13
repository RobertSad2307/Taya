"""Telegram-хендлеры: приём сообщений от владельца."""
from __future__ import annotations

import time

from aiogram import Router
from aiogram.types import Message

from app.core.config import ADMIN_ID
from app.core.logger import logger
from app.services.message_batcher import MessageBatcher
from app.services.message_processor import get_pending_count

router = Router()

batcher = MessageBatcher(delay=2.5)

# Простой uptime tracker
_start_time: float = time.monotonic()
_message_count: int = 0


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

    # Команды диагностики, помощи и быстрого управления
    if message.text:
        stripped = message.text.strip()
        if stripped == "/status":
            await handle_status_command(message)
            return
        if stripped == "/help":
            await handle_help_command(message)
            return
        if stripped == "/tasks":
            await handle_tasks_command(message)
            return
        if stripped.startswith("/add "):
            await handle_add_task_command(message, stripped[5:].strip())
            return
        if stripped.startswith("/done "):
            await handle_done_command(message, stripped[6:].strip())
            return

    if not message.text:
        await message.answer(
            "Пока я принимаю только текстовые сообщения."
        )
        return

    global _message_count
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
        "• /add <название> — быстрое добавление задачи\n"
        "• /done <id> — завершить задачу\n\n"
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


async def handle_status_command(message: Message) -> None:
    """Команда /status — диагностика бота."""
    uptime_seconds = time.monotonic() - _start_time
    hours, remainder = divmod(int(uptime_seconds), 3600)
    minutes, seconds = divmod(remainder, 60)

    pending = get_pending_count()

    from app.utils.cache import BoundedTTLCache
    from app.services.intent_classifier import _cache as intent_cache

    status_lines = [
        "📊 Статус Таи:",
        f"⏱ Uptime: {hours}ч {minutes}м {seconds}с",
        f"📨 Обработано сообщений: {_message_count}",
        f"🔄 Фоновых задач в очереди: {pending}",
        f"🧠 Кэш интентов: {len(intent_cache)} записей",
    ]

    # Проверка доступности LLM
    try:
        from app.services.llm_client import ask_llm, LLMUnavailableError
        start = time.monotonic()
        await ask_llm(prompt="ping", system_prompt="reply with: pong")
        latency = (time.monotonic() - start) * 1000
        status_lines.append(f"🤖 LLM: доступен ({latency:.0f}ms)")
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
        status_lines.append(f"💾 Активных воспоминаний: {mem_count}")
    except Exception:
        status_lines.append("💾 БД: ошибка доступа ❌")

    await message.answer("\n".join(status_lines))