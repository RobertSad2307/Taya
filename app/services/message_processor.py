"""Обработка входящих сообщений от владельца."""
from __future__ import annotations

import asyncio
import re
from typing import Any

from app.database.history import log_event
from app.services.llm_client import ask_llm
from app.services.information_extractor import extract_information
from app.services.information_saver import save_extracted_information
from app.services.context_builder import build_context
from app.services.task_project_manager import handle_management_message
from app.services.file_manager import handle_file_message, should_handle_file_message
from app.services.action_executor import handle_llm_action, get_action_instructions
from app.services.workspace_context import (
    add_conversation_turn,
    build_workspace_context,
)
from app.core.logger import logger
from app.utils.event_bus import get_event_bus


# Ограничение на количество фоновых задач извлечения информации.
# Prevents unbounded memory growth during long sessions.
_MAX_PENDING_EXTRACTIONS = 50

from app.core.personality import (
    get_system_prompt as _get_base_prompt,
    get_personality_anchors,
)
from app.database.memory import save_memory

SYSTEM_PROMPT = _get_base_prompt()


async def _init_personality_anchors() -> None:
    """Сохраняет якоря личности в базу данных при старте.

    Это гарантирует, что Тая всегда помнит, кто она,
    даже после долгих диалогов или перезапусков.
    """
    anchors = get_personality_anchors()
    for anchor in anchors:
        try:
            # Пытаемся сохранить — если уже есть, обновится
            await save_memory(
                content=anchor["content"],
                category=anchor["category"],
                confidence=1.0,
                source="system_init",
            )
        except Exception:
            # Не критично — просто логируем
            from app.core.logger import logger
            logger.debug("Не удалось сохранить якорь личности: %s", anchor["content"][:50])

_pending_extractions: set[asyncio.Task] = set()
_shutdown_event: asyncio.Event | None = None


def clean_response(text: str) -> str:
    """Убирает Markdown-разметку для Telegram."""
    if not text:
        return ""
    text = text.strip()
    text = re.sub(r"(?m)^\s{0,3}#{1,6}\s*", "", text)
    text = re.sub(r"(?m)^\s*[-*_]{3,}\s*$", "", text)
    text = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1 (\2)", text)
    text = re.sub(r"```[a-zA-Z0-9_+-]*", "", text)
    text = text.replace("`", "")
    text = re.sub(r"\*\*(.*?)\*\*", r"\1", text, flags=re.DOTALL)
    text = re.sub(r"__(.*?)__", r"\1", text, flags=re.DOTALL)
    text = re.sub(r"(?<!\*)\*(?!\*)(.*?)(?<!\*)\*(?!\*)", r"\1", text, flags=re.DOTALL)
    text = re.sub(r"~~(.*?)~~", r"\1", text, flags=re.DOTALL)
    text = re.sub(r"(?m)^\s*[-+]\s+", "• ", text)
    text = re.sub(r"(?m)^[ \t]+", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


async def extract_and_save(text: str) -> None:
    """Фоновое извлечение информации из сообщения."""
    try:
        logger.info("Запущено фоновое извлечение информации")
        data = await extract_information(text)
        if data is None:
            logger.warning("Экстрактор не вернул корректные данные")
            return
        result = await save_extracted_information(data, source="telegram")
        logger.info("Результат фонового сохранения: %s", result)
    except Exception:
        logger.exception("Ошибка фонового извлечения и сохранения")


async def wait_for_pending_extractions() -> None:
    """Ожидает завершения всех фоновых задач извлечения."""
    while _pending_extractions:
        tasks = list(_pending_extractions)
        logger.info("Ожидание завершения операций памяти: %s", len(tasks))
        await asyncio.gather(*tasks, return_exceptions=True)


def start_extraction(text: str) -> None:
    """Запускает фоновое извлечение, ограничивая количество задач."""
    # Если накопилось слишком много — ждём раньше
    if len(_pending_extractions) >= _MAX_PENDING_EXTRACTIONS:
        logger.warning(
            "Накопилось %d фоновых задач извлечения, принудительное ожидание",
            len(_pending_extractions),
        )
        loop = asyncio.get_event_loop()
        loop.create_task(wait_for_pending_extractions())
        return

    task = asyncio.create_task(extract_and_save(text))
    _pending_extractions.add(task)
    task.add_done_callback(_pending_extractions.discard)


async def save_conversation_event(event_type: str, content: str) -> None:
    """Сохраняет событие разговора в историю и публикует в event bus."""
    await log_event(event_type=event_type, content=content, source="telegram")
    bus = get_event_bus()
    await bus.publish("message", {"type": event_type, "content": content})


async def _save_assistant_response(response: str) -> None:
    """Сохраняет ответ ассистента."""
    await save_conversation_event("assistant_response", response)
    await add_conversation_turn("assistant", response)


async def process_message(text: str) -> str:
    """
    Haupt-Einstieg für die Verarbeitung einer Benutzernachricht.

    Routing order:
    1. File agent (explicit workspace requests)
    2. Task/project manager (CRUD commands)
    3. General conversation (LLM + memory context)
    """
    logger.info("Началась обработка сообщения")
    try:
        text = (text or "").strip()
        if not text:
            return "Я получила пустое сообщение. Напиши что-нибудь."

        await wait_for_pending_extractions()
        await save_conversation_event("user_message", text)
        await add_conversation_turn("user", text)

        # Persistent conversation context is available to the file agent and LLM.
        workspace_context = await build_workspace_context(limit=8)

        # 1. Файловый агент — только после детерминированной проверки.
        try:
            file_response: str | None = None
            if await should_handle_file_message(text):
                file_response = await handle_file_message(
                    text,
                    conversation_context=workspace_context,
                )
        except Exception:
            logger.exception("Ошибка файлового агента")
            file_response = (
                "Не получилось выполнить операцию с проектом. "
                "Подробности записаны в журнал."
            )

        if file_response is not None:
            response = clean_response(file_response)
            await _save_assistant_response(response)
            logger.info("Запрос обработан файловым агентом")
            return response

        # 2. Менеджер задач и проектов из локальной базы.
        try:
            management_response = await handle_management_message(text)
        except Exception:
            logger.exception("Ошибка менеджера задач и проектов")
            management_response = (
                "Не получилось выполнить операцию с задачами или проектами. "
                "Подробности записаны в журнал."
            )

        if management_response is not None:
            response = clean_response(management_response)
            await _save_assistant_response(response)
            logger.info("Команда управления обработана")
            return response

        # 3. Обычный разговор + автономные действия Таи.
        memory_context = await build_context(text)
        full_system_prompt = (
            SYSTEM_PROMPT
            + "\n\n" + get_action_instructions()
            + "\n\nАКТУАЛЬНЫЙ КОНТЕКСТ ИЗ ЛОКАЛЬНОЙ БАЗЫ:\n"
            + memory_context
            + "\n\nРАБОЧЕЕ СОСТОЯНИЕ И НЕДАВНИЙ ДИАЛОГ:\n"
            + workspace_context
        )

        raw_response = await ask_llm(prompt=text, system_prompt=full_system_prompt)

        # Если модель решила выполнить действие — исполняем его сразу.
        action_result = await handle_llm_action(raw_response)
        if action_result is not None:
            response = clean_response(action_result)
            await _save_assistant_response(response)
            logger.info("Действие Таи выполнено автоматически")
            start_extraction(text)
            return response

        response = clean_response(raw_response)
        if not response:
            response = "Хм, модель выдала пустой ответ. Попробуй спросить ещё раз."

        await _save_assistant_response(response)
        logger.info("Ответ модели получен и сохранён")
        start_extraction(text)
        return response

    except Exception:
        logger.exception("Ошибка при обработке сообщения")
        return (
            "Чёрт, у меня возникла техническая проблема. "
            "Попробуй отправить сообщение ещё раз."
        )


async def graceful_shutdown() -> None:
    """
    Корректное завершение: дожидается всех фоновых задач
    и публикует shutdown-событие.
    """
    global _shutdown_event
    if _shutdown_event is not None:
        _shutdown_event.set()

    logger.info("Graceful shutdown: ожидание фоновых задач...")
    # Ждём завершения pending extractions с таймаутом
    try:
        await asyncio.wait_for(wait_for_pending_extractions(), timeout=30.0)
    except asyncio.TimeoutError:
        logger.warning(
            "Graceful shutdown: %d задач не завершилось за 30с",
            len(_pending_extractions),
        )

    bus = get_event_bus()
    await bus.publish("shutdown", {"reason": "graceful"})
    logger.info("Graceful shutdown завершён")


def get_pending_count() -> int:
    """Диагностика: количество фоновых задач."""
    return len(_pending_extractions)