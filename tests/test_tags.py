"""Тесты для app.database.tags."""
import pytest
import aiosqlite
from pathlib import Path

from app.database.db import DB_PATH


@pytest.fixture
async def db_setup(temp_db):
    """Фикстура: инициализирует БД с таблицами тегов."""
    yield


@pytest.mark.asyncio
async def test_get_or_create_tag(temp_db):
    from app.database.tags import get_or_create_tag

    tag_id = await get_or_create_tag("test_tag")
    assert tag_id is not None
    assert tag_id > 0

    # Повторный вызов — тот же id
    tag_id2 = await get_or_create_tag("test_tag")
    assert tag_id == tag_id2


@pytest.mark.asyncio
async def test_empty_tag_raises(temp_db):
    from app.database.tags import get_or_create_tag

    with pytest.raises(ValueError):
        await get_or_create_tag("")


@pytest.mark.asyncio
async def test_tag_memory(temp_db):
    from app.database.tags import tag_memory, get_memory_tags
    from app.database.memory import save_memory

    mem_id = await save_memory(content="test content for tags")
    await tag_memory(mem_id, "work")

    tags = await get_memory_tags(mem_id)
    assert "work" in tags


@pytest.mark.asyncio
async def test_search_by_tag(temp_db):
    from app.database.tags import tag_memory, search_by_tag
    from app.database.memory import save_memory

    mem_id = await save_memory(content="searchable content")
    await tag_memory(mem_id, "searchable")

    results = await search_by_tag("searchable")
    assert len(results) >= 1


@pytest.mark.asyncio
async def test_get_all_tags(temp_db):
    from app.database.tags import tag_memory, get_all_tags
    from app.database.memory import save_memory

    mem_id = await save_memory(content="tagged content")
    await tag_memory(mem_id, "unique_tag_test")

    tags = await get_all_tags()
    tag_names = [t["name"] for t in tags]
    assert "unique_tag_test" in tag_names