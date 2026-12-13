"""
Безопасная отправка сообщений в Telegram с retry при 429 (Too Many Requests).

aiogram сам поднимает TelegramRetryAfter, но при массовых ошибках
или сетевых сбоях нужен внешний контроль. Эта обёртка:
- ловит TelegramRetryAfter и ждёт указанное время
- ловит сетевые ошибки и делает exponential backoff
- логирует все повторы
"""
from __future__ import annotations

import asyncio

from aiogram import Bot
from aiogram.exceptions import TelegramNetworkError, TelegramRetryAfter

from app.core.logger import logger

_MAX_RETRIES = 3
_BASE_DELAY = 1.0


async def safe_send_message(bot: Bot, chat_id: int, text: str, **kwargs) -> bool:
    """
    Отправляет сообщение с retry при rate limit и сетевых сбоях.

    Returns
    -------
    bool
        True если сообщение отправлено, False если все попытки исчерпаны.
    """
    for attempt in range(_MAX_RETRIES + 1):
        try:
            await bot.send_message(chat_id=chat_id, text=text, **kwargs)
            return True

        except TelegramRetryAfter as e:
            # Telegram сам сказал, сколько ждать
            wait = float(e.retry_after) + 1
            logger.warning(
                "Telegram 429: ждём %.0fс (попыт %d/%d)",
                wait, attempt + 1, _MAX_RETRIES + 1,
            )
            await asyncio.sleep(wait)

        except (TelegramNetworkError, OSError, asyncio.TimeoutError) as e:
            if attempt < _MAX_RETRIES:
                delay = _BASE_DELAY * (2 ** attempt)
                logger.warning(
                    "Telegram сеть недоступна (%s), retry через %.0fс",
                    type(e).__name__, delay,
                )
                await asyncio.sleep(delay)
            else:
                logger.error("Telegram: все %d попыток отправки исчерпаны", _MAX_RETRIES + 1)
                return False

        except Exception:
            logger.exception("Telegram: неожиданная ошибка при отправке")
            return False

    return False