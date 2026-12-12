
import asyncio

from aiogram import Bot, Dispatcher

from app.core.config import BOT_TOKEN, LLM_MODEL_NAME, TIMEZONE
from app.core.logger import logger
from app.database.db import init_db
from app.services.message_batcher import recover_pending_messages
from app.telegram.handlers import router


async def main():
    logger.info("===================================")
    logger.info("Запуск Таи")

    await init_db()
    logger.info("База данных готова")

    recovered = await recover_pending_messages()

    if recovered:
        logger.info("Восстановлено сообщений после перезапуска: %s", recovered)

    logger.info("Таймзона: %s", TIMEZONE)
    logger.info("Модель: %s", LLM_MODEL_NAME)

    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher()

    dp.include_router(router)

    logger.info("Telegram-бот готов к работе")

    try:
        await dp.start_polling(bot)

    except Exception:
        logger.exception("Критическая ошибка Telegram")

    finally:
        await bot.session.close()
        logger.info("Тая остановлена")


if __name__ == "__main__":
    try:
        asyncio.run(main())

    except KeyboardInterrupt:
        print("\nТая остановлена вручную.")
