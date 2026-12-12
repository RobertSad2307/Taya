"""Тесты для scheduler (напоминаний)."""
import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.scheduler.reminders import (
    _get_upcoming_events,
    _get_overdue_tasks,
    _get_due_soon_tasks,
    _format_time,
    check_and_notify,
)


class TestFormatTime:
    """Тесты форматирования времени."""

    def test_valid_iso(self):
        result = _format_time("2024-01-15T14:30:00+00:00")
        assert "14:30" in result

    def test_none(self):
        assert _format_time(None) == "?"

    def test_invalid(self):
        assert _format_time("not-a-date") == "not-a-date"

    def test_empty(self):
        assert _format_time("") == "?"


class TestCheckAndNotify:
    """Тесты основной логики напоминаний."""

    @pytest.mark.asyncio
    async def test_no_reminders(self, tmp_path, monkeypatch):
        """Пустая БД — нет напоминаний."""
        import app.database.db as db_module
        test_db = tmp_path / "test.db"
        monkeypatch.setattr(db_module, "DB_PATH", test_db)
        monkeypatch.setattr("app.scheduler.reminders.DB_PATH", test_db)

        # Инициализируем пустую БД
        from app.database.db import init_db
        await init_db()

        mock_bot = AsyncMock()
        result = await check_and_notify(mock_bot)
        assert result is None