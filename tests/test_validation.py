"""Тесты валидации данных менеджера задач."""
import pytest

from app.services.task_project_manager import validate_priority, validate_date


def test_validate_priority_valid():
    assert validate_priority(1) == 1
    assert validate_priority(3) == 3
    assert validate_priority(5) == 5


def test_validate_priority_string():
    assert validate_priority("1") == 1
    assert validate_priority("5") == 5


def test_validate_priority_invalid():
    assert validate_priority(0) is None
    assert validate_priority(6) is None
    assert validate_priority(-1) is None
    assert validate_priority(None) is None
    assert validate_priority("abc") is None


def test_validate_date_valid():
    assert validate_date("2026-12-29") == "2026-12-29"
    assert validate_date("2026-12-29T15:30") == "2026-12-29T15:30"
    assert validate_date("2026-12-29T15:30:00") == "2026-12-29T15:30:00"


def test_validate_date_invalid():
    assert validate_date("29.12.2026") is None
    assert validate_date("завтра") is None
    assert validate_date("") is None
    assert validate_date(None) is None
    assert validate_date("не дата") is None