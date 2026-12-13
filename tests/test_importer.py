"""Тесты для app.services.importer."""
import pytest
from app.services.importer import validate_export


class TestValidateExport:
    def test_valid_export(self):
        data = {
            "memories": [{"id": 1, "content": "test"}],
            "tasks": [{"id": 1, "title": "task"}],
        }
        result = validate_export(data)
        assert "memories" in result
        assert "tasks" in result
        assert len(result["memories"]) == 1

    def test_empty_export_raises(self):
        with pytest.raises(ValueError):
            validate_export({})

    def test_non_dict_raises(self):
        with pytest.raises(ValueError):
            validate_export([1, 2, 3])

    def test_missing_id_rows_skipped(self):
        data = {"memories": [{"content": "no id"}, {"id": 5, "content": "has id"}]}
        result = validate_export(data)
        assert len(result["memories"]) == 1

    def test_non_list_table_skipped(self):
        data = {"memories": "not a list", "tasks": [{"id": 1}]}
        result = validate_export(data)
        assert "memories" not in result
        assert "tasks" in result