
import re

from app.core.logger import logger
from app.database.memory import save_memory
from app.database.tasks import create_task, get_tasks
from app.database.events import create_event, get_events
from app.database.projects import create_project, get_projects


ACTIVE_STATUSES = {"planned", "in_progress", "waiting"}


def normalize_name(value: str) -> str:
    value = (value or "").lower().replace("ё", "е")
    value = re.sub(r"[^\w\s]", " ", value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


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


async def find_or_create_project(item: dict):
    title = item.get("title")

    if not title or not title.strip():
        return None

    normalized = normalize_name(title)
    projects = await get_projects(limit=200)

    for project in projects:
        if normalize_name(project.get("title", "")) == normalized:
            return project["id"]

    return await create_project(
        title=title.strip(),
        description=item.get("description"),
        priority=item.get("priority", 3),
        status=item.get("status", "in_progress"),
    )


async def find_project_id(project_title: str):
    if not project_title:
        return None

    normalized = normalize_name(project_title)
    projects = await get_projects(limit=200)

    for project in projects:
        if normalize_name(project.get("title", "")) == normalized:
            return project["id"]

    return None


async def find_duplicate_task(
    title: str,
    project_id: int | None = None,
):
    """
    Ищет активную задачу с точно таким же нормализованным названием.
    Не объединяет просто похожие по смыслу задачи.
    """
    normalized = normalize_name(title)

    if not normalized:
        return None

    tasks = await get_tasks()

    for raw_task in tasks:
        task = _task_as_dict(raw_task)

        if task.get("status") not in ACTIVE_STATUSES:
            continue

        if normalize_name(task.get("title", "")) != normalized:
            continue

        existing_project_id = task.get("project_id")

        # Если проект указан у обеих задач, он должен совпадать.
        if (
            project_id is not None
            and existing_project_id is not None
            and project_id != existing_project_id
        ):
            continue

        return task.get("id")

    return None


async def find_duplicate_event(item: dict):
    title = item.get("title")

    if not title:
        return None

    normalized = normalize_name(title)
    start_at = item.get("start_at")

    events = await get_events(limit=200)

    for event in events:
        if normalize_name(event.get("title", "")) != normalized:
            continue

        old_start = event.get("start_at")

        # Если дата известна только у одной записи,
        # безопаснее считать их разными событиями.
        if bool(start_at) != bool(old_start):
            continue

        # Если обе даты известны, они должны совпасть.
        if start_at and old_start and start_at != old_start:
            continue

        return event.get("id")

    return None


async def save_extracted_information(
    data: dict,
    source: str = "conversation",
):
    """
    Сохраняет извлечённую информацию в SQLite.
    Существующие записи не удаляет.
    """
    result = {
        "memories_saved": 0,
        "memories_skipped": 0,
        "projects_saved": 0,
        "projects_skipped": 0,
        "tasks_saved": 0,
        "tasks_skipped": 0,
        "events_saved": 0,
        "events_skipped": 0,
        "errors": 0,
    }

    if not isinstance(data, dict):
        return result

    # Воспоминания
    for item in data.get("memories", []):
        try:
            if not isinstance(item, dict):
                result["memories_skipped"] += 1
                continue

            content = item.get("content")

            if not content:
                result["memories_skipped"] += 1
                continue

            await save_memory(
                content=content,
                category=item.get("category", "general"),
                confidence=item.get("confidence", 0.7),
                source=source,
            )

            result["memories_saved"] += 1

        except Exception:
            result["errors"] += 1
            logger.exception("Ошибка сохранения воспоминания")

    # Проекты
    for item in data.get("projects", []):
        try:
            if not isinstance(item, dict) or not item.get("title"):
                result["projects_skipped"] += 1
                continue

            before = await get_projects(limit=200)
            old_titles = {
                normalize_name(project.get("title", ""))
                for project in before
            }

            await find_or_create_project(item)

            if normalize_name(item["title"]) in old_titles:
                result["projects_skipped"] += 1
            else:
                result["projects_saved"] += 1

        except Exception:
            result["errors"] += 1
            logger.exception("Ошибка сохранения проекта")

    # Задачи
    for item in data.get("tasks", []):
        try:
            if not isinstance(item, dict) or not item.get("title"):
                result["tasks_skipped"] += 1
                continue

            project_id = None

            if item.get("project"):
                project_id = await find_project_id(item["project"])

            duplicate_id = await find_duplicate_task(
                item["title"],
                project_id=project_id,
            )

            if duplicate_id is not None:
                result["tasks_skipped"] += 1

                logger.info(
                    "Повторная активная задача пропущена: %s (ID %s)",
                    item["title"],
                    duplicate_id,
                )
                continue

            await create_task(
                title=item["title"],
                description=item.get("description"),
                priority=item.get("priority", 3),
                due_at=item.get("due_at"),
                project_id=project_id,
            )

            result["tasks_saved"] += 1

        except Exception:
            result["errors"] += 1
            logger.exception("Ошибка сохранения задачи")

    # События
    for item in data.get("events", []):
        try:
            if not isinstance(item, dict) or not item.get("title"):
                result["events_skipped"] += 1
                continue

            duplicate_id = await find_duplicate_event(item)

            if duplicate_id is not None:
                result["events_skipped"] += 1

                logger.info(
                    "Повторное событие пропущено: %s (ID %s)",
                    item["title"],
                    duplicate_id,
                )
                continue

            await create_event(
                title=item["title"],
                description=item.get("description"),
                start_at=item.get("start_at"),
                end_at=item.get("end_at"),
                location=item.get("location"),
                source=source,
            )

            result["events_saved"] += 1

        except Exception:
            result["errors"] += 1
            logger.exception("Ошибка сохранения события")

    logger.info("Результат сохранения информации: %s", result)

    return result
