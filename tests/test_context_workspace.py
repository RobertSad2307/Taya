"""Тесты билдера контекста и рабочего пространства."""
import pytest

from app.services.context_builder import (
    normalize,
    tokenize,
    relevance,
    has_phrase,
    collect_memories,
    collect_projects,
    collect_tasks,
)
from app.services.workspace_context import (
    get_workspace_state,
    set_workspace_state,
    add_conversation_turn,
    get_recent_conversation,
    build_workspace_context,
)
from app.database.memory import save_memory
from app.database.projects import create_project
from app.database.tasks import create_task


def test_normalize():
    assert normalize("Привет, Мир!") == "привет мир"
    assert normalize("") == ""


def test_tokenize():
    tokens = tokenize("какие у меня проекты")
    #_stop words filtered, meaningful words kept
    assert "проекты" in tokens or "проект" in tokens


def test_relevance_identical():
    score = relevance("математический анализ", "математический анализ")
    assert score == 1.0


def test_relevance_no_overlap():
    score = relevance("математика", "программирование python")
    assert score < 0.5


def test_has_phrase_true():
    assert has_phrase("какие у меня проекты", ("какие у меня проекты",))


def test_has_phrase_false():
    assert not has_phrase("привет как дела", ("какие у меня проекты",))


async def test_collect_memories_empty(temp_db):
    memories = await collect_memories("что ты помнишь?")
    assert memories == []


async def test_collect_memories_with_data(temp_db):
    await save_memory(content="Пользователь любит Python", category="preference")

    memories = await collect_memories("python")
    assert len(memories) >= 1


async def test_collect_projects_empty(temp_db):
    projects = await collect_projects("мои проекты")
    assert projects == []


async def test_collect_projects_with_data(temp_db):
    await create_project(title="Проект Тая", status="in_progress")

    # Use cached_intent to trigger projects_overview path
    projects = await collect_projects("что угодно", cached_intent="projects_overview")
    assert len(projects) >= 1


async def test_collect_tasks_empty(temp_db):
    tasks = await collect_tasks("какие у меня задачи")
    assert tasks == []


async def test_collect_tasks_with_data(temp_db):
    await create_task(title="Написать тесты")

    # collect_tasks returns all active tasks when query matches
    tasks = await collect_tasks("какие у меня задачи")
    assert len(tasks) >= 1


async def test_workspace_state_default(temp_db):
    state = await get_workspace_state()
    assert state["active_project"] is None
    assert state["current_dir"] == "."


async def test_workspace_state_set(temp_db):
    await set_workspace_state(
        active_project="мой_проект",
        current_dir="мой_проект",
        set_project=True,
        set_dir=True,
    )

    state = await get_workspace_state()
    assert state["active_project"] == "мой_проект"
    assert state["current_dir"] == "мой_проект"


async def test_conversation_turns(temp_db):
    await add_conversation_turn("user", "привет")
    await add_conversation_turn("assistant", "привет!")

    turns = await get_recent_conversation(limit=10)
    assert len(turns) >= 2


async def test_build_workspace_context(temp_db):
    context = await build_workspace_context()
    assert isinstance(context, str)