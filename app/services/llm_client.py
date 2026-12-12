from openai import AsyncOpenAI

from app.core.config import (
    LLM_API_KEY,
    LLM_BASE_URL,
    LLM_MAX_TOKENS,
    LLM_MODEL_NAME,
    LLM_TEMPERATURE,
    LLM_TIMEOUT,
    NO_THINK_PREFIX,
)
from app.core.logger import logger


client = AsyncOpenAI(
    base_url=LLM_BASE_URL,
    api_key=LLM_API_KEY,
    timeout=LLM_TIMEOUT,
)


class LLMUnavailableError(RuntimeError):
    """Модель недоступна или не ответила корректно."""


def get_model_name() -> str:
    """Имя текущей модели (удобно для логов и тестов)."""
    return LLM_MODEL_NAME


async def ask_llm(
    prompt: str,
    system_prompt: str = "Ты Тая, личный ИИ-ассистент пользователя. Отвечай на русском языке.",
):
    """
    Отправляет запрос языковой модели.

    Бросает LLMUnavailableError, если модель недоступна,
    чтобы вызывающий код мог отличать технический сбой
    от пустого ответа и решить, что делать дальше.
    """

    user_content = prompt
    if NO_THINK_PREFIX:
        user_content = NO_THINK_PREFIX + "\n" + prompt

    try:
        response = await client.chat.completions.create(
            model=LLM_MODEL_NAME,
            messages=[
                {
                    "role": "system",
                    "content": system_prompt
                },
                {
                    "role": "user",
                    "content": user_content
                }
            ],
            temperature=LLM_TEMPERATURE,
            max_tokens=LLM_MAX_TOKENS,
        )

        answer = response.choices[0].message.content

        if not answer:
            raise LLMUnavailableError("Модель вернула пустой ответ")

        return answer.strip()

    except LLMUnavailableError:
        raise

    except Exception as error:
        logger.exception("Ошибка обращения к языковой модели")
        raise LLMUnavailableError(str(error)) from error