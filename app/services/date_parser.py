
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo


from app.core.config import TIMEZONE as TIMEZONE_NAME


TIMEZONE = ZoneInfo(TIMEZONE_NAME)

WEEKDAYS = (
    ("понедельник", 0),
    ("вторник", 1),
    ("сред", 2),
    ("четверг", 3),
    ("пятниц", 4),
    ("суббот", 5),
    ("воскресень", 6),
)


def _normalize(text: str) -> str:
    text = (text or "").lower().replace("ё", "е")
    return re.sub(r"\s+", " ", text).strip()


def _extract_date(text: str, today: date) -> date | None:
    text = _normalize(text)

    match = re.search(
        r"\b(\d{1,2})[./](\d{1,2})(?:[./](\d{4}))?\b",
        text,
    )

    if match:
        day = int(match.group(1))
        month = int(match.group(2))
        year = int(match.group(3)) if match.group(3) else today.year

        try:
            result = date(year, month, day)

            if not match.group(3) and result < today:
                result = date(year + 1, month, day)

            return result
        except ValueError:
            return None

    if re.search(r"\bпослезавтра\b", text):
        return today + timedelta(days=2)

    if re.search(r"\bзавтра\b", text):
        return today + timedelta(days=1)

    if re.search(r"\bсегодня\b", text):
        return today

    match = re.search(r"\bчерез\s+(\d{1,3})\s+дн", text)

    if match:
        return today + timedelta(days=int(match.group(1)))

    for weekday_stem, weekday_number in WEEKDAYS:
        pattern = rf"\b{weekday_stem}\w*\b"

        if not re.search(pattern, text):
            continue

        days_ahead = (weekday_number - today.weekday()) % 7

        if (
            days_ahead == 0
            and re.search(rf"\bдо\s+{weekday_stem}\w*\b", text)
        ):
            days_ahead = 7

        return today + timedelta(days=days_ahead)

    return None


def _extract_time(text: str) -> tuple[int, int] | None:
    text = _normalize(text)

    if re.search(r"\bполночь\b", text):
        return 0, 0

    if re.search(r"\bполдень\b", text):
        return 12, 0

    match = re.search(
        r"\bв\s*(\d{1,2})(?::(\d{2}))?\s*"
        r"(утра|дня|вечера|ночи)?\b",
        text,
    )

    if not match:
        return None

    hour = int(match.group(1))
    minute = int(match.group(2) or 0)
    period = match.group(3)

    if hour > 23 or minute > 59:
        return None

    if period == "утра":
        if hour == 12:
            hour = 0
        elif hour > 12:
            return None

    elif period == "дня":
        if not 1 <= hour <= 12:
            return None
        if hour < 12:
            hour += 12

    elif period == "вечера":
        if not 1 <= hour <= 12:
            return None
        if hour < 12:
            hour += 12

    elif period == "ночи":
        if hour == 12:
            hour = 0
        elif hour > 5:
            return None

    return hour, minute


def parse_russian_datetime(
    text: str,
    reference: datetime | None = None,
) -> str | None:
    """
    Возвращает ISO-дату или ISO-дату со временем.

    Примеры:
    завтра                 -> 2026-11-29
    в пятницу              -> 2026-12-04
    в среду                -> ближайшая среда
    до понедельника        -> ближайший будущий понедельник
    завтра в 10 утра       -> 2026-11-29T10:00:00
    29.11.2026 в 15:30     -> 2026-11-29T15:30:00

    Если дата не распознана, возвращает None.
    """
    if not text or not text.strip():
        return None

    if reference is None:
        reference = datetime.now(TIMEZONE)

    today = reference.date()
    normalized = _normalize(text)

    target_date = _extract_date(normalized, today)

    if target_date is None:
        return None

    target_time = _extract_time(normalized)

    if target_time is None:
        return target_date.isoformat()

    hour, minute = target_time

    return datetime(
        target_date.year,
        target_date.month,
        target_date.day,
        hour,
        minute,
        0,
    ).isoformat(timespec="seconds")
