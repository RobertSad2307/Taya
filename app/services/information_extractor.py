
import json
import re
from typing import Any

from app.core.logger import logger
from app.services.llm_client import ask_llm
from app.services.date_parser import parse_russian_datetime


EXTRACTION_PROMPT = """
Ты — модуль извлечения информации из сообщений пользователя личному ИИ-ассистенту.

Верни строго JSON, без Markdown и пояснений:

{
  "memories": [
    {
      "content": "Факт о пользователе",
      "category": "preference",
      "confidence": 0.95
    }
  ],
  "projects": [
    {
      "title": "Название проекта",
      "description": "Описание",
      "priority": 3,
      "status": "in_progress"
    }
  ],
  "tasks": [
    {
      "title": "Название конкретного действия",
      "description": "Подробности",
      "priority": 3,
      "due_at": null,
      "project": null
    }
  ],
  "events": [
    {
      "title": "Название события",
      "description": "Подробности",
      "start_at": null,
      "end_at": null,
      "location": null
    }
  ],
  "questions": []
}

ПРАВИЛА:

ВОСПОМИНАНИЯ:
- Сохраняй устойчивые факты о пользователе: предпочтения,
  интересы, навыки, долгосрочные цели, важные обстоятельства.
- Не сохраняй случайные фразы, шутки и временные состояния.
- Не превращай вопросы и предположения в факты.
- Не дублируй один факт разными словами.

ПРОЕКТЫ:
- Проект — продолжительная деятельность, состоящая из этапов
  или нескольких задач.
- Сохраняй только реально существующий или явно планируемый проект.
- Не создавай проект из просьбы перечислить проекты.

ЗАДАЧИ:
- Задача — действие, которое пользователь намерен выполнить.
- Сохраняй прямые поручения и выраженные намерения:
  «добавь задачу», «мне нужно сделать», «надо подготовить»,
  «хочу заняться», «планирую выполнить».
- «Завтра хочу позаниматься математикой» — задача, не событие.
- Не создавай задачи из вопросов, просьб показать список,
  примеров, гипотетических ситуаций и обычных рассуждений.
- Не создавай задачу из уже выполненного действия.
- Не дроби одну задачу на несколько без основания.
- Указывай срок в due_at, если он явно сообщён.

СОБЫТИЯ:
- Событие — встреча, занятие, урок, экзамен, поездка,
  мероприятие или другой факт, который должен произойти.
- «Завтра в 10 утра у меня занятие» — событие.
- «В пятницу встреча с преподавателем» — событие.
- Не превращай намерение выполнить действие в событие.
- Не создавай событие из обычной задачи.
- Указывай дату и время только если они есть в сообщении.
- Не придумывай место, дату или время.

ВОПРОСЫ:
- Вопросы пользователя записывай в questions.
- Не превращай вопрос в задачу, проект или воспоминание.

ОБЩИЕ ПРАВИЛА:
- Не додумывай факты.
- Если сомневаешься, не извлекай запись.
- При отсутствии информации используй пустые массивы.
- Приоритет: 1 — высокий, 5 — низкий, обычный — 3.
- Статусы проектов: planned, in_progress, waiting, completed, cancelled.
- Категории памяти: general, preference, interest, skill,
  goal, personal, work, education.

Верни только JSON.
"""


def _empty_result() -> dict:
    return {
        "memories": [],
        "projects": [],
        "tasks": [],
        "events": [],
        "questions": [],
    }


def _clean_text(value: Any, max_length: int = 1000) -> str | None:
    if not isinstance(value, str):
        return None

    value = re.sub(r"\s+", " ", value).strip()

    if not value:
        return None

    return value[:max_length]


def _extract_json(response: str) -> dict | None:
    if not response:
        return None

    cleaned = response.strip()
    cleaned = re.sub(
        r"^```(?:json)?\s*|\s*```$",
        "",
        cleaned,
        flags=re.IGNORECASE,
    ).strip()

    try:
        data = json.loads(cleaned)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        pass

    start = cleaned.find("{")
    end = cleaned.rfind("}")

    if start < 0 or end <= start:
        return None

    try:
        data = json.loads(cleaned[start:end + 1])
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        return None


def _priority(value: Any) -> int:
    try:
        return max(1, min(5, int(value)))
    except (TypeError, ValueError):
        return 3


def _confidence(value: Any) -> float:
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return 0.7


def _is_listing_or_question(message: str) -> bool:
    text = message.lower().strip()

    patterns = (
        r"^(какие|какая|какой|что|где|когда|сколько|почему|зачем)\b",
        r"^(перечисли|покажи|выведи|найди|назови)\b",
        r"^(расскажи|объясни)\s+(мне\s+)?(о|про|об)\b",
        r"^(над чем|чем)\s+я\s+сейчас\b",
    )

    return any(re.search(pattern, text) for pattern in patterns)


def _has_action_intent(message: str) -> bool:
    text = message.lower().replace("ё", "е")

    patterns = (
        r"\bхочу\b",
        r"\bнадо\b",
        r"\bнужно\b",
        r"\bнеобходимо\b",
        r"\bпланирую\b",
        r"\bсобираюсь\b",
        r"\bдолжен\b",
        r"\bдолжна\b",
        r"\bпредстоит\b",
        r"\bпора\b",
        r"\bмне бы хотелось\b",
    )

    return any(re.search(pattern, text) for pattern in patterns)


def _has_explicit_event(message: str, item: dict) -> bool:
    text = " ".join((
        message,
        str(item.get("title") or ""),
        str(item.get("description") or ""),
    )).lower()

    event_words = (
        r"\bвстреч\w*",
        r"\bзаняти\w*",
        r"\bурок\w*",
        r"\bлекци\w*",
        r"\bэкзамен\w*",
        r"\bзачет\w*",
        r"\bсобрани\w*",
        r"\bконцерт\w*",
        r"\bмероприят\w*",
        r"\bпоездк\w*",
        r"\bрейс\w*",
        r"\bдень рождения\b",
        r"\bприем\w*",
        r"\bконсультаци\w*",
    )

    return any(re.search(pattern, text) for pattern in event_words)


def _has_date_expression(text: str) -> bool:
    patterns = (
        r"\bсегодня\b",
        r"\bзавтра\b",
        r"\bпослезавтра\b",
        r"\bчерез\s+\d+\s+дн",
        r"\bдо\s+понедельник",
        r"\bдо\s+вторник",
        r"\bдо\s+сред",
        r"\bдо\s+четверг",
        r"\bдо\s+пятниц",
        r"\bдо\s+суббот",
        r"\bдо\s+воскресень",
        r"\bв\s+понедельник",
        r"\bв\s+вторник",
        r"\bво\s+вторник",
        r"\bв\s+среду",
        r"\bв\s+четверг",
        r"\bв\s+пятницу",
        r"\bв\s+субботу",
        r"\bв\s+воскресенье",
        r"\b\d{1,2}[./]\d{1,2}",
    )

    return any(re.search(pattern, text.lower()) for pattern in patterns)


def _normalize_result(data: dict, message: str) -> dict:
    result = _empty_result()

    categories = {
        "general",
        "preference",
        "interest",
        "skill",
        "goal",
        "personal",
        "work",
        "education",
    }

    statuses = {
        "planned",
        "in_progress",
        "waiting",
        "completed",
        "cancelled",
    }

    for item in data.get("memories", [])[:10]:
        if not isinstance(item, dict):
            continue

        content = _clean_text(item.get("content"), 700)
        confidence = _confidence(item.get("confidence"))

        if not content or confidence < 0.65:
            continue

        category = item.get("category", "general")
        if category not in categories:
            category = "general"

        result["memories"].append({
            "content": content,
            "category": category,
            "confidence": confidence,
        })

    for item in data.get("projects", [])[:5]:
        if not isinstance(item, dict):
            continue

        title = _clean_text(item.get("title"), 200)
        if not title:
            continue

        status = item.get("status", "in_progress")
        if status not in statuses:
            status = "in_progress"

        result["projects"].append({
            "title": title,
            "description": _clean_text(item.get("description")),
            "priority": _priority(item.get("priority")),
            "status": status,
        })

    listing_request = _is_listing_or_question(message)

    for item in data.get("tasks", [])[:10]:
        if not isinstance(item, dict) or listing_request:
            continue

        title = _clean_text(item.get("title"), 200)
        if not title:
            continue

        due_at = _clean_text(item.get("due_at"), 100)

        result["tasks"].append({
            "title": title,
            "description": _clean_text(item.get("description")),
            "priority": _priority(item.get("priority")),
            "due_at": due_at,
            "project": _clean_text(item.get("project"), 200),
        })

    for item in data.get("events", [])[:10]:
        if not isinstance(item, dict):
            continue

        title = _clean_text(item.get("title"), 200)
        if not title:
            continue

        # Модель иногда путает действие с событием.
        # Если пользователь выражает намерение и в тексте нет
        # признака самостоятельного события — переносим в задачи.
        if _has_action_intent(message) and not _has_explicit_event(message, item):
            if not listing_request:
                result["tasks"].append({
                    "title": title,
                    "description": _clean_text(item.get("description")),
                    "priority": 3,
                    "due_at": None,
                    "project": None,
                })
            continue

        if not _has_explicit_event(message, item):
            continue

        result["events"].append({
            "title": title,
            "description": _clean_text(item.get("description")),
            "start_at": _clean_text(item.get("start_at"), 100),
            "end_at": _clean_text(item.get("end_at"), 100),
            "location": _clean_text(item.get("location"), 300),
        })

    # Определяем, сколько записей претендуют на дату.
    temporal_items = (
        result["tasks"] + result["events"]
    )

    has_temporal_item = _has_date_expression(message)
    can_apply_global_date = (
        has_temporal_item and len(temporal_items) == 1
    )

    for item in result["tasks"]:
        item_text = " ".join((
            item.get("title") or "",
            item.get("description") or "",
        ))

        parsed = parse_russian_datetime(item_text)

        if parsed is None and can_apply_global_date:
            parsed = parse_russian_datetime(message)

        if parsed:
            item["due_at"] = parsed

    for item in result["events"]:
        item_text = " ".join((
            item.get("title") or "",
            item.get("description") or "",
        ))

        parsed = parse_russian_datetime(item_text)

        if parsed is None and can_apply_global_date:
            parsed = parse_russian_datetime(message)

        if parsed:
            item["start_at"] = parsed

    questions = data.get("questions", [])
    if isinstance(questions, list):
        result["questions"] = [
            text
            for value in questions[:5]
            if (text := _clean_text(value, 500))
        ]

    return result


async def extract_information(user_message: str) -> dict:
    if not user_message or not user_message.strip():
        return _empty_result()

    try:
        logger.info("Начато извлечение информации")

        prompt = (
            EXTRACTION_PROMPT
            + "\n\nСООБЩЕНИЕ ПОЛЬЗОВАТЕЛЯ:\n"
            + user_message.strip()
        )

        response = await ask_llm(prompt)
        data = _extract_json(response)

        if not data:
            logger.warning("Не удалось разобрать JSON извлечения")
            return _empty_result()

        result = _normalize_result(data, user_message)

        logger.info(
            "Извлечено: воспоминаний=%s, проектов=%s, задач=%s, событий=%s",
            len(result["memories"]),
            len(result["projects"]),
            len(result["tasks"]),
            len(result["events"]),
        )

        return result

    except Exception:
        logger.exception("Ошибка извлечения информации")
        return _empty_result()
