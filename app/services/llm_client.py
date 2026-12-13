"""
Клиент языковой модели.

Слой абстракции над провайдером: остальной код импортирует
только ask_llm / LLMUnavailableError и не знает, какой именно
провайдер и модель используются. Смена модели или провайдера
делается через .env (LLM_BASE_URL, LLM_MODEL_NAME, ...),
без правки кода.
"""
import time
from typing import Protocol

from openai import AsyncOpenAI

from app.core.config import settings
from app.core.logger import logger


class LLMUnavailableError(RuntimeError):
    """Модель недоступна или ответ некорректен."""


class LLMProvider(Protocol):
    """Контракт провайдера. Позволяет заменить реализацию."""

    async def complete(
        self,
        prompt: str,
        system_prompt: str,
    ) -> str: ...


class OpenAICompatProvider:
    """
    Провайдер для любого OpenAI-совместимого API
    (LM Studio, llama.cpp server, Ollama, OpenAI и т.д.).

    Параметры берутся из конфигурации (.env), поэтому смена
    модели/сервера не требует изменения кода.
    """

    def __init__(self) -> None:
        self._client = AsyncOpenAI(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            timeout=settings.llm_timeout,
        )

    async def complete(
        self,
        prompt: str,
        system_prompt: str,
    ) -> str:
        user_content = prompt

        if settings.no_think_prefix:
            user_content = settings.no_think_prefix + "\n" + prompt

        try:
            response = await self._client.chat.completions.create(
                model=settings.llm_model_name,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_content},
                ],
                temperature=settings.llm_temperature,
                max_tokens=settings.llm_max_tokens,
            )
        except Exception as error:
            logger.exception("Ошибка обращения к языковой модели")
            raise LLMUnavailableError(str(error)) from error

        answer = response.choices[0].message.content

        if not answer:
            raise LLMUnavailableError("Модель вернула пустой ответ")

        return answer.strip()


_provider: LLMProvider | None = None


def get_provider() -> LLMProvider:
    """Ленивая инициализация провайдера (singleton)."""
    global _provider

    if _provider is None:
        _provider = OpenAICompatProvider()

    return _provider


def set_provider(provider: LLMProvider) -> None:
    """Подменяет провайдер (используется в тестах)."""
    global _provider
    _provider = provider


def get_model_name() -> str:
    """Имя текущей модели (для логов и диагностики)."""
    return settings.llm_model_name


async def ask_llm(
    prompt: str,
    system_prompt: str = "Ты Тая, личный ИИ-ассистент пользователя. Отвечай на русском языке.",
    *,
    max_retries: int = 2,
    backoff_base: float = 1.5,
) -> str:
    """
    Отправляет запрос языковой модели с retry и exponential backoff.

    Бросает LLMUnavailableError при недоступности модели,
    чтобы вызывающий код мог отличать технический сбой
    от пустого или некорректного ответа.

    Parameters
    ----------
    max_retries : int
        Количество повторов при ошибке (0 = без retry).
    backoff_base : float
        Множитель задержки между повторами.
    """
    import asyncio
    from app.utils.metrics import llm_stats

    last_error: Exception | None = None

    for attempt in range(max_retries + 1):
        start = time.monotonic()
        try:
            result = await get_provider().complete(prompt, system_prompt)
            llm_stats.record_call((time.monotonic() - start) * 1000)
            return result
        except LLMUnavailableError as e:
            last_error = e
            llm_stats.record_error()
            if attempt < max_retries:
                delay = backoff_base ** (attempt + 1)
                logger.warning(
                    "LLM retry %d/%d через %.1fс: %s",
                    attempt + 1, max_retries, delay, e,
                )
                await asyncio.sleep(delay)
            else:
                logger.error("LLM: все %d попыток исчерпаны", max_retries + 1)

    raise LLMUnavailableError(str(last_error)) from last_error