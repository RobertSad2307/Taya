"""
Парсер расписания из естественного текста — БЕЗ LLM.

Когда владелец пишет Тае Something вроде:
    «добавь в пн 09:00 Математика 101 Иванова»
    «запиши на вторник 10:00 Физика ауд 202 Петров»
    «в среду в 12:00 история, преподаватель Сидоров»
— это модуль детерминированно извлекает день, время, предмет,
аудиторию и преподавателя, и записывает занятие в БД.

Работает без обращения к модели, поэтому не зависит от её настроений.
"""
from __future__ import annotations

import re

DAY_WORDS = {
    "понедельник": 1, "пн": 1, "mon": 1, "monday": 1,
    "вторник": 2, "вт": 2, "tue": 2, "tuesday": 2,
    "среда": 3, "ср": 3, "среду": 3, "wed": 3, "wednesday": 3,
    "четверг": 4, "чт": 4, "thu": 4, "thursday": 4,
    "пятница": 5, "пт": 5, "fri": 5, "friday": 5,
    "суббота": 6, "сб": 6, "субботу": 6, "sat": 6, "saturday": 6,
    "воскресенье": 7, "вс": 7, "воскресение": 7, "sun": 7, "sunday": 7,
}

# Полные названия месяцев/дней не нужны — только дни недели.
DAY_RE = re.compile(
    r"(?<![\w-])("
    r"понедельник|вторник|сред[аыу]|четверг|пятниц[аыу]|суббот[аыу]|воскресень[ее]"
    r"|пн\b|вт\b|ср\b|чт\b|пт\b|сб\b|вс\b"
    r"|mon(day)?|tue(s(day)?)?|wed(nesday)?|thu(r(s(day)?)?)?|fri(day)?|sat(urday)?|sun(day)?"
    r")(?![\w-])",
    re.IGNORECASE,
)

# Время: 09:00, 9:00, 9ч, 9 часов
TIME_RE = re.compile(
    r"(?<![\d:])([01]?\d|2[0-3]):([0-5]\d)(?![\d:])"
    r"|(?<![\d:])([01]?\d|2[0-3])\s*(?:час\w*|ч)(?![\w:])"
)

TEACHER_RE = re.compile(
    r"(?:препод\w*|учител\w*|ведёт|ведет)\s*[:\-—]?\s*([А-ЯЁа-яё][\w\-ё]+)",
    re.IGNORECASE,
)

CLASSROOM_RE = re.compile(
    r"(?:ауд\w*|комнат[аыу]?|кабинет|classroom)\s*[:\-—]?\s*([\w№\-]+)",
    re.IGNORECASE,
)

SUBJECT_STOPWORDS = {
    "добавь", "добавить", "запиши", "записать", "поставь", "создай",
    "занятие", "занятии", "пару", "пары", "пар", "расписание",
    "предмет", "время", "группу", "группа", "аудитория", "ауд",
    # Слитные формы «предмет+преподаватель» — их ловит LLM-путь
    "преподавателем", "преподаватель",
}

# Если в сообщении есть «преподаватель X» — предметом считаем
# самое длинное слово ДО этого слова.
_TEACHER_SPLIT_RE = re.compile(
    r"\b(?:препод\w*|учител\w*)\b", re.IGNORECASE
)


def _day_from_text(text: str) -> int | None:
    m = DAY_RE.search(text)
    if not m:
        return None
    word = m.group(1).lower()
    # Сокращения
    short = {"пн": 1, "вт": 2, "ср": 3, "чт": 4, "пт": 5, "сб": 6, "вс": 7}
    if word in short:
        return short[word]
    for key, num in DAY_WORDS.items():
        if word.startswith(key[:3]):
            return num
    return None


def _time_from_text(text: str) -> str | None:
    m = TIME_RE.search(text)
    if not m:
        return None
    hh, mm, hh_only = m.groups()
    if hh is not None:
        return f"{int(hh):02d}:{mm}"
    if hh_only is not None:
        return f"{int(hh_only):02d}:00"
    return None


def _teacher_from_text(text: str) -> str | None:
    m = TEACHER_RE.search(text)
    return m.group(1).strip() if m else None


def _classroom_from_text(text: str) -> str | None:
    m = CLASSROOM_RE.search(text)
    return m.group(1).strip() if m else None


def _subject_from_text(text: str, day: int, time_str: str) -> str | None:
    """Эвристика: предмет — самое длинное значимое слово-существительное.

    Если в тексте явно указан преподаватель («преподаватель Сидоров» /
    «препод Сидоров» без двоеточия) — предметом считаем самое длинное
    слово ДО упоминания преподавателя.
    """
    # Отсекаем всё, что идёт после упоминания преподавателя —
    # иначе фамилия может выиграть как «самое длинное слово».
    m = _TEACHER_SPLIT_RE.search(text)
    head = text[:m.start()] if m else text

    cleaned = head
    cleaned = DAY_RE.sub(" ", cleaned)
    cleaned = TIME_RE.sub(" ", cleaned)
    cleaned = CLASSROOM_RE.sub(" ", cleaned)
    cleaned = re.sub(r"\d+[:.\d]*", " ", cleaned)

    words = re.findall(r"[А-ЯЁа-яёA-Za-z][\w\-]{2,}", cleaned)
    candidates = [w for w in words if w.lower() not in SUBJECT_STOPWORDS]
    if not candidates:
        return None
    # Самое длинное слово — обычно название предмета
    candidates.sort(key=len, reverse=True)
    return candidates[0].capitalize() if candidates[0].islower() else candidates[0]


def parse_schedule_message(text: str) -> dict | None:
    """Пытается распознать команду добавления занятия в расписание.

    Возвращает {"day": int, "start_time": str, "subject": str,
    "classroom": str|None, "teacher": str|None} или None,
    если сообщение не про добавление занятия.
    """
    if not text:
        return None

    low = text.lower()

    # Должен быть явный триггер добавления
    add_triggers = ("добав", "запиш", "постав", "создай", "впиш", "занес", "запланируй")
    if not any(t in low for t in add_triggers):
        return None

    day = _day_from_text(text)
    time_str = _time_from_text(text)
    if day is None or time_str is None:
        return None  # недостаточно данных — пусть обработает LLM-путь

    subject = _subject_from_text(text, day, time_str)
    if not subject:
        return None

    return {
        "day": day,
        "start_time": time_str,
        "subject": subject,
        "classroom": _classroom_from_text(text),
        "teacher": _teacher_from_text(text),
    }