"""Тесты слоя памяти: сохранение, дедупликация, FTS-поиск."""
import pytest

from app.database.memory import (
    deactivate_memory,
    get_recent_memories,
    save_memory,
    search_memories,
    similarity,
)


async def test_save_and_search_memory(temp_db):
    memory_id = await save_memory(
        content="Пользователь изучает математический анализ",
        category="education",
    )

    assert memory_id is not None

    results = await search_memories("анализ")
    assert len(results) >= 1
    assert any("анализ" in str(r["content"] if hasattr(r, "keys") else r[1]) for r in results)


async def test_search_prefix_matching(temp_db):
    """FTS должен находить по началу слова."""
    await save_memory(content="предпочитаю тёмный интерфейс", category="preference")

    results = await search_memories("предпоч")
    assert len(results) >= 1


async def test_search_no_results(temp_db):
    await save_memory(content="закупить milk в магазине", category="general")

    results = await search_memories("абракадабра")
    assert results == []


async def test_duplicate_memory_updates_instead_of_insert(temp_db):
    """Почти идентичный текст должен обновить запись, а не создать новую."""
    first = await save_memory(content="Мой любимый цвет — синий", category="preference")
    second = await save_memory(content="Мой любимый цвет — синий.", category="preference")

    assert first == second

    recent = await get_recent_memories(limit=10)
    active = [r for r in recent if (r["content"] if hasattr(r, "keys") else r[1])]
    assert len(active) == 1


async def test_empty_content_raises(temp_db):
    with pytest.raises(ValueError):
        await save_memory(content="   ")


async def test_deactivate_memory(temp_db):
    memory_id = await save_memory(content="временный факт", category="general")
    await deactivate_memory(memory_id)

    results = await search_memories("временный")
    assert results == []


def test_similarity_basic():
    assert similarity("привет мир", "привет мир") == 1.0
    assert similarity("", "текст") == 0.0
    assert 0.0 < similarity("машина", "машину") < 1.0