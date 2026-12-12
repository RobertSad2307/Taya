"""Тесты очереди сообщений и истории."""
import pytest

from app.database.queue import (
    enqueue_message,
    get_pending_messages,
    mark_completed,
    mark_failed,
    mark_processing,
    recover_queue,
)
from app.database.history import log_event, get_history


async def test_enqueue_and_get_pending(temp_db):
    queue_id = await enqueue_message(
        telegram_message_id=123,
        chat_id=456,
        user_id=789,
        message_text="привет",
    )

    assert queue_id is not None

    pending = await get_pending_messages()
    assert len(pending) == 1


async def test_duplicate_message_not_enqueued_twice(temp_db):
    """Одно и то же сообщение не должно дублироваться."""
    await enqueue_message(
        telegram_message_id=123,
        chat_id=456,
        user_id=789,
        message_text="привет",
    )

    # Повторная вставка того же сообщения
    await enqueue_message(
        telegram_message_id=123,
        chat_id=456,
        user_id=789,
        message_text="привет",
    )

    pending = await get_pending_messages()
    assert len(pending) == 1


async def test_mark_processing_and_completed(temp_db):
    queue_id = await enqueue_message(
        telegram_message_id=1,
        chat_id=1,
        user_id=1,
        message_text="тест",
    )

    result = await mark_processing(queue_id)
    assert result is True

    await mark_completed(queue_id, "ответ модели")

    pending = await get_pending_messages()
    assert len(pending) == 0


async def test_mark_failed(temp_db):
    queue_id = await enqueue_message(
        telegram_message_id=1,
        chat_id=1,
        user_id=1,
        message_text="тест",
    )

    await mark_processing(queue_id)
    await mark_failed(queue_id, "ошибка обработки")

    pending = await get_pending_messages()
    assert len(pending) == 0


async def test_recover_queue(temp_db):
    queue_id = await enqueue_message(
        telegram_message_id=1,
        chat_id=1,
        user_id=1,
        message_text="тест",
    )

    await mark_processing(queue_id)

    # Имитируем перезапуск: recovering из processing в pending
    count = await recover_queue()
    assert count == 1

    pending = await get_pending_messages()
    assert len(pending) == 1


async def test_log_and_get_history(temp_db):
    event_id = await log_event("user_message", "привет")
    assert event_id is not None

    history = await get_history(limit=10)
    assert len(history) >= 1


async def test_history_filter_by_type(temp_db):
    await log_event("user_message", "сообщение 1")
    await log_event("assistant_response", "ответ 1")
    await log_event("user_message", "сообщение 2")

    messages = await get_history(limit=10, event_type="user_message")
    assert len(messages) == 2

    responses = await get_history(limit=10, event_type="assistant_response")
    assert len(responses) == 1