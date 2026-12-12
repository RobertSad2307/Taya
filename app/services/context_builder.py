
import re

from app.core.logger import logger
from app.database.memory import search_memories, get_recent_memories
from app.database.projects import get_projects
from app.database.tasks import get_tasks
from app.database.events import get_events
from app.services.intent_classifier import detect_intent


ACTIVE_STATUSES = {"planned", "in_progress", "waiting"}


PROJECT_OVERVIEW_PHRASES = (
    "какие у меня проекты",
    "какие у меня сейчас проекты",
    "мои проекты",
    "над чем я работаю",
    "над чем сейчас работаю",
    "над чем я сейчас работаю",
    "чем я занимаюсь",
    "текущие проекты",
    "активные проекты",
    "мои текущие дела",
)

TASK_OVERVIEW_PHRASES = (
    "какие у меня задачи",
    "какие у меня сейчас задачи",
    "мои задачи",
    "что мне нужно сделать",
    "что мне надо сделать",
    "что осталось сделать",
    "какие дела",
    "мои дела",
    "что у меня запланировано",
    "список задач",
    "что висит",
)

EVENT_OVERVIEW_PHRASES = (
    "какие у меня события",
    "мои события",
    "что у меня по расписанию",
    "мое расписание",
    "мои встречи",
    "ближайшие события",
)

MEMORY_OVERVIEW_PHRASES = (
    "что ты помнишь обо мне",
    "что ты обо мне знаешь",
    "что ты помнишь",
    "расскажи обо мне",
    "мои предпочтения",
)


def normalize(text: str) -> str:
    text = (text or "").lower().replace("ё", "е")
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def tokenize(text: str) -> set[str]:
    stop_words = {
        "это", "как", "что", "где", "когда", "для", "или",
        "мне", "меня", "мои", "мой", "моя", "мое", "могу",
        "есть", "был", "была", "быть", "над", "чем", "сейчас",
        "у", "в", "на", "по", "и", "а", "но", "из", "к",
        "со", "от", "до", "за", "об", "про", "ты", "я",
        "какие", "какой", "какая", "текущий", "текущие",
    }

    return {
        word
        for word in normalize(text).split()
        if len(word) >= 3 and word not in stop_words
    }


def has_phrase(text: str, phrases: tuple[str, ...]) -> bool:
    normalized = normalize(text)
    return any(normalize(phrase) in normalized for phrase in phrases)


def relevance(query: str, content: str) -> float:
    query_tokens = tokenize(query)
    content_tokens = tokenize(content)

    if not query_tokens or not content_tokens:
        return 0.0

    overlap = query_tokens & content_tokens
    return len(overlap) / len(query_tokens)


def _task_as_dict(task):
    if isinstance(task, dict):
        return task

    return {
        "id": task[0],
        "title": task[1],
        "description": task[2],
        "status": task[3],
        "priority": task[4],
        "due_at": task[5],
        "created_at": task[6],
        "project_id": task[7] if len(task) > 7 else None,
    }


def _is_project_task_query(query: str) -> bool:
    text = normalize(query)

    patterns = (
        r"\bзадач\w*\s+.*\bпроект\w*\b",
        r"\bпроект\w*\s+.*\bзадач\w*\b",
        r"\bчто\s+входит\s+в\s+проект",
        r"\bзадачи\s+внутри\s+проекта",
    )

    return any(re.search(pattern, text) for pattern in patterns)


def _memory_as_dict(memory):
    if isinstance(memory, dict):
        return memory

    return {
        "id": memory[0],
        "content": memory[1],
        "category": memory[2],
        "confidence": memory[3],
        "created_at": memory[4] if len(memory) > 4 else None,
    }


async def collect_memories(query: str, cached_intent: str | None = None):
    if (
        cached_intent == "memory_overview"
        or has_phrase(query, MEMORY_OVERVIEW_PHRASES)
    ):
        memories = await get_recent_memories(limit=30)
    else:
        memories = await search_memories(query, limit=15)

    return [_memory_as_dict(memory) for memory in memories]


async def collect_projects(query: str, cached_intent: str | None = None):
    projects = await get_projects(limit=200)

    if (
        cached_intent == "projects_overview"
        or has_phrase(query, PROJECT_OVERVIEW_PHRASES)
    ):
        return [
            project for project in projects
            if project.get("status") in ACTIVE_STATUSES
        ][:50]

    query_tokens = tokenize(query)

    if not query_tokens:
        return []

    scored = []

    for project in projects:
        if project.get("status") not in ACTIVE_STATUSES:
            continue

        content = " ".join((
            str(project.get("title") or ""),
            str(project.get("description") or ""),
        ))

        score = relevance(query, content)

        if score >= 0.2:
            scored.append((score, project))

    scored.sort(key=lambda item: item[0], reverse=True)

    return [project for _, project in scored[:15]]


async def collect_tasks(query: str, projects=None, cached_intent: str | None = None):
    raw_tasks = await get_tasks()

    active_tasks = [
        _task_as_dict(task)
        for task in raw_tasks
        if _task_as_dict(task).get("status") in ACTIVE_STATUSES
    ]

    # Запрос полного списка задач.
    if (
        cached_intent == "tasks_overview"
        or has_phrase(query, TASK_OVERVIEW_PHRASES)
    ):
        return active_tasks[:100]

    # Запрос задач внутри найденного проекта.
    if projects and (
        _is_project_task_query(query)
        or has_phrase(query, PROJECT_OVERVIEW_PHRASES)
    ):
        project_ids = {
            project["id"]
            for project in projects
        }

        return [
            task for task in active_tasks
            if task.get("project_id") in project_ids
        ][:100]

    scored = []

    for task in active_tasks:
        content = " ".join((
            str(task.get("title") or ""),
            str(task.get("description") or ""),
        ))

        score = relevance(query, content)

        if score >= 0.25:
            scored.append((score, task))

    scored.sort(key=lambda item: item[0], reverse=True)

    return [task for _, task in scored[:20]]


async def collect_events(query: str, cached_intent: str | None = None):
    events = await get_events(limit=200)

    if (
        cached_intent == "events_overview"
        or has_phrase(query, EVENT_OVERVIEW_PHRASES)
    ):
        return [
            event for event in events
            if event.get("status", "planned") in ACTIVE_STATUSES
        ][:50]

    scored = []

    for event in events:
        content = " ".join((
            str(event.get("title") or ""),
            str(event.get("description") or ""),
            str(event.get("location") or ""),
        ))

        score = relevance(query, content)

        if score >= 0.25:
            scored.append((score, event))

    scored.sort(key=lambda item: item[0], reverse=True)

    return [event for _, event in scored[:15]]


def format_context(memories, projects, tasks, events):
    sections = []

    if memories:
        lines = ["ВОСПОМИНАНИЯ О ПОЛЬЗОВАТЕЛЕ:"]

        for memory in memories:
            if isinstance(memory, dict):
                content = memory.get("content", "")
                category = memory.get("category", "general")
            else:
                content = memory[1]
                category = memory[2]

            lines.append(f"- [{category}] {content}")

        sections.append("\n".join(lines))

    shown_task_ids = set()

    if projects:
        lines = ["АКТИВНЫЕ ПРОЕКТЫ:"]

        for project in projects:
            lines.append(
                f"\nПроект: {project.get('title', 'Без названия')}"
            )

            if project.get("description"):
                lines.append(
                    f"Описание: {project['description']}"
                )

            lines.append(
                f"Статус: {project.get('status', 'не указан')}"
            )

            project_tasks = [
                task for task in tasks
                if task.get("project_id") == project["id"]
            ]

            if project_tasks:
                lines.append("Задачи проекта:")

                for task in project_tasks:
                    shown_task_ids.add(task["id"])

                    task_line = (
                        f"- {task.get('title', 'Без названия')} "
                        f"(приоритет: {task.get('priority', 3)})"
                    )

                    if task.get("due_at"):
                        task_line += f", срок: {task['due_at']}"

                    lines.append(task_line)

        sections.append("\n".join(lines))

    remaining_tasks = [
        task for task in tasks
        if task.get("id") not in shown_task_ids
    ]

    if remaining_tasks:
        lines = ["АКТИВНЫЕ ЗАДАЧИ:"]

        for task in remaining_tasks:
            line = (
                f"- {task.get('title', 'Без названия')} "
                f"(приоритет: {task.get('priority', 3)})"
            )

            if task.get("due_at"):
                line += f", срок: {task['due_at']}"

            if task.get("description"):
                line += f"\n  Подробности: {task['description']}"

            lines.append(line)

        sections.append("\n".join(lines))

    if events:
        lines = ["СОБЫТИЯ:"]

        for event in events:
            line = f"- {event.get('title', 'Без названия')}"

            if event.get("start_at"):
                line += f", начало: {event['start_at']}"

            if event.get("end_at"):
                line += f", окончание: {event['end_at']}"

            if event.get("location"):
                line += f", место: {event['location']}"

            if event.get("description"):
                line += f"\n  Подробности: {event['description']}"

            lines.append(line)

        sections.append("\n".join(lines))

    if not sections:
        return ""

    return (
        "\n\n--- ИНФОРМАЦИЯ ИЗ ДОЛГОСРОЧНОЙ ПАМЯТИ ---\n"
        + "\n\n".join(sections)
        + "\n--- КОНЕЦ ИНФОРМАЦИИ ИЗ ПАМЯТИ ---"
    )


# Кэш сформированного контекста (ключ = нормализованный запрос)
from app.utils.cache import BoundedTTLCache as _BoundedCache
_context_cache: _BoundedCache[str, str] = _BoundedCache(max_size=64, ttl=30.0)


async def build_context(query: str) -> str:
    """Формирует контекст из БД для подстановки в системный промпт.

    Результат кэшируется на 30 секунд — повторные вопросы
    о том же не обращаются к БД заново.
    """
    cache_key = normalize(query)

    cached = _context_cache.get(cache_key)
    if cached is not None:
        return cached

    try:
        # Интент определяет LLM-классификатор; при сбое — None,
        # и тогда работают прежние фразовые детекторы.
        cached_intent = await detect_intent(query)

        projects = await collect_projects(query, cached_intent)
        tasks = await collect_tasks(query, projects, cached_intent)
        memories = await collect_memories(query, cached_intent)
        events = await collect_events(query, cached_intent)

        result = format_context(
            memories=memories,
            projects=projects,
            tasks=tasks,
            events=events,
        )

        _context_cache.put(cache_key, result)
        return result

    except Exception:
        logger.exception("Ошибка формирования контекста")
        return ""
