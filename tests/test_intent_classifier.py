"""Тесты классификатора интентов."""
import pytest

from app.services import intent_classifier


@pytest.fixture(autouse=True)
def clear_cache():
    intent_classifier._cache.clear()
    yield
    intent_classifier._cache.clear()


async def test_detect_intent_with_fake_llm(fake_llm):
    fake_llm.response = "tasks_overview"

    intent = await intent_classifier.detect_intent("что у меня по делам?")
    assert intent == "tasks_overview"


async def test_invalid_response_falls_back_to_other(fake_llm):
    fake_llm.response = "какая-то дичь от модели"

    intent = await intent_classifier.detect_intent("привет")
    assert intent == "other"


async def test_cache_used(fake_llm):
    fake_llm.response = "projects_overview"

    first = await intent_classifier.detect_intent("мои проекты")
    second = await intent_classifier.detect_intent("мои проекты")

    assert first == second
    # Модель должна быть дёрнута только один раз.
    assert len(fake_llm.calls) == 1


async def test_empty_text_returns_other():
    intent = await intent_classifier.detect_intent("")
    assert intent == "other"