"""Точка входа Telegram-бота Тая.

Запускает polling с автоматическим восстановлением после
сетевых сбоев (aiogram сам переподключается, но при долгой
недоступности сети нужен внешний цикл с backoff).

Защита от двойного запуска: lock-файл с PID. Второй экземпляр
не стартует — иначе Telegram отклоняет апдейты (Conflict),
и сообщения пользователя теряются.
"""
import asyncio
import os
import signal
import sys
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramNetworkError

from app.core.config import BOT_TOKEN, LLM_MODEL_NAME, TIMEZONE
from app.core.logger import logger
from app.database.db import init_db
from app.services.message_batcher import recover_pending_messages
from app.services.message_processor import graceful_shutdown
from app.scheduler.reminders import reminder_loop
from app.telegram.handlers import router
from app.telegram.menus import router as menus_router
from app.utils.healthcheck import start_health_server

# Задержки переподключения при сетевых сбоях (сек).
_RECONNECT_DELAYS = (1, 2, 5, 10, 30, 60)

_LOCK_FILE = Path(__file__).resolve().parent.parent / "data" / "bot.lock"


def _acquire_single_instance_lock() -> None:
    """Блокирует запуск второго экземпляра бота через lock-файл.

    Если lock-файл существует и указанный в нём процесс жив —
    выходим с понятной ошибкой. Otherwise перезахватываем lock.
    """
    import msvcrt  # Windows

    _LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    fh = open(_LOCK_FILE, "a+", encoding="utf-8")
    try:
        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        print("❌ Тая уже запущена (второй экземпляр заблокирован lock-файлом).")
        fh.close()
        sys.exit(1)

    # Lock удержан — пишем свой PID и держим файл открытым до выхода
    fh.seek(0)
    fh.truncate()
    fh.write(str(os.getpid()))
    fh.flush()
    global _lock_handle
    _lock_handle = fh


_lock_handle = None


async def _run_polling(bot: Bot, dp: Dispatcher) -> None:
    """Цикл polling с экспоненциальным backoff при обрыве сети."""
    attempt = 0

    while True:
        try:
            await dp.start_polling(bot)
            return  # нормальное завершение (stop_polling)

        except (TelegramNetworkError, OSError, asyncio.TimeoutError) as error:
            attempt += 1
            delay = _RECONNECT_DELAYS[min(attempt - 1, len(_RECONNECT_DELAYS) - 1)]
            logger.warning(
                "Сеть недоступна (%s), переподключение через %s с. Попытка %d",
                type(error).__name__,
                delay,
                attempt,
            )
            await asyncio.sleep(delay)

        except Exception:
            logger.exception("Критическая ошибка Telegram")
            raise


async def main():
    logger.info("===================================")
    logger.info("Запуск Таи")

    await init_db()
    logger.info("База данных готова")

    # Инициализация якорей личности Таи
    from app.services.message_processor import _init_personality_anchors
    await _init_personality_anchors()
    logger.info("Якоря личности загружены")

    recovered = await recover_pending_messages()

    if recovered:
        logger.info("Восстановлено сообщений после перезапуска: %s", recovered)

    logger.info("Таймзона: %s", TIMEZONE)
    logger.info("Модель: %s", LLM_MODEL_NAME)

    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher()

    dp.include_router(menus_router)
    dp.include_router(router)

    logger.info("Telegram-бот готов к работе")

    # Запускаем healthcheck HTTP-сервер
    health_runner = None
    try:
        from app.core.config import settings as _settings
        health_runner = await start_health_server(port=_settings.healthcheck_port)
    except OSError:
        logger.warning("Healthcheck сервер не запущен (порт занят?)")

    # Запускаем scheduler напоминаний как фоновую задачу
    scheduler_task = asyncio.create_task(reminder_loop(bot))

    try:
        await _run_polling(bot, dp)

    finally:
        scheduler_task.cancel()
        try:
            await scheduler_task
        except asyncio.CancelledError:
            pass
        if health_runner:
            await health_runner.cleanup()
        await graceful_shutdown()
        await bot.session.close()
        logger.info("Тая остановлена")


if __name__ == "__main__":
    _acquire_single_instance_lock()
    try:
        asyncio.run(main())

    except KeyboardInterrupt:
        print("\nТая остановлена вручную.")
        sys.exit(0)
    finally:
        if _lock_handle is not None:
            try:
                _lock_handle.close()
            except Exception:
                pass