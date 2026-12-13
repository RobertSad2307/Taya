"""
Исполнитель действий Таи.

Тая — автономный агент. Когда владелец просит что-то сделать
(добавить занятие, удалить задачу, очистить расписание и т.д.),
она не просто отвечает словами, а сразу выполняет действие.

Схема работы:
1. LLM получает системный промпт со списком доступных действий.
2. LLM отвечает либо обычным текстом, либо JSON-блоком:
   {"action": "...", "args": {...}, "message": "что сказать владельцу"}
3. Этот модуль валидирует и исполняет действие через autonomous_* функции.
4. Ответ возвращается владельцу; при неудаче — честное сообщение об ошибке.
"""
from __future__ import annotations

import json
import re

from app.core.logger import logger

import app.services.autonomous as az

# ============================================================
# РЕЕСТР ДЕЙСТВИЙ
# ============================================================
# Имя действия -> описание для LLM + исполнитель.

DAY_MAP = {
    "пн": 1, "понедельник": 1, "mon": 1, "1": 1,
    "вт": 2, "вторник": 2, "Tue": 2, "2": 2,
    "ср": 3, "среда": 3, "wed": 3, "3": 3,
    "чт": 4, "четверг": 4, "Thu": 4, "4": 4,
    "пт": 5, "пятница": 5, "Fri": 5, "5": 5,
    "сб": 6, "суббота": 6, "Sat": 6, "6": 6,
    "вс": 7, "воскресенье": 7, "Sun": 7, "7": 7,
}

TIME_RE = re.compile(r"^([01]?\d|2[0-3]):[0-5]\d$")


def _parse_day(value) -> int | None:
    """Приводит день недели к числу 1-7."""
    if value is None:
        return None
    if isinstance(value, int) and 1 <= value <= 7:
        return value
    s = str(value).strip().lower()
    if s in DAY_MAP:
        return DAY_MAP[s]
    if s.isdigit() and 1 <= int(s) <= 7:
        return int(s)
    # Первые две буквы полного названия
    for key, num in DAY_MAP.items():
        if len(key) > 1 and s.startswith(key[:2]) and len(s) >= 2:
            return num
    return None


def _parse_time(value) -> str | None:
    """Нормализует время к ЧЧ:ММ."""
    if value is None:
        return None
    s = str(value).strip().replace("ч", "").replace("часов", "").strip()
    if TIME_RE.match(s):
        # 9:00 -> 09:00
        hh, mm = s.split(":")
        return f"{int(hh):02d}:{mm}"
    if s.isdigit() and len(s) <= 2:
        return f"{int(s):02d}:00"
    return None


def _parse_int(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _clean_str(value) -> str | None:
    if value is None:
        return None
    s = str(value).strip()
    if s in ("", "-", "—", "нет", "null", "None"):
        return None
    return s


# ============================================================
# ИСПОЛНИТЕЛИ
# ============================================================

async def act_add_class(args: dict) -> str:
    day = _parse_day(args.get("day") or args.get("day_of_week"))
    start = _parse_time(args.get("start_time") or args.get("time"))
    subject = _clean_str(args.get("subject"))
    if day is None or start is None or not subject:
        return ("❌ Не хватает данных для занятия: нужны день, время и предмет. "
                "Напиши, например: «добавь в понедельник 09:00 Математика ауд. 101, преподаватель Иванова»")
    res = await az.autonomous_add_class(
        day_of_week=day,
        start_time=start,
        end_time=args.get("end_time") or "",
        subject=subject,
        classroom=_clean_str(args.get("classroom")),
        teacher=_clean_str(args.get("teacher")),
    )
    from app.database.schedule import DAYS_RU
    parts = [f"📅 {DAYS_RU[day]} • {start} • {subject}"]
    if res.get("classroom"):
        parts.append(f"ауд. {res['classroom']}")
    if res.get("teacher"):
        parts.append(f"преп. {res['teacher']}")
    return f"✅ Занятие добавлено в расписание: {' • '.join(parts)}"


async def act_delete_class(args: dict) -> str:
    class_id = _parse_int(args.get("id") or args.get("class_id"))
    if class_id is None:
        return ("❌ Укажи ID занятия. Сначала покажи расписание — я назову ID, "
                "потом скажи «удали занятие N»")
    ok = await az.autonomous_delete_class(class_id)
    return f"✅ Занятие #{class_id} удалено." if ok else f"❌ Занятие #{class_id} не найдено."


async def act_clear_schedule(args: dict) -> str:
    count = await az.autonomous_clear_schedule()
    return f"🗑 Расписание очищено. Удалено занятий: {count}."


async def act_show_schedule(args: dict) -> str:
    day = _parse_day(args.get("day") or args.get("day_of_week"))
    rows = await az.autonomous_get_schedule(day_of_week=day)
    if not rows:
        return "📅 Расписание пусто."
    from app.database.schedule import DAYS_RU
    lines = []
    cur_day = None
    for cls in rows:
        d = cls["day_of_week"]
        if day is None and d != cur_day:
            cur_day = d
            lines.append(f"<b>{DAYS_RU[d]}:</b>")
        line = f"#{cls['id']} • {cls['start_time']} {cls['subject']}"
        if cls.get("classroom"):
            line += f" • ауд. {cls['classroom']}"
        if cls.get("teacher"):
            line += f" • {cls['teacher']}"
        lines.append(line)
    header = "📅 <b>Расписание:</b>"
    return header + "\n" + "\n".join(lines)


async def act_create_task(args: dict) -> str:
    title = _clean_str(args.get("title"))
    if not title:
        return "❌ Укажи название задачи."
    due = args.get("due_at")
    due_s = str(due) if due else None
    res = await az.autonomous_create_task(
        title=title,
        description=_clean_str(args.get("description")),
        priority=_parse_int(args.get("priority")) or 3,
        due_at=due_s,
        project_id=_parse_int(args.get("project_id")),
    )
    line = f"✅ Задача #{res['id']} создана: {title}"
    if due_s:
        line += f" (срок: {due_s})"
    return line


async def act_complete_task(args: dict) -> str:
    task_id = _parse_int(args.get("id") or args.get("task_id"))
    if task_id is None:
        return "❌ Укажи ID задачи. Список задач — «покажи задачи»."
    ok = await az.autonomous_complete_task(task_id)
    return f"✅ Задача #{task_id} завершена." if ok else f"❌ Задача #{task_id} не найдена."


async def act_delete_task(args: dict) -> str:
    task_id = _parse_int(args.get("id") or args.get("task_id"))
    if task_id is None:
        return "❌ Укажи ID задачи."
    ok = await az.autonomous_delete_task(task_id)
    return f"✅ Задача #{task_id} удалена." if ok else f"❌ Задача #{task_id} не найдена."


async def act_delete_all_tasks(args: dict) -> str:
    count = await az.autonomous_delete_all_tasks()
    return f"🗑 Все задачи удалены. Всего: {count}."


async def act_list_tasks(args: dict) -> str:
    rows = await az.autonomous_list_tasks()
    if not rows:
        return "📝 Активных задач нет."
    lines = [f"#{t['id']} • {t['title']} • {t['status']}" for t in rows[:40]]
    return "📝 Задачи:\n" + "\n".join(lines)


async def act_create_project(args: dict) -> str:
    title = _clean_str(args.get("title"))
    if not title:
        return "❌ Укажи название проекта."
    res = await az.autonomous_create_project(
        title=title,
        description=_clean_str(args.get("description")),
    )
    return f"✅ Проект #{res['id']} создан: {title}"


async def act_delete_project(args: dict) -> str:
    project_id = _parse_int(args.get("id") or args.get("project_id"))
    if project_id is None:
        return "❌ Укажи ID проекта."
    ok = await az.autonomous_delete_project(project_id)
    return f"✅ Проект #{project_id} удалён." if ok else f"❌ Проект #{project_id} не найден."


async def act_delete_all_projects(args: dict) -> str:
    count = await az.autonomous_delete_all_projects()
    return f"🗑 Все проекты удалены. Всего: {count}."


async def act_list_projects(args: dict) -> str:
    rows = await az.autonomous_list_projects()
    if not rows:
        return "📁 Проектов нет."
    lines = [f"#{p['id']} • {p['title']} • {p.get('status', '?')}" for p in rows[:40]]
    return "📁 Проекты:\n" + "\n".join(lines)


async def act_save_memory(args: dict) -> str:
    content = _clean_str(args.get("content")) or _clean_str(args.get("text"))
    if not content:
        return "❌ Укажи, что запомнить."
    await az.autonomous_save_memory(
        content=content,
        category=_clean_str(args.get("category")) or "general",
    )
    return f"🧠 Запомнила: {content}"


async def act_search_memories(args: dict) -> str:
    query = _clean_str(args.get("query"))
    if not query:
        return "❌ Укажи, что искать в памяти."
    rows = await az.autonomous_search_memories(query)
    if not rows:
        return f"🔍 По запросу «{query}» ничего не нашлось."
    lines = [f"#{m['id']} • {m['content']}" for m in rows[:15]]
    return "🔍 Найдено:\n" + "\n".join(lines)


async def act_get_status(args: dict) -> str:
    st = await az.autonomous_get_status()
    return (
        "📊 Статус базы:\n"
        f"• Активные задачи: {st['active_tasks']}\n"
        f"• Завершённые задачи: {st['completed_tasks']}\n"
        f"• Активные проекты: {st['active_projects']}\n"
        f"• Воспоминания: {st['memories']}\n"
        f"• Занятия в расписании: {st['schedule_classes']}"
    )


ACTIONS = {
    "add_class": act_add_class,
    "delete_class": act_delete_class,
    "clear_schedule": act_clear_schedule,
    "show_schedule": act_show_schedule,
    "create_task": act_create_task,
    "complete_task": act_complete_task,
    "delete_task": act_delete_task,
    "delete_all_tasks": act_delete_all_tasks,
    "list_tasks": act_list_tasks,
    "create_project": act_create_project,
    "delete_project": act_delete_project,
    "delete_all_projects": act_delete_all_projects,
    "list_projects": act_list_projects,
    "save_memory": act_save_memory,
    "search_memories": act_search_memories,
    "get_status": act_get_status,
}

# Описание для системного промпта (то, что видит модель)
ACTIONS_CATALOG = """
add_class — добавить занятие в расписание. args: day (1-7 или "пн"), start_time ("09:00"), subject, classroom, teacher
delete_class — удалить занятие. args: id
clear_schedule — удалить ВСЁ расписание. args: {}
show_schedule — показать расписание. args: day (необязательно)
create_task — создать задачу. args: title, description, priority (1-5), due_at ("YYYY-MM-DD"), project_id
complete_task — завершить задачу. args: id
delete_task — удалить задачу. args: id
delete_all_tasks — удалить ВСЕ задачи. args: {}
list_tasks — список активных задач. args: {}
create_project — создать проект. args: title, description
delete_project — удалить проект. args: id
delete_all_projects — удалить ВСЕ проекты. args: {}
list_projects — список проектов. args: {}
save_memory — сохранить факт в память. args: content, category
search_memories — поиск в памяти. args: query
get_status — статистика базы. args: {}
"""


# ============================================================
# РАЗБОР ОТВЕТА МОДЕЛИ
# ============================================================

def _extract_action_block(text: str) -> tuple[dict | None, str]:
    """Вытаскивает JSON-блок действия из ответа модели.

    Возвращает (action_dict или None, очищенный текст ответа).
    Устойчив к: ```json-обёртке, python-подобным кавычкам,
    отсутствующему блоку "args", альтернативным форматам.
    """
    if not text:
        return None, ""

    candidates: list[str] = []

    # 1. Полный JSON с ключом action (в т.ч. в ```-блоках)
    match = re.search(r"\{[^{}]*\"action\"[^{}]*\}", text, flags=re.DOTALL)
    if match:
        candidates.append(match.group(0))

    # 2. Объект вида {"add_class": {...}}
    if not candidates:
        for name in ACTIONS:
            m2 = re.search(r"\{[^{}]*\"" + re.escape(name) + r"\"[^{}]*\}", text)
            if m2:
                candidates.append(m2.group(0))
                break

    # 3. Любая JSON-фигура с именем действия внутри (args вложенный —
    #    берем сбалансированные скобки)
    if not candidates:
        for name in ACTIONS:
            idx = text.find('"' + name + '"')
            if idx == -1:
                continue
            start = text.rfind("{", 0, idx)
            if start == -1:
                continue
            end = _find_balanced_brace(text, start)
            if end is not None:
                candidates.append(text[start:end + 1])
                break

    for raw in candidates:
        data = None
        for attempt in (raw, raw.replace("'", '"')):
            try:
                data = json.loads(attempt)
                break
            except json.JSONDecodeError:
                continue

        if not isinstance(data, dict):
            continue

        name = data.get("action")
        if not isinstance(name, str):
            # Блок вида {"add_class": {...}}
            for key in ACTIONS:
                if key in data:
                    name = key
                    data = {"action": key, "args": data.get(key) if isinstance(data.get(key), dict) else {}}
                    break
        if name not in ACTIONS:
            continue

        args = data.get("args")
        if not isinstance(args, dict):
            args = {}

        return {"name": name, "args": args}, text

    return None, text


def _find_balanced_brace(text: str, start: int) -> int | None:
    """Возвращает индекс закрывающей } для открывающей { на позиции start."""
    depth = 0
    in_str = False
    esc = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
    return None


async def execute_action(name: str, args: dict) -> str:
    """Выполняет действие по имени. Никогда не бросает исключение."""
    func = ACTIONS.get(name)
    if func is None:
        return f"❌ Действие «{name}» мне неизвестно."
    try:
        result = await func(args)
        logger.info("Действие Таи выполнено: %s args=%s", name, args)
        return result
    except Exception:
        logger.exception("Ошибка выполнения действия Таи: %s", name)
        return f"❌ Не получилось выполнить «{name}». Подробности в журнале."


async def handle_llm_action(text: str) -> str | None:
    """Если в ответе модели есть команда действия — исполняет её.

    Возвращает финальный ответ владельцу или None (если действия нет —
    вызывающая сторона использует текст модели как обычный ответ).
    """
    action, clean_text = _extract_action_block(text)
    if action is None:
        # Запасной вариант: модель упомянула действие в тексте,
        # но не сформировала JSON — логируем для отладки.
        if text and re.search(r"\b(" + "|".join(ACTIONS) + r")\b", text):
            logger.warning("Модель упомянула действие, но не сформировала JSON: %s", text[:200])
        return None

    result = await execute_action(action["name"], action["args"])
    return result


def get_action_instructions() -> str:
    """Инструкция для системного промпта: как Тая вызывает действия."""
    return (
        "## КАК ТЫ ВЫПОЛНЯЕШЬ ДЕЙСТВИЯ\n"
        "Когда владелец просит что-то сделать с данными (задачи, проекты, "
        "расписание, память) — ты НЕ просто отвечаешь словами, а выполняешь действие.\n\n"
        "Формат вызова — ответь ОДНИМ JSON-блоком, строго без текста до и после:\n"
        '{"action": "имя_действия", "args": {...}}\n\n'
        "Примеры правильных ответов:\n"
        '{"action": "add_class", "args": {"day": "пн", "start_time": "09:00", "subject": "Математика", "classroom": "101", "teacher": "Иванова"}}\n'
        '{"action": "delete_all_tasks", "args": {}}\n'
        '{"action": "show_schedule", "args": {}}\n\n'
        "Доступные действия:\n" + ACTIONS_CATALOG +
        "\nПравила:\n"
        "- Если действие одно — верни один JSON-блок.\n"
        "- Если сообщение — обычный вопрос/разговор (не команда) — отвечай обычным текстом, БЕЗ JSON.\n"
        "- Никогда не выдумывай ID, которых не знаешь: сначала покажи список (list_tasks/list_projects/show_schedule).\n"
        "- Массовые удаления (delete_all_*) выполняй только по явной просьбе владельца.\n"
        "- День недели: пн=1, вт=2, ср=3, чт=4, пт=5, сб=6, вс=7.\n"
        "- Время в формате ЧЧ:ММ.\n"
    )