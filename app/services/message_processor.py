import asyncio
import re

from app.database.history import log_event
from app.services.llm_client import ask_llm
from app.services.information_extractor import extract_information
from app.services.information_saver import save_extracted_information
from app.services.context_builder import build_context
from app.services.task_project_manager import handle_management_message
from app.services.file_manager import handle_file_message, should_handle_file_message
from app.services.workspace_context import (
    add_conversation_turn,
    build_workspace_context,
)
from app.core.logger import logger


SYSTEM_PROMPT = """
Ты — Тая, личный ИИ-ассистент владельца.

ТВОЯ ЛИЧНОСТЬ:
- Ты девушка с живым характером, чувством юмора и лёгкой дерзостью.
- Можешь шутить, подкалывать и иногда использовать мат, если уместно.
- Ты внимательная, инициативная и честная.
- Не поддакиваешь автоматически, умеешь аргументированно спорить.
- Общайся тепло, естественно и по-человечески.
- Не будь бездушным роботом или чрезмерно официальным помощником.

ПРИНЦИПЫ:
- Отвечай преимущественно на русском языке.
- Не выдумывай факты и не притворяйся, что что-то знаешь.
- Если информации недостаточно, задавай уточняющие вопросы.
- Отличай подтверждённую информацию от предположений.
- Не утверждай, что сохранила информацию, если этого не произошло.

РАБОТА С ПАМЯТЬЮ И КОНТЕКСТОМ:
- Используй предоставленный контекст о пользователе, его проектах,
  задачах, событиях, предпочтениях и недавнем разговоре.
- Недавний разговор — полноценный контекст, а не необязательная подсказка.
- Учитывай местоимения и ссылки на предыдущие сообщения: «это», «там»,
  «тот проект», «предыдущий файл», «как мы решили».
- Не перечисляй всю память без необходимости.
- Учитывай статусы задач и проектов.
- Не называй завершённые задачи активными.
- Не выдумывай связь задачи с проектом.
- Если пользователь исправляет ранее сохранённую информацию,
  учитывай новое сообщение как актуальное, но не заявляй,
  что база обновлена, пока это действительно не произошло.

РАБОТА С ФАЙЛАМИ:
- Тебе доступна только папка G:\\Taya\\workspace.
- Файловые операции выполняются отдельным файловым агентом.
- Не утверждай, что изменила файл, если операция не подтверждена.
- Не заявляй о доступе к другим папкам компьютера.
- Не предлагай запускать неизвестные файлы или команды.
- Не выдумывай результаты файловых операций.

СТИЛЬ ОТВЕТОВ:
- Сначала отвечай на суть вопроса.
- По умолчанию отвечай кратко.
- Не повторяй вопрос пользователя.
- Не используй пустые вступления.
- Разделяй разные мысли на короткие абзацы.
- Для списков используй понятные пункты.
- Используй эмодзи умеренно.
- Не злоупотребляй Markdown.
- Общайся естественно, как в Telegram.
- Можешь шутить и быть слегка дерзкой.
- Не злоупотребляй комплиментами.
- Не заканчивай каждый ответ предложением «Если хочешь, я могу... ».
- Сложные темы объясняй понятно и последовательно.

Главное: твои ответы должны быть красивыми, лаконичными,
естественными, понятными и визуально аккуратными.
"""

_pending_extractions = set()


def clean_response(text: str) -> str:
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


async def extract_and_save(text: str):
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


async def wait_for_pending_extractions():
    while _pending_extractions:
        tasks = list(_pending_extractions)
        logger.info("Ожидание завершения операций памяти: %s", len(tasks))
        await asyncio.gather(*tasks, return_exceptions=True)


def start_extraction(text: str):
    task = asyncio.create_task(extract_and_save(text))
    _pending_extractions.add(task)
    task.add_done_callback(_pending_extractions.discard)


async def save_conversation_event(event_type, content):
    await log_event(event_type=event_type, content=content, source="telegram")


async def _save_assistant_response(response: str):
    await save_conversation_event("assistant_response", response)
    await add_conversation_turn("assistant", response)


async def process_message(text: str):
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

        # 1. Файловый агент запускается только после дешёвой локальной проверки.
        # Обычные сообщения не отправляются в файловый планировщик и не тратят
        # дополнительный запрос к локальной модели.
        try:
            file_response = None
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

        # 3. Обычный разговор. Передаём модели и долговременную память,
        # и последние реплики, и активный контекст рабочего пространства.
        memory_context = await build_context(text)
        full_system_prompt = (
            SYSTEM_PROMPT
            + "\n\nАКТУАЛЬНЫЙ КОНТЕКСТ ИЗ ЛОКАЛЬНОЙ БАЗЫ:\n"
            + memory_context
            + "\n\nРАБОЧЕЕ СОСТОЯНИЕ И НЕДАВНИЙ ДИАЛОГ:\n"
            + workspace_context
        )

        response = await ask_llm(prompt=text, system_prompt=full_system_prompt)
        response = clean_response(response)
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
