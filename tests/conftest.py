"""
Общие фикстуры тестов.

Каждый тест работает со своей временной базой SQLite,
чтобы не трогать боевые данные.
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    """
    Подменяет путь базы данных на временный файл
    и переинициализирует все модули, использующие DB_PATH.
    """
    db_path = tmp_path / "test_taya.db"

    import app.database.db as db_module

    monkeypatch.setattr(db_module, "DB_PATH", db_path)

    # Модули, импортировавшие DB_PATH в момент импорта,
    # нужно переинициализировать.
    import app.database.memory as memory_module
    import app.database.tasks as tasks_module
    import app.database.projects as projects_module
    import app.database.events as events_module
    import app.database.history as history_module
    import app.database.queue as queue_module
    import app.database.tags as tags_module
    import app.database.recurring as recurring_module
    import app.services.workspace_context as workspace_module

    for module in (
        memory_module,
        tasks_module,
        projects_module,
        events_module,
        history_module,
        queue_module,
        tags_module,
        recurring_module,
        workspace_module,
    ):
        monkeypatch.setattr(module, "DB_PATH", db_path)

    # workspace_context использует _INITIALIZED флаг — сбрасываем его
    monkeypatch.setattr(workspace_module, "_INITIALIZED", False)

    import asyncio

    asyncio.run(db_module.init_db())

    yield db_path


@pytest.fixture
def fake_llm(monkeypatch):
    """
    Подменяет провайдер LLM на фиктивный.
    Возвращает объект с атрибутом response, который тест может менять.
    """
    from app.services import llm_client

    class FakeProvider:
        def __init__(self):
            self.response = "фиктивный ответ"
            self.calls: list[dict] = []

        async def complete(self, prompt, system_prompt):
            self.calls.append(
                {"prompt": prompt, "system_prompt": system_prompt}
            )
            return self.response

    provider = FakeProvider()
    llm_client.set_provider(provider)

    yield provider

    llm_client.set_provider(None)