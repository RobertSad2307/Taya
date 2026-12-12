"""Тесты нормализации и сравнения текста."""
import pytest

from app.database.memory import normalize_text, similarity


def test_normalize_text_basic():
    assert normalize_text("Привет, Мир!") == "привет мир"


def test_normalize_text_empty():
    assert normalize_text("") == ""
    assert normalize_text(None) == ""


def test_normalize_text_cyrillic():
    assert normalize_text("Ёлка") == "елка"


def test_similarity_identical():
    assert similarity("тест", "тест") == 1.0


def test_similarity_similar():
    score = similarity("Мой любимый цвет — синий", "Мой любимый цвет синий")
    assert score > 0.9


def test_similarity_different():
    score = similarity("синий цвет", "красный автомобиль")
    assert score < 0.5


def test_similarity_empty():
    assert similarity("", "тест") == 0.0
    assert similarity("тест", "") == 0.0
    assert similarity(None, None) == 0.0