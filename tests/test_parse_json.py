"""Тесты парсера JSON из ответов модели."""
import pytest

from app.services.task_project_manager import parse_json


def test_parse_json_valid():
    result = parse_json('{"entity": "task", "action": "create", "title": "Тест"}')
    assert result is not None
    assert result["entity"] == "task"
    assert result["action"] == "create"


def test_parse_json_with_markdown():
    result = parse_json('```json\n{"entity": "task", "action": "list"}\n```')
    assert result is not None
    assert result["entity"] == "task"


def test_parse_json_with_extra_text():
    result = parse_json('Вот результат: {"entity": "project", "action": "create"} конец')
    assert result is not None
    assert result["entity"] == "project"


def test_parse_json_invalid():
    result = parse_json("не JSON совсем")
    assert result is None


def test_parse_json_empty():
    result = parse_json("")
    assert result is None
    result = parse_json(None)
    assert result is None


def test_parse_json_array_not_dict():
    result = parse_json("[1, 2, 3]")
    assert result is None