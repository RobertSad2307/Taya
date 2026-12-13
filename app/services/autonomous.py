"""
Автономное управление Таей.

Этот модуль предоставляет Тате полный доступ к её возможностям:
- Управление базой данных (задачи, проекты, память, расписание)
- Выполнение команд Telegram
- Автономные действия по запросу владельца

Тая может сама вызывать эти функции, когда владелец просит
что-то сделать, вместо того чтобы просто отвечать текстом.
"""
from __future__ import annotations

from typing import Any

from app.core.logger import logger
from app.database.tasks import (
    create_task,
    get_tasks,
    update_task_status,
    update_task,
    delete_task,
    delete_all_tasks,
)
from app.database.projects import (
    create_project,
    get_projects,
    update_project,
    delete_project,
    delete_all_projects,
)
from app.database.schedule import (
    add_class,
    get_schedule,
    delete_class,
    clear_schedule,
    DAYS_RU,
)
from app.database.memory import save_memory, search_memories, get_recent_memories


# ============================================================
# УПРАВЛЕНИЕ ЗАДАЧАМИ
# ============================================================

async def autonomous_create_task(
    title: str,
    description: str | None = None,
    priority: int = 3,
    due_at: str | None = None,
    project_id: int | None = None,
) -> dict:
    """Создаёт задачу и возвращает информацию о ней."""
    task_id = await create_task(
        title=title,
        description=description,
        priority=priority,
        due_at=due_at,
        project_id=project_id,
    )
    return {
        "id": task_id,
        "title": title,
        "status": "planned",
        "priority": priority,
        "due_at": due_at,
    }


async def autonomous_complete_task(task_id: int) -> bool:
    """Отмечает задачу как выполненную."""
    return await update_task_status(task_id, "completed")


async def autonomous_delete_task(task_id: int) -> bool:
    """Удаляет задачу из базы."""
    return await delete_task(task_id)


async def autonomous_delete_all_tasks() -> int:
    """Удаляет все задачи. Возвращает количество удалённых."""
    return await delete_all_tasks()


async def autonomous_list_tasks(status: str | None = None) -> list[dict]:
    """Возвращает список задач."""
    tasks = await get_tasks(status=status)
    result = []
    for task in tasks:
        if isinstance(task, dict):
            result.append(task)
        else:
            result.append({
                "id": task[0],
                "title": task[1],
                "description": task[2],
                "status": task[3],
                "priority": task[4],
                "due_at": task[5],
                "created_at": task[6],
                "project_id": task[7] if len(task) > 7 else None,
            })
    return result


# ============================================================
# УПРАВЛЕНИЕ ПРОЕКТАМИ
# ============================================================

async def autonomous_create_project(
    title: str,
    description: str | None = None,
    priority: int = 3,
    status: str = "in_progress",
) -> dict:
    """Создаёт проект и возвращает информацию о нём."""
    project_id = await create_project(
        title=title,
        description=description,
        priority=priority,
        status=status,
    )
    return {
        "id": project_id,
        "title": title,
        "status": status,
        "priority": priority,
    }


async def autonomous_delete_project(project_id: int) -> bool:
    """Удаляет проект."""
    return await delete_project(project_id)


async def autonomous_delete_all_projects() -> int:
    """Удаляет все проекты. Возвращает количество удалённых."""
    return await delete_all_projects()


async def autonomous_list_projects() -> list[dict]:
    """Возвращает список проектов."""
    projects = await get_projects(limit=200)
    result = []
    for project in projects:
        if isinstance(project, dict):
            result.append(project)
        else:
            result.append({
                "id": project[0],
                "title": project[1],
                "description": project[2],
                "status": project[3],
                "priority": project[4],
            })
    return result


# ============================================================
# УПРАВЛЕНИЕ РАСПИСАНИЕМ
# ============================================================

async def autonomous_add_class(
    day_of_week: int,
    start_time: str,
    end_time: str,
    subject: str,
    classroom: str | None = None,
    teacher: str | None = None,
) -> dict:
    """Добавляет занятие в расписание."""
    class_id = await add_class(
        day_of_week=day_of_week,
        start_time=start_time,
        end_time=end_time,
        subject=subject,
        classroom=classroom,
        teacher=teacher,
    )
    return {
        "id": class_id,
        "day_of_week": day_of_week,
        "day_name": DAYS_RU.get(day_of_week, "Неизвестно"),
        "start_time": start_time,
        "end_time": end_time,
        "subject": subject,
        "classroom": classroom,
        "teacher": teacher,
    }


async def autonomous_delete_class(class_id: int) -> bool:
    """Удаляет занятие из расписания."""
    return await delete_class(class_id)


async def autonomous_clear_schedule() -> int:
    """Очищает всё расписание. Возвращает количество удалённых."""
    return await clear_schedule()


async def autonomous_get_schedule(day_of_week: int | None = None) -> list[dict]:
    """Возвращает расписание."""
    return await get_schedule(day_of_week=day_of_week)


# ============================================================
# УПРАВЛЕНИЕ ПАМЯТЬЮ
# ============================================================

async def autonomous_save_memory(
    content: str,
    category: str = "general",
    confidence: float = 1.0,
    source: str = "autonomous",
) -> None:
    """Сохраняет воспоминание в память."""
    await save_memory(
        content=content,
        category=category,
        confidence=confidence,
        source=source,
    )


async def autonomous_search_memories(query: str, limit: int = 15) -> list[dict]:
    """Ищет воспоминания по запросу."""
    memories = await search_memories(query, limit=limit)
    result = []
    for memory in memories:
        if isinstance(memory, dict):
            result.append(memory)
        else:
            result.append({
                "id": memory[0],
                "content": memory[1],
                "category": memory[2],
                "confidence": memory[3],
            })
    return result


async def autonomous_get_recent_memories(limit: int = 30) -> list[dict]:
    """Возвращает последние воспоминания."""
    memories = await get_recent_memories(limit=limit)
    result = []
    for memory in memories:
        if isinstance(memory, dict):
            result.append(memory)
        else:
            result.append({
                "id": memory[0],
                "content": memory[1],
                "category": memory[2],
                "confidence": memory[3],
            })
    return result


# ============================================================
# ДИАГНОСТИКА И СТАТУС
# ============================================================

async def autonomous_get_status() -> dict:
    """Возвращает полную статистику базы данных."""
    import aiosqlite
    from app.database.db import DB_PATH

    async with aiosqlite.connect(DB_PATH) as db:
        # Задачи
        cursor = await db.execute("SELECT COUNT(*) FROM tasks WHERE status IN ('planned', 'in_progress', 'waiting')")
        row = await cursor.fetchone()
        active_tasks = row[0] if row else 0

        cursor = await db.execute("SELECT COUNT(*) FROM tasks WHERE status = 'completed'")
        row = await cursor.fetchone()
        completed_tasks = row[0] if row else 0

        # Проекты
        cursor = await db.execute("SELECT COUNT(*) FROM projects WHERE status IN ('planned', 'in_progress', 'waiting')")
        row = await cursor.fetchone()
        active_projects = row[0] if row else 0

        # Воспоминания
        cursor = await db.execute("SELECT COUNT(*) FROM memories WHERE is_active = 1")
        row = await cursor.fetchone()
        memories_count = row[0] if row else 0

        # Расписание
        cursor = await db.execute("SELECT COUNT(*) FROM class_schedule WHERE is_active = 1")
        row = await cursor.fetchone()
        schedule_count = row[0] if row else 0

    return {
        "active_tasks": active_tasks,
        "completed_tasks": completed_tasks,
        "active_projects": active_projects,
        "memories": memories_count,
        "schedule_classes": schedule_count,
    }