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

    # Команды диагностики и помощи
    if message.text:
        stripped = message.text.strip()
        if stripped == "/status":
            await handle_status_command(message)
            return
        if stripped == "/help":
            await handle_help_command(message)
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
        "• /help — эта справка\n\n"
        "Что я умею:\n"
        "• Отвечать на вопросы\n"
        "• Запоминать информацию о тебе\n"
        "• Управлять задачами и проектами\n"
        "• Работать с файлами в рабочей папке\n"
        "• Напоминать о событиях и дедлайнах"
    )
    await message.answer(help_text)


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