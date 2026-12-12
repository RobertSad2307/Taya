"""Тесты менеджера задач и проектов (управление через БД)."""
import pytest

from app.services.task_project_manager import (
    create_new_project,
    create_new_task,
    list_projects,
    list_tasks,
    validate_date,
    validate_priority,
)


async def test_create_project_and_task(temp_db):
    result = await create_new_project({"title": "Проект Тая"})
    assert "создан" in result.lower() or "📂" in result

    result = await create_new_task({"title": "Написать тесты"})
    assert "создана" in result.lower() or "📌" in result

    projects = await list_projects()
    assert "Проект Тая" in projects

    tasks = await list_tasks({"filters": {}})
    assert "Написать тесты" in tasks


async def test_create_task_empty_title(temp_db):
    result = await create_new_task({"title": ""})
    assert "назовём" in result.lower() or "название" in result.lower()


def test_validate_priority():
    assert validate_priority(3) == 3
    assert validate_priority("1") == 1
    assert validate_priority(0) is None
    assert validate_priority(6) is None
    assert validate_priority(None) is None


def test_validate_date():
    assert validate_date("2026-12-29") == "2026-12-29"
    assert validate_date("2026-12-29T10:00:00") == "2026-12-29T10:00:00"
    assert validate_date("не дата") is None
    assert validate_date(None) is None