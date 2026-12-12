"""Тесты парсера русских дат."""
from datetime import date

from app.services.date_parser import parse_russian_datetime


def test_today():
    assert parse_russian_datetime("сегодня") == date.today().isoformat()


def test_tomorrow():
    from datetime import timedelta
    expected = (date.today() + timedelta(days=1)).isoformat()
    assert parse_russian_datetime("завтра") == expected


def test_day_after_tomorrow():
    from datetime import timedelta
    expected = (date.today() + timedelta(days=2)).isoformat()
    assert parse_russian_datetime("послезавтра") == expected


def test_explicit_date():
    assert parse_russian_datetime("29.12.2026") == "2026-12-29"


def test_explicit_date_with_time():
    assert parse_russian_datetime("29.12.2026 в 15:30") == "2026-12-29T15:30:00"


def test_time_of_day():
    result = parse_russian_datetime("завтра в 10 утра")
    assert result is not None
    assert result.endswith("T10:00:00")


def test_no_date_returns_none():
    assert parse_russian_datetime("привет, как дела?") is None


def test_empty_returns_none():
    assert parse_russian_datetime("") is None
    assert parse_russian_datetime(None) is None