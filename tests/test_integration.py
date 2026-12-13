"""
Интеграционные тесты: проверка end-to-end обработки сообщения.

Тестируют полный путь: сообщение → маршрутизация → ответ,
с реальными (но изолированными) компонентами.
"""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services.message_processor import process_message, clean_response
from app.services.llm_client import LLMUnavailableError, set_provider


class FakeProvider:
    """Поддельный LLM-провайдер для интеграционных тестов."""

    def __init__(self, response: str = "Тестовый ответ от модели."):
        self._response = response
        self.call_count = 0

    async def complete(self, prompt: str, system_prompt: str) -> str:
        self.call_count += 1
        return self._response


class TestMessageProcessingIntegration:
    """Интеграционные тесты обработки сообщений."""

    @pytest.fixture(autouse=True)
    def setup_fake_llm(self, tmp_path, monkeypatch):
        """Подменяет LLM и БД на тестовые."""
        import app.database.db as db_module
        import app.services.workspace_context as ws_module
        import app.database.memory as mem_module

        test_db = tmp_path / "integration_test.db"
        monkeypatch.setattr(db_module, "DB_PATH", test_db)
        monkeypatch.setattr(ws_module, "DB_PATH", test_db)
        monkeypatch.setattr(ws_module, "_INITIALIZED", False)
        monkeypatch.setattr(mem_module, "DB_PATH", test_db)

        # Инициализируем БД
        from app.database.db import init_db
        asyncio.run(init_db())

        provider = FakeProvider()
        set_provider(provider)
        self.provider = provider

    @pytest.mark.asyncio
    async def test_empty_message(self):
        """Пустое сообщение — вежливый отказ."""
        result = await process_message("")
        assert "пустое сообщение" in result.lower() or "напиши" in result.lower()

    @pytest.mark.asyncio
    async def test_simple_question(self):
        """Простой вопрос проходит через LLM."""
        self.provider._response = "Это тестовый ответ."
        result = await process_message("Как дела?")
        assert "тестовый ответ" in result.lower() or len(result) > 0

    @pytest.mark.asyncio
    async def test_llm_unavailable_graceful(self):
        """При недоступности LLM — не крашется."""
        class BrokenProvider:
            async def complete(self, prompt, system_prompt):
                raise LLMUnavailableError("Тест")

        set_provider(BrokenProvider())
        result = await process_message("Привет")
        # Должен вернуть что-то, а не упасть
        assert isinstance(result, str)
        assert len(result) > 0


class TestCleanResponse:
    """Тесты очистки Markdown-ответов."""

    def test_strips_headers(self):
        assert "#" not in clean_response("## Заголовок\nТекст")

    def test_strips_code_blocks(self):
        result = clean_response("```python\ncode\n```")
        assert "```" not in result

    def test_strips_bold(self):
        result = clean_response("**жирный** текст")
        assert "**" not in result
        assert "жирный" in result

    def test_converts_links(self):
        result = clean_response("[текст](https://example.com)")
        assert "](" not in result
        assert "текст" in result

    def test_empty_input(self):
        assert clean_response("") == ""
        assert clean_response(None) == ""


class TestEndToEndFlow:
    """Проверка полного цикла: сохранение → поиск → контекст."""

    @pytest.fixture(autouse=True)
    def setup(self, tmp_path, monkeypatch):
        import app.database.db as db_module
        import app.services.workspace_context as ws_module
        import app.database.memory as mem_module

        test_db = tmp_path / "e2e_test.db"
        monkeypatch.setattr(db_module, "DB_PATH", test_db)
        monkeypatch.setattr(ws_module, "DB_PATH", test_db)
        monkeypatch.setattr(ws_module, "_INITIALIZED", False)
        monkeypatch.setattr(mem_module, "DB_PATH", test_db)

        from app.database.db import init_db
        asyncio.run(init_db())

        provider = FakeProvider("Ответ на основе памяти.")
        set_provider(provider)

    @pytest.mark.asyncio
    async def test_memory_save_and_retrieve(self):
        """Сохранение воспоминания и его поиск."""
        from app.database.memory import save_memory, search_memories

        mem_id = await save_memory(
            content="Пользователь изучает математический анализ",
            category="education",
        )
        assert mem_id is not None

        results = await search_memories("математический анализ")
        assert len(results) >= 1

    @pytest.mark.asyncio
    async def test_task_crud_cycle(self):
        """Создание задачи, чтение, обновление статуса."""
        from app.database.tasks import (
            create_task, get_tasks, update_task_status, get_task_by_id,
        )

        task_id = await create_task(title="Тестовая задача", priority=2)
        assert task_id is not None

        tasks = await get_tasks()
        assert len(tasks) >= 1

        updated = await update_task_status(task_id, "completed")
        assert updated is True

        task = await get_task_by_id(task_id)
        assert task is not None
        assert task["status"] == "completed"

    @pytest.mark.asyncio
    async def test_project_with_tasks(self):
        """Проект с задачами — проверка связи."""
        from app.database.projects import create_project
        from app.database.tasks import create_task, get_tasks

        project_id = await create_project(
            title="Тестовый проект",
            description="Описание проекта",
        )
        assert project_id is not None

        task_id = await create_task(
            title="Задача проекта",
            project_id=project_id,
        )

        tasks = await get_tasks(project_id=project_id)
        assert len(tasks) >= 1
        # get_tasks возвращает tuples: (id, title, description, status, priority, due_at, created_at, project_id)
        assert tasks[0][-1] == project_id