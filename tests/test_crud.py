"""Тесты CRUD операций для проектов и задач."""
import pytest

from app.database.projects import (
    create_project,
    get_projects,
    get_project_by_id,
    update_project,
    VALID_PROJECT_STATUSES,
)
from app.database.tasks import (
    create_task,
    get_tasks,
    get_task_by_id,
    update_task,
    update_task_status,
    VALID_STATUSES,
)


async def test_create_project(temp_db):
    project_id = await create_project(title="Новый проект")
    assert project_id is not None

    projects = await get_projects()
    assert len(projects) == 1
    assert projects[0]["title"] == "Новый проект"


async def test_create_project_empty_title(temp_db):
    with pytest.raises(ValueError):
        await create_project(title="")


async def test_create_project_invalid_priority(temp_db):
    with pytest.raises(ValueError):
        await create_project(title="Тест", priority=0)


async def test_create_project_invalid_status(temp_db):
    with pytest.raises(ValueError):
        await create_project(title="Тест", status="неизвестный")


async def test_get_project_by_id(temp_db):
    project_id = await create_project(title="Проект А")

    project = await get_project_by_id(project_id)
    assert project is not None
    assert project["title"] == "Проект А"

    missing = await get_project_by_id(99999)
    assert missing is None


async def test_update_project(temp_db):
    project_id = await create_project(title="Старое название")

    result = await update_project(project_id, title="Новое название")
    assert result is True

    project = await get_project_by_id(project_id)
    assert project["title"] == "Новое название"


async def test_update_project_nonexistent(temp_db):
    result = await update_project(99999, title="Тест")
    assert result is False


async def test_create_task(temp_db):
    task_id = await create_task(title="Новая задача")
    assert task_id is not None

    tasks = await get_tasks()
    assert len(tasks) == 1


async def test_create_task_empty_title(temp_db):
    with pytest.raises(ValueError):
        await create_task(title="")


async def test_create_task_invalid_priority(temp_db):
    with pytest.raises(ValueError):
        await create_task(title="Тест", priority=6)


async def test_task_with_project(temp_db):
    project_id = await create_project(title="Проект")
    task_id = await create_task(title="Задача", project_id=project_id)

    tasks = await get_tasks(project_id=project_id)
    assert len(tasks) == 1


async def test_update_task_status(temp_db):
    task_id = await create_task(title="Задача")

    result = await update_task_status(task_id, "in_progress")
    assert result is True

    tasks = await get_tasks(status="in_progress")
    assert len(tasks) == 1


async def test_update_task_status_invalid(temp_db):
    task_id = await create_task(title="Задача")

    with pytest.raises(ValueError):
        await update_task_status(task_id, "неизвестный_статус")


async def test_update_task(temp_db):
    task_id = await create_task(title="Старое название")

    result = await update_task(task_id, title="Новое название")
    assert result is True

    task = await get_task_by_id(task_id)
    assert task["title"] == "Новое название"


async def test_get_tasks_filter_by_status(temp_db):
    await create_task(title="Задача 1")
    task_id = await create_task(title="Задача 2")

    await update_task_status(task_id, "completed")

    planned = await get_tasks(status="planned")
    assert len(planned) == 1

    completed = await get_tasks(status="completed")
    assert len(completed) == 1