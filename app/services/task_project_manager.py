
import json
import re
from difflib import SequenceMatcher

from app.services.llm_client import ask_llm
from app.database.tasks import (
    create_task,
    get_tasks,
    update_task_status,
    update_task,
)
from app.database.projects import (
    create_project,
    get_projects,
    update_project,
)


ACTIVE_STATUSES = {"planned", "in_progress", "waiting"}

TASK_STATUSES = {
    "planned",
    "in_progress",
    "waiting",
    "completed",
    "cancelled",
}

PROJECT_STATUSES = {
    "planned",
    "in_progress",
    "waiting",
    "completed",
    "cancelled",
}


MANAGEMENT_WORDS = re.compile(
    r"\b("
    r"задач\w*|проект\w*|дел\w*|"
    r"выполн\w*|заверш\w*|законч\w*|"
    r"отмен\w*|удал\w*|"
    r"перенес\w*|перенос\w*|"
    r"постав\w*|создай|создать|добавь|добавить|"
    r"измени|изменить|обнови|обновить|"
    r"переименуй|переименовать|"
    r"приоритет|срок|дедлайн|"
    r"возобнов\w*|продолж\w*|"
    r"покажи|показать|список|"
    r"какие|какая|какой|"
    r"привяжи|свяжи|переведи|"
    r"расписан\w*|заняти\w*|пар\w*|"
    r"препод\w*|преподавател\w*|"
    r"аудitori\w*|аудитори\w*|класс\w*|"
    r"очисти|очистить|опустош\w*|стёр\w*|стер\w*"
    r")\b",
    re.IGNORECASE,
)

# Слова-маркеры запросов о расписании — такие сообщения
# не должны превращаться в задачи/проекты.
_SCHEDULE_HINT = re.compile(
    r"(расписан|заняти|пар[аы]\b|препод|аудитор|очисти расписан|опустоши расписан)",
    re.IGNORECASE,
)


PARSER_PROMPT = """
Ты — строгий парсер команд управления задачами и проектами.

Преобразуй сообщение пользователя в один JSON-объект.
Не выполняй команду и не пиши пояснений. Только JSON.

Допустимые значения:
entity: task, project, none
action:
- create
- list
- show
- update
- status
- none

Поля:
{
  "entity": "task",
  "action": "create",
  "title": "Название",
  "description": null,
  "priority": 3,
  "due_at": null,
  "status": null,
  "target": null,
  "project": null,
  "filters": {
    "status": null
  }
}

Правила:

1. Создание задачи:
«Добавь задачу подготовиться к экзамену»
entity=task, action=create.

2. Создание проекта:
«Создай проект ремонта квартиры»
entity=project, action=create.

3. Просмотр:
«Покажи мои задачи» — task/list.
«Покажи проекты» — project/list.
«Что у меня по проекту Тая?» — project/show.

4. Изменение:
«Переименуй задачу X в Y» — task/update.
«Перенеси задачу X на пятницу» — task/update.
«Поставь задаче X приоритет 1» — task/update.
«Переведи задачу X в проект Y» — task/update, project=Y.

5. Статусы:
«Я выполнил задачу X» — task/status, status=completed.
«Отмени задачу X» — task/status, status=cancelled.
«Верни задачу X в работу» — task/status, status=in_progress.
«Отметь проект X завершённым» — project/status, status=completed.

6. Для изменения или статуса обязательно укажи target —
название существующей записи, которую нужно изменить.

7. Не придумывай название, описание, срок или проект.
Если данных нет, используй null.

8. Приоритет — целое число от 1 до 5.
1 — самый высокий, 5 — самый низкий.
Если пользователь не указал приоритет, null.

9. Срок due_at:
Если пользователь назвал конкретную дату, верни ISO-формат:
YYYY-MM-DD или YYYY-MM-DDTHH:MM:SS.
Если точную дату определить нельзя, верни null.
Не выдумывай год и дату.

10. Не превращай вопросы, рассуждения и обычные упоминания
задач в команды управления.
Если явной команды нет — entity=none, action=none.

11. Если пользователь хочет изменить только статус,
не используй action=update. Используй action=status.

12. Если пользователь хочет показать задачи конкретного проекта,
entity=project, action=show, target=название проекта.

13. Для списка с фильтром по статусу заполни filters.status.
Допустимые статусы: planned, in_progress, waiting,
completed, cancelled.

14. Если команда неполная или неоднозначная, не додумывай.
Верни наиболее подходящее действие с отсутствующими полями null.

15. Запросы про расписание занятий, пары, преподавателей и аудитории —
это НЕ задачи и НЕ проекты. Возвращай entity=none, action=none,
чтобы сообщение обработал автономный исполнитель действий.
"""


def normalize(value: object) -> str:
    if not value:
        return ""

    value = str(value).lower().strip()
    value = re.sub(r"[^\w\s]", " ", value)
    value = re.sub(r"\s+", " ", value)

    return value


def similarity(a: str | None, b: str | None) -> float:
    a = normalize(a)
    b = normalize(b)

    if not a or not b:
        return 0.0

    return SequenceMatcher(None, a, b).ratio()


def parse_json(text: str | None) -> dict | None:
    if not text:
        return None

    text = text.strip()

    text = re.sub(
        r"^```(?:json)?\s*",
        "",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"\s*```$", "", text)

    try:
        result = json.loads(text)
        return result if isinstance(result, dict) else None
    except json.JSONDecodeError:
        pass

    match = re.search(r"\{.*\}", text, flags=re.DOTALL)

    if not match:
        return None

    try:
        result = json.loads(match.group(0))
        return result if isinstance(result, dict) else None
    except json.JSONDecodeError:
        return None


def task_from_row(row: object) -> dict:
    if isinstance(row, dict):
        return row

    return {
        "id": row[0],
        "title": row[1],
        "description": row[2],
        "status": row[3],
        "priority": row[4],
        "due_at": row[5],
        "created_at": row[6],
        "project_id": row[7] if len(row) > 7 else None,
    }


async def parse_command(message: str) -> dict | None:
    if not MANAGEMENT_WORDS.search(message):
        return None

    raw = await ask_llm(
        prompt=message,
        system_prompt=PARSER_PROMPT,
    )

    data = parse_json(raw)

    if not data:
        return None

    entity = data.get("entity")
    action = data.get("action")

    if entity not in {"task", "project", "none"}:
        return None

    if action not in {"create", "list", "show", "update", "status", "none"}:
        return None

    # Запросы про расписание не должны превращаться в задачи/проекты —
    # их обработает автономный исполнитель действий (action_executor).
    if _SCHEDULE_HINT.search(message):
        return None

    if entity == "none" or action == "none":
        return None

    if entity == "project" and action == "status":
        data["action"] = "update"

    return data


async def find_task(target: str) -> tuple[dict | None, list[dict]]:
    if not target:
        return None, []

    rows = await get_tasks()
    tasks = [task_from_row(row) for row in rows]

    target_norm = normalize(target)

    scored = []

    for task in tasks:
        title = task.get("title", "")
        score = similarity(target_norm, title)

        if normalize(title) == target_norm:
            score = 1.0

        if score >= 0.55:
            scored.append((score, task))

    scored.sort(key=lambda item: item[0], reverse=True)

    if not scored:
        return None, []

    best_score = scored[0][0]

    # Если несколько названий похожи, не выбираем случайное.
    if len(scored) > 1 and best_score - scored[1][0] < 0.12:
        return None, [item[1] for item in scored[:5]]

    if best_score < 0.72:
        return None, [item[1] for item in scored[:5]]

    return scored[0][1], []


async def find_project(target: str) -> tuple[dict | None, list[dict]]:
    if not target:
        return None, []

    projects = await get_projects(limit=200)
    target_norm = normalize(target)

    scored = []

    for project in projects:
        title = project.get("title", "")
        score = similarity(target_norm, title)

        if normalize(title) == target_norm:
            score = 1.0

        if score >= 0.55:
            scored.append((score, project))

    scored.sort(key=lambda item: item[0], reverse=True)

    if not scored:
        return None, []

    best_score = scored[0][0]

    if len(scored) > 1 and best_score - scored[1][0] < 0.12:
        return None, [item[1] for item in scored[:5]]

    if best_score < 0.72:
        return None, [item[1] for item in scored[:5]]

    return scored[0][1], []


def candidates_text(items: list[dict]) -> str:
    if not items:
        return ""

    return "\n".join(
        f"• {item.get('title', 'Без названия')}"
        for item in items
    )


def validate_priority(value: object) -> int | None:
    if value is None:
        return None

    try:
        value = int(value)
    except (TypeError, ValueError):
        return None

    if 1 <= value <= 5:
        return value

    return None


def validate_date(value: object) -> str | None:
    if not value:
        return None

    value = str(value).strip()

    if not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2})?)?",
        value,
    ):
        return None

    return value


async def create_new_task(data: dict) -> str:
    title = data.get("title")

    if not title or not str(title).strip():
        return "Как назовём задачу? Напиши её название."

    title = str(title).strip()

    project_id = None
    project_name = data.get("project")

    if project_name:
        project, ambiguous = await find_project(project_name)

        if ambiguous:
            return (
                "Нашла несколько похожих проектов:\n"
                f"{candidates_text(ambiguous)}\n\n"
                "Уточни, к какому привязать задачу."
            )

        if not project:
            return (
                f"Не нашла проект «{project_name}». "
                "Сначала создай его или укажи существующий."
            )

        project_id = project["id"]

    priority = validate_priority(data.get("priority")) or 3
    due_at = validate_date(data.get("due_at"))

    task_id = await create_task(
        title=title,
        description=data.get("description"),
        priority=priority,
        due_at=due_at,
        project_id=project_id,
    )

    result = f"📌 Задача «{title}» создана."

    if due_at:
        result += f"\nСрок: {due_at}"

    if project_name:
        result += f"\nПроект: {project_name}"

    result += f"\nПриоритет: {priority}/5"

    return result


async def create_new_project(data: dict) -> str:
    title = data.get("title")

    if not title or not str(title).strip():
        return "Как назовём проект?"

    title = str(title).strip()

    priority = validate_priority(data.get("priority")) or 3

    project_id = await create_project(
        title=title,
        description=data.get("description"),
        priority=priority,
        status="in_progress",
    )

    return (
        f"📂 Проект «{title}» создан.\n"
        f"Приоритет: {priority}/5"
    )


async def list_tasks(data: dict) -> str:
    filters = data.get("filters") or {}
    status = filters.get("status")

    if status not in TASK_STATUSES:
        status = None

    rows = await get_tasks(status=status)
    tasks = [task_from_row(row) for row in rows]

    if not tasks:
        return "По этому запросу задач не нашлось."

    titles = []

    for task in tasks[:30]:
        status_names = {
            "planned": "запланирована",
            "in_progress": "в работе",
            "waiting": "ожидает",
            "completed": "завершена",
            "cancelled": "отменена",
        }

        line = (
            f"• {task['title']} "
            f"— {status_names.get(task['status'], task['status'])}"
        )

        if task.get("due_at"):
            line += f"\n  Срок: {task['due_at']}"

        titles.append(line)

    result = "📌 Задачи:\n\n" + "\n".join(titles)

    if len(tasks) > 30:
        result += f"\n\nПоказаны первые 30 из {len(tasks)}."

    return result


async def list_projects() -> str:
    projects = await get_projects(limit=100)

    if not projects:
        return "Пока проектов нет."

    lines = []

    for project in projects:
        lines.append(
            f"• {project['title']} "
            f"— {project.get('status', 'неизвестно')}"
        )

    return "📂 Проекты:\n\n" + "\n".join(lines)


async def show_project(target: str) -> str:
    project, ambiguous = await find_project(target)

    if ambiguous:
        return (
            "Нашла несколько похожих проектов:\n"
            f"{candidates_text(ambiguous)}\n\n"
            "Уточни название."
        )

    if not project:
        return f"Проект «{target}» не найден."

    rows = await get_tasks(project_id=project["id"])
    tasks = [task_from_row(row) for row in rows]

    total = len(tasks)
    completed = sum(
        1 for task in tasks
        if task.get("status") == "completed"
    )

    lines = [
        f"📂 {project['title']}",
        f"Статус: {project.get('status', 'неизвестно')}",
        f"Приоритет: {project.get('priority', '—')}/5",
        f"Прогресс: {completed}/{total} задач завершено",
    ]

    if project.get("description"):
        lines.append(f"Описание: {project['description']}")

    if tasks:
        lines.append("\nЗадачи:")

        for task in tasks[:20]:
            mark = "✅" if task["status"] == "completed" else "•"
            lines.append(f"{mark} {task['title']}")

    else:
        lines.append("\nВ проекте пока нет задач.")

    return "\n".join(lines)


async def change_task_status(data: dict) -> str:
    target = data.get("target")
    status = data.get("status")

    if not target:
        return "Какую задачу нужно изменить?"

    if status not in TASK_STATUSES:
        return "Не удалось определить новый статус задачи."

    task, ambiguous = await find_task(target)

    if ambiguous:
        return (
            "Нашла несколько похожих задач:\n"
            f"{candidates_text(ambiguous)}\n\n"
            "Уточни, какую именно изменить."
        )

    if not task:
        return f"Не нашла задачу «{target}»."

    if task["status"] == status:
        return f"У задачи «{task['title']}» уже такой статус."

    success = await update_task_status(task["id"], status)

    if not success:
        return "Не получилось обновить статус задачи."

    names = {
        "planned": "запланирована",
        "in_progress": "в работе",
        "waiting": "ожидает",
        "completed": "завершена",
        "cancelled": "отменена",
    }

    return (
        f"✅ Статус задачи «{task['title']}» изменён: "
        f"{names[status]}."
    )


async def update_existing_task(data: dict) -> str:
    target = data.get("target")

    if not target:
        return "Какую задачу нужно изменить?"

    task, ambiguous = await find_task(target)

    if ambiguous:
        return (
            "Нашла несколько похожих задач:\n"
            f"{candidates_text(ambiguous)}\n\n"
            "Уточни, какую именно изменить."
        )

    if not task:
        return f"Не нашла задачу «{target}»."

    title = data.get("title")
    description = data.get("description")
    priority = validate_priority(data.get("priority"))
    due_at = validate_date(data.get("due_at"))
    project_name = data.get("project")

    changes = []

    if project_name:
        project, project_ambiguous = await find_project(project_name)

        if project_ambiguous:
            return (
                "Нашла несколько похожих проектов:\n"
                f"{candidates_text(project_ambiguous)}\n\n"
                "Уточни, куда перенести задачу."
            )

        if not project:
            return f"Проект «{project_name}» не найден."

        project_id = project["id"]
    else:
        project_id = None

    if not any([
        title,
        description is not None,
        priority is not None,
        due_at is not None,
        project_id is not None,
    ]):
        return (
            "Поняла, что нужно изменить задачу, "
            "но не определила новые данные. Уточни, что именно."
        )

    success = await update_task(
        task_id=task["id"],
        title=str(title).strip() if title else None,
        description=description,
        priority=priority,
        due_at=due_at,
        project_id=project_id,
    )

    if not success:
        return "Не получилось обновить задачу."

    if title:
        changes.append(f"название: {title}")

    if description is not None:
        changes.append("описание")

    if priority is not None:
        changes.append(f"приоритет: {priority}/5")

    if due_at:
        changes.append(f"срок: {due_at}")

    if project_name:
        changes.append(f"проект: {project_name}")

    return (
        f"✅ Задача «{task['title']}» обновлена.\n"
        + "\n".join(f"• {change}" for change in changes)
    )


async def update_existing_project(data: dict) -> str:
    target = data.get("target")

    if not target:
        return "Какой проект нужно изменить?"

    project, ambiguous = await find_project(target)

    if ambiguous:
        return (
            "Нашла несколько похожих проектов:\n"
            f"{candidates_text(ambiguous)}\n\n"
            "Уточни, какой именно."
        )

    if not project:
        return f"Не нашла проект «{target}»."

    title = data.get("title")
    description = data.get("description")
    priority = validate_priority(data.get("priority"))
    status = data.get("status")

    if status not in PROJECT_STATUSES:
        status = None

    if not any([
        title,
        description is not None,
        priority is not None,
        status is not None,
    ]):
        return "Не поняла, какие данные проекта нужно изменить."

    success = await update_project(
        project_id=project["id"],
        title=str(title).strip() if title else None,
        description=description,
        priority=priority,
        status=status,
    )

    if not success:
        return "Не получилось обновить проект."

    changes = []

    if title:
        changes.append(f"название: {title}")

    if description is not None:
        changes.append("описание")

    if priority is not None:
        changes.append(f"приоритет: {priority}/5")

    if status:
        changes.append(f"статус: {status}")

    return (
        f"✅ Проект «{project['title']}» обновлён.\n"
        + "\n".join(f"• {change}" for change in changes)
    )


async def handle_management_message(message: str) -> str | None:
    """
    Возвращает ответ, если сообщение является командой управления.
    Возвращает None, если это обычное сообщение.

    Сначала проверяется детерминированный парсер расписания (nl_schedule) —
    он работает без LLM и не зависит от его настроений.
    """

    # 0. Детерминированный парсер расписания — самый быстрый и надёжный путь.
    try:
        from app.services.nl_schedule import parse_schedule_message
        sched = parse_schedule_message(message)
        if sched is not None:
            return await _handle_parsed_schedule(sched)
    except Exception:
        from app.core.logger import logger
        logger.exception("Ошибка парсера расписания (не критично, падаем в LLM-путь)")

    data = await parse_command(message)

    if not data:
        return None

    entity = data["entity"]
    action = data["action"]

    if entity == "task":
        if action == "create":
            return await create_new_task(data)

        if action == "list":
            return await list_tasks(data)

        if action == "status":
            return await change_task_status(data)

        if action == "update":
            return await update_existing_task(data)

    if entity == "project":
        if action == "create":
            return await create_new_project(data)

        if action == "list":
            return await list_projects()

        if action == "show":
            target = data.get("target")

            if not target:
                return "Какой проект показать?"

            return await show_project(target)

        if action == "update":
            return await update_existing_project(data)

    return None


async def _handle_parsed_schedule(sched: dict) -> str:
    """Записывает занятие в расписание по данным детерминированного парсера."""
    from app.database.schedule import add_class, DAYS_RU

    class_id = await add_class(
        day_of_week=sched["day"],
        start_time=sched["start_time"],
        end_time="",
        subject=sched["subject"],
        classroom=sched.get("classroom"),
        teacher=sched.get("teacher"),
    )
    parts = [
        f"✅ Занятие #{class_id} добавлено в расписание!",
        f"📅 {DAYS_RU[sched['day']]} • {sched['start_time']} • {sched['subject']}",
    ]
    if sched.get("classroom"):
        parts.append(f"📍 Аудитория: {sched['classroom']}")
    if sched.get("teacher"):
        parts.append(f"👤 Преподаватель: {sched['teacher']}")
    parts.append("📋 /schedule — посмотреть всё расписание")
    return "\n".join(parts)
