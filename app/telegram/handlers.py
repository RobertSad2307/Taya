"""Telegram-хендлеры: приём сообщений от владельца."""
from __future__ import annotations

from aiogram import Router
from aiogram.types import Message

from app.core.config import ADMIN_ID
from app.core.logger import logger
from app.services.message_batcher import MessageBatcher

router = Router()

batcher = MessageBatcher(delay=2.5)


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

    if not message.text:
        await message.answer(
            "Пока я принимаю только текстовые сообщения."
        )
        return

    logger.info("Получено новое сообщение от владельца")

    await batcher.add_message(message)