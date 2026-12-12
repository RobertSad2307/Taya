"""
LLM-классификация интентов пользователя.

Списки захардкоженных фраз («какие у меня проекты» и т.п.) —
хрупкий подход: пользователь формулирует вопрос иначе,
и детектор проваливается. Здесь вместо точного совпадения фраз
используется дешёвый LLM-вызов, который определяет интент:

- projects_overview  — пользователь хочет обзор проектов
- tasks_overview     — обзор задач
- events_overview    — обзор расписания/событий
- memory_overview    — «что ты обо мне знаешь»
- other              — обычный вопрос, ищем релевантное

Результат кэшируется в памяти процесса (TTL), чтобы не дёргать
модель на каждое сообщение. При недоступности модели
возвращается "other" — контекстный билдер тогда работает
по токенной релевантности, как раньше.
"""

import time

from app.core.logger import logger
from app.services.llm_client import LLMUnavailableError, ask_llm


INTENT_SYSTEM_PROMPT = """
Ты — классификатор намерений пользователя личного ИИ-ассистента.

Определи, что пользователь хочет получить:
- "projects_overview" — обзор всех/активных проектов,
  «какие у меня проекты», «над чем я работаю».
- "tasks_overview" — обзор задач и дел,
  «какие у меня задачи», «что нужно сделать», «что висит».
- "events_overview" — расписание, встречи, события,
  «что у меня запланировано», «мои встречи».
- "memory_overview" — долговременная память о пользователе,
  «что ты обо мне знаешь», «мои предпочтения», «расскажи обо мне».
- "other" — всё остальное: вопросы по теме, разговор,
  конкретная задача или проект по названию, рассуждения.

Правила:
- Отвечай ровно одним словом из списка, без пояснений.
- Если запрос можно отнести сразу к нескольким категориям,
  выбери самую общую (обзор), а не конкретную.
- Сомневаешься — "other".
"""

VALID_INTENTS = {
    "projects_overview",
    "tasks_overview",
    "events_overview",
    "memory_overview",
    "other",
}

_CACHE_TTL_SECONDS = 120
_cache: dict[str, tuple[float, str]] = {}


def _cached(text: str) -> str | None:
    entry = _cache.get(text)

    if not entry:
        return None

    timestamp, intent = entry

    if time.monotonic() - timestamp > _CACHE_TTL_SECONDS:
        _cache.pop(text, None)
        return None

    return intent


async def detect_intent(text: str) -> str:
    """
    Возвращает интент сообщения. Никогда не бросает исключений:
    при сбое возвращает "other".
    """
    text = (text or "").strip()

    if not text:
        return "other"

    cached = _cached(text)

    if cached:
        return cached

    try:
        raw = await ask_llm(
            prompt=text,
            system_prompt=INTENT_SYSTEM_PROMPT,
        )
    except LLMUnavailableError:
        logger.warning("Классификатор интентов: модель недоступна")
        return "other"
    except Exception:
        logger.exception("Классификатор интентов: ошибка")
        return "other"

    intent = (raw or "").strip().lower().split()[0] if raw else "other"
    intent = intent.strip('".')

    if intent not in VALID_INTENTS:
        intent = "other"

    _cache[text] = (time.monotonic(), intent)

    return intent