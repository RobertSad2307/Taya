"""Батчер сообщений: накапливает сообщения и обрабатывает их пачкой."""
from __future__ import annotations

import asyncio
import uuid
from typing import Any

from app.core.logger import logger
from app.database.queue import (
    enqueue_message,
    mark_completed,
    mark_failed,
    mark_processing,
    recover_queue,
)
from app.services.message_processor import process_message


class MessageBatcher:
    """
    Накапливает сообщения из одного чата и обрабатывает их одним батчем.

    Каждый батч фиксируется в SQLite-очереди (message_queue):
    - при сбое сообщение остаётся в БД со статусом failed,
      а не теряется;
    - после перезапуска recover_pending_messages() возвращает
      незавершённые сообщения в очередь.
    """

    def __init__(self, delay: float = 2.5):
        self.delay = delay
        self.buffers: dict[int, list[Any]] = {}
        self.tasks: dict[int, asyncio.Task] = {}
        self.locks: dict[int, asyncio.Lock] = {}

    async def add_message(self, message: Any) -> None:
        chat_id = message.chat.id

        self.buffers.setdefault(chat_id, []).append(message)

        old_task = self.tasks.get(chat_id)

        if old_task and not old_task.done():
            old_task.cancel()

        self.tasks[chat_id] = asyncio.create_task(
            self._delayed_process(chat_id)
        )

    async def _delayed_process(self, chat_id: int) -> None:
        messages: list[Any] = []

        try:
            await asyncio.sleep(self.delay)

            # Проверяем, что это последний таймер
            if self.tasks.get(chat_id) is not asyncio.current_task():
                return

            # Снимаем таймер и забираем накопленные сообщения
            self.tasks.pop(chat_id, None)
            messages = self.buffers.pop(chat_id, [])

            if not messages:
                return

            combined_text = "\n".join(
                message.text or "" for message in messages
            )

            lock = self.locks.setdefault(
                chat_id, asyncio.Lock()
            )

            async with lock:
                batch_id = uuid.uuid4().hex
                queue_ids: list[int] = []

                for message in messages:
                    queue_id = await enqueue_message(
                        telegram_message_id=message.message_id,
                        chat_id=chat_id,
                        user_id=(
                            message.from_user.id
                            if message.from_user else 0
                        ),
                        message_text=message.text or "",
                        batch_id=batch_id,
                    )

                    if queue_id:
                        queue_ids.append(queue_id)

                for queue_id in queue_ids:
                    await mark_processing(queue_id)

                try:
                    response = await process_message(combined_text)
                except Exception:
                    logger.exception(
                        "Ошибка обработки батча %s", batch_id
                    )

                    for queue_id in queue_ids:
                        await mark_failed(queue_id, "Ошибка обработки")

                    raise

                for queue_id in queue_ids:
                    await mark_completed(queue_id, response or "")

                await messages[-1].answer(response)

        except asyncio.CancelledError:
            pass

        except Exception as error:
            logger.exception("Ошибка обработки сообщения: %s", error)

            if messages:
                try:
                    await messages[-1].answer(
                        "Ошибка обработки сообщения. "
                        "Подробности записаны в журнал."
                    )
                except Exception:
                    pass

        finally:
            if self.tasks.get(chat_id) is asyncio.current_task():
                self.tasks.pop(chat_id, None)


async def recover_pending_messages() -> int:
    """Возвращает незавершённые сообщения в очередь после перезапуска."""
    count = await recover_queue()

    if count:
        logger.info("Восстановлено необработанных сообщений: %s", count)

    return count