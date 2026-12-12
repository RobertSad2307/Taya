"""Context-aware local workspace agent for Taya.

The LLM interprets natural language and chooses a bounded operation. Python
validates every path and performs the actual filesystem operation.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from send2trash import send2trash

from app.core.logger import logger
from app.services.llm_client import ask_llm
from app.services.workspace_context import (
    get_workspace_state,
    set_workspace_state,
    build_workspace_context,
    get_recent_conversation,
)

WORKSPACE = Path(r"G:\Taya\workspace")
if WORKSPACE.exists() and (
    WORKSPACE.is_symlink()
    or (hasattr(WORKSPACE, "is_junction") and WORKSPACE.is_junction())
):
    raise RuntimeError("Рабочая папка не может быть ссылкой или junction.")
WORKSPACE.mkdir(parents=True, exist_ok=True)
MAX_READ_BYTES = 220_000
MAX_EDIT_CHARS = 18_000
MAX_LIST_ITEMS = 100
MAX_AGENT_STEPS = 5
IGNORED_DIRS = {".git", ".venv", "venv", "__pycache__", "node_modules", ".idea", ".vscode", ".taya_backups"}

if WORKSPACE.is_symlink() or (hasattr(WORKSPACE, "is_junction") and WORKSPACE.is_junction()):
    raise RuntimeError("Рабочая папка не может быть ссылкой или junction.")

_PENDING: dict[str, Any] | None = None
_PENDING_LOCK = asyncio.Lock()

PLANNER_PROMPT = r"""
Ты — интеллектуальный агент управления файлами и проектами на компьютере пользователя.
Этот агент запускается только после детерминированной проверки явного файлового намерения.
Если запрос всё же не относится к операциям внутри workspace, верни action="none".
Ты работаешь ТОЛЬКО внутри G:\Taya\workspace. Пользователь общается с тобой свободным
русским языком. Не требуй точных названий команд или заранее заданных формулировок.
Понимай синонимы, местоимения и ссылки на предыдущие сообщения: «этот проект», «там»,
«в нём», «поправь», «почини», «доработай», «приведи в порядок», «убери старое».

ТВОЯ ЗАДАЧА — выбрать следующий конкретный шаг. Верни РОВНО один JSON-объект, без
Markdown и пояснений. Не утверждай, что операция выполнена: ты только выбираешь действие.

Доступные действия:
none, clarify, select_project, set_directory, list, search, read,
create_file, create_folder, edit_file, append, delete, rename, move, finish.

Схема:
{"action":"none","path":null,"project":null,"destination":null,
 "query":null,"content":null,"instruction":null,"question":null,"response":null,
 "continue":false}

ПРАВИЛА ПОНИМАНИЯ КОНТЕКСТА:
1. Сначала учитывай сохранённый активный проект, текущую папку, последний файл и историю диалога.
2. Если пользователь говорит «проект», «там», «в нём», «этот файл» — используй текущий контекст,
   если он однозначен. Не проси повторять уже известную информацию.
3. Если проект не выбран, сопоставь запрос с каталогом проектов и историей. Выбирай фактический
   путь из каталога, а не придумывай название. Если есть несколько равно вероятных проектов — clarify.
4. Если пользователь просит изменить/починить проект целиком, сначала исследуй его: list, search,
   read. Не угадывай файл. Используй несколько шагов, если нужно.
5. Для edit_file укажи конкретный существующий файл и краткую инструкцию. Если файл не найден,
   сначала search/list. Если пользователь просит исправить ошибку, учитывай описание ошибки и
   предыдущий контекст.
6. Относительные пути трактуй относительно текущей папки, если они не совпадают с путём из
   каталога проекта. В JSON передавай путь относительно корня workspace.
7. Если пользователь просит открыть/переключиться на проект, используй select_project.
   Для перехода в папку внутри проекта — set_directory.
8. Если просят показать структуру/файлы — list. Найти файлы по имени или назначению — search.
9. Удаление, перенос и переименование требуют подтверждения. Не выполняй их по догадке.
10. Создание/редактирование/дополнение выполняй только при ясном намерении пользователя.
11. Если это обычный разговор, вопрос не о файлах/проектах и не требует действий — none.
12. Если запрос понятен, но для безопасного выбора не хватает одного важного факта — clarify
    с одним коротким вопросом.
13. Для list/search/read указывай continue=true, если результат нужен тебе для следующего
    шага выполнения исходной задачи; иначе continue=false. Не ориентируйся на отдельные ключевые слова.
14. Никогда не выдумывай результаты чтения, поиска или выполнения.

ДЕЙСТВИЯ:
- select_project: project = точный относительный путь папки из каталога проектов.
- set_directory: path = относительный путь папки.
- list: path = папка, можно null для текущей.
- search: query = что искать (имя, расширение или смысл); path необязателен.
- read: path = существующий файл.
- create_file: path и content (content может быть пустой строкой).
- create_folder: path.
- edit_file: path и instruction. Полное содержимое будет сформировано отдельным редактором.
- append: path и content.
- delete: path.
- rename/move: path и destination.
- finish: response = итоговый ответ после выполненных шагов.

Если тебе передали результаты предыдущих инструментальных шагов, используй их и продолжай,
а не повторяй уже выполненную операцию без причины.
"""

EDITOR_PROMPT = r"""
Ты — опытный редактор файлов проекта. Подготовь точечные изменения строго по задаче.
Верни ТОЛЬКО один JSON-объект следующей структуры:
{"edits":[{"old":"точный фрагмент из исходного файла","new":"новый фрагмент"}],"summary":"кратко"}

Требования:
- old должен дословно встречаться в исходном файле ровно один раз.
- new — полная замена old. Можно заменить несколько строк или добавить код рядом
  с уникальным якорем, сохранив сам якорь в new.
- Не используй номера строк, diff, Markdown или пояснения вне JSON.
- Не меняй код, не относящийся к запросу. Сохраняй архитектуру, импорты и совместимость.
- Не удаляй существующий функционал без прямого указания пользователя.
- Не выдумывай внешние API. Если безопасно выполнить задачу нельзя, верни {"edits":[],"summary":"недостаточно данных"}.
"""



# Детерминированный маршрутизатор. Он не обращается к LLM.
# Файловый агент вызывается только для явных файловых/рабочих команд или
# короткого продолжения непосредственно после файлового действия.
_FILE_VERB_RE = re.compile(
    r"\b(?:создай|создать|открой|открыть|прочитай|прочитать|покажи|показать|"
    r"найди|найти|измени|изменить|исправь|исправить|почини|починить|"
    r"добавь|добавить|допиши|дописать|запиши|записать|перезапиши|"
    r"удали|удалить|переименуй|переименовать|перемести|переместить|"
    r"перенеси|перенести|скопируй|скопировать|прочти|сохрани|сохранить|"
    r"отредактируй|редактируй|перепиши|переписать|вставь|вставить|"
    r"перечисли|изучи|посмотри|продолжи|доработай|починить|обнови|обновить)\b",
    re.IGNORECASE,
)
_FILE_OBJECT_RE = re.compile(
    r"\b(?:файл\w*|папк\w*|директор\w*|документ\w*|скрипт\w*|"
    r"модул\w*|репозитор\w*|workspace|рабоч\w+\s+пространств\w*|"
    r"код\w*|проект\w*)\b",
    re.IGNORECASE,
)
_FILE_PATH_RE = re.compile(
    r"(?:^|[\s\"'`])(?:[\wА-Яа-яЁё.-]+[\\/])*"
    r"[\wА-Яа-яЁё.-]+\.(?:py|pyw|md|txt|json|jsonl|ya?ml|toml|ini|cfg|conf|"
    r"csv|tsv|html?|css|js|jsx|ts|tsx|sql|bat|cmd|ps1|sh|xml|log|env)\b",
    re.IGNORECASE,
)
_WORKSPACE_COMMAND_RE = re.compile(
    r"\b(?:открой|открыть|выбери|выбрать|переключись|перейди|перейти|"
    r"покажи|показать|посмотри|посмотреть|изучи|изучить|работай|"
    r"список|структуру|структура)\b.{0,70}\b(?:проект\w*|workspace|"
    r"файл\w*|папк\w*|директор\w*)\b|"
    r"\b(?:покажи\s+файлы|список\s+файлов|структура\s+проекта|"
    r"структуру\s+проекта|содержимое\s+папки|что\s+(?:лежит|находится)\s+в\s+папке)\b",
    re.IGNORECASE,
)
_EXPLANATORY_START_RE = re.compile(
    r"^\s*(?:как|почему|зачем|что\s+такое|объясни|расскажи|"
    r"чем\s+отличается|в\s+чём\s+разница)\b",
    re.IGNORECASE,
)
_FOLLOWUP_ACTION_RE = re.compile(
    r"\b(?:добавь|допиши|измени|исправь|почини|удали|переименуй|"
    r"перемести|перенеси|открой|прочитай|покажи|найди|создай|"
    r"продолжи|доработай|сделай|вставь|замени|убери|перепиши|"
    r"сохрани|обнови|перечисли)\b",
    re.IGNORECASE,
)
_FILE_ASSISTANT_MARKER_RE = re.compile(
    r"(?:содержимое(?:\s+файла)?|результаты\s+поиска|ничего\s+не\s+найдено|"
    r"файл\s+сохранён|файл\s+сохранен|файл\s+уже\s+существует|"
    r"резервн\w*\s+копи|текущую\s+папку|активный\s+проект|"
    r"проект\s+переключ|создала\s+папку|создала\s+файл|"
    r"объект\s+отправлен\s+в\s+корзину|перемещено:|"
    r"какой\s+(?:именно\s+)?(?:проект|файл|папк)|"
    r"уточни.{0,50}(?:проект|файл|папк|путь)|укажи\s+(?:исходный\s+)?путь|"
    r"что\s+именно\s+нужно|подтверди.{0,50}(?:удал|перемещ|переимен)|"
    r"переместить.{0,80}→|путь\s+файла|файл:)",
    re.IGNORECASE | re.DOTALL,
)


def _is_explicit_workspace_request(message: str) -> bool:
    text = (message or "").strip()
    if not text:
        return False
    if _EXPLANATORY_START_RE.search(text):
        return False

    # Явные команды выбора/просмотра рабочего проекта или его структуры.
    # «Покажи проекты/список проектов» относится к менеджеру проектов в БД,
    # а не к каталогу папок workspace. Структуру конкретного проекта показываем здесь.
    if re.search(r"\b(?:покажи|список|перечисли)\b.{0,25}\bпроект\w*\b", text, re.I) and not re.search(
        r"\b(?:структур\w*|файл\w*|папк\w*|workspace|рабоч\w*)\b", text, re.I
    ):
        return False
    if _WORKSPACE_COMMAND_RE.search(text):
        return True

    # Путь/имя файла плюс действие — однозначная файловая операция.
    has_verb = bool(_FILE_VERB_RE.search(text))
    has_object = bool(_FILE_OBJECT_RE.search(text))
    has_path = bool(_FILE_PATH_RE.search(text))
    if has_verb and (has_object or has_path):
        # CRUD проектов в локальной базе — зона менеджера задач/проектов,
        # если пользователь не просит именно открыть/исследовать рабочую папку.
        if re.search(r"\b(?:создай|создать|удали|удалить|переименуй|переименовать)\b.{0,35}\bпроект\w*\b", text, re.I) and not re.search(r"\b(?:файл|папк|директор|скрипт|модул|workspace)\w*\b", text, re.I):
            return False
        return True

    # Формулировки вроде «почини проект» и «доработай проект» — работа с workspace.
    if re.search(r"\b(?:почини|доработай|изучи|посмотри|продолжи|открой|переключись)\b.{0,50}\bпроект\w*\b", text, re.I):
        return True
    return False


async def should_handle_file_message(message: str) -> bool:
    """Проверяет файловое намерение без вызова языковой модели."""
    text = (message or "").strip()
    if not text:
        return False

    # Ответ на уже ожидающее подтверждение должен попасть в файловый агент.
    if _PENDING is not None:
        return True

    if _is_explicit_workspace_request(text):
        return True

    # Поддержка местоимений и коротких уточнений в непосредственном контексте
    # файловой операции. Старый контекст проекта сам по себе не запускает агента.
    try:
        turns = await get_recent_conversation(limit=8)
    except Exception:
        logger.exception("Не удалось получить историю для маршрутизации файлового запроса")
        return False

    # process_message уже добавляет текущую реплику в историю перед маршрутизацией.
    if turns and turns[-1].get("role") == "user" and turns[-1].get("content", "").strip() == text:
        turns = turns[:-1]

    previous_user = None
    assistant_after_previous_user = None
    previous_user_index = -1
    for index, turn in enumerate(turns):
        if turn.get("role") == "user":
            previous_user = turn.get("content", "")
            previous_user_index = index
            assistant_after_previous_user = None
        elif turn.get("role") == "assistant" and previous_user_index >= 0:
            assistant_after_previous_user = turn.get("content", "")

    if not previous_user or not assistant_after_previous_user:
        return False
    if not _is_explicit_workspace_request(previous_user):
        return False
    if not _FILE_ASSISTANT_MARKER_RE.search(assistant_after_previous_user):
        return False

    # Если агент задал уточняющий вопрос, ответом может быть просто имя/путь.
    assistant_asked = bool(re.search(
        r"(?:уточни|какой|какую|какое|какие|укажи|напиши\s+путь|"
        r"ответь|подтверди|отправь\s+«|для\s+подтверждения)",
        assistant_after_previous_user,
        re.I,
    ))
    if assistant_asked and len(text) <= 140:
        return True

    # После файлового ответа продолжаем только явное действие, а не обычный вопрос.
    if _FOLLOWUP_ACTION_RE.search(text):
        return True
    return False

def _rel(path: Path) -> str:
    return path.relative_to(WORKSPACE).as_posix() if path != WORKSPACE else "."


def _is_link(path: Path) -> bool:
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


def _safe_path(raw: str | None, *, allow_missing: bool = True) -> Path:
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("Не удалось определить путь к объекту.")
    value = raw.strip().replace("\\", "/")
    if value in {".", "./"}:
        return WORKSPACE
    value = value.rstrip("/")
    if not value or "\x00" in value or value.startswith("/") or re.match(r"^[a-zA-Z]:", value):
        raise ValueError("Разрешены только относительные пути внутри workspace.")
    parts = value.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise ValueError("Недопустимая структура пути.")
    if any(":" in part for part in parts):
        raise ValueError("Недопустимый символ в пути.")
    candidate = WORKSPACE.joinpath(*parts)
    current = WORKSPACE
    for part in parts:
        current = current / part
        if current.exists() and _is_link(current):
            raise ValueError("Символические ссылки и junction запрещены.")
    root = WORKSPACE.resolve()
    resolved = candidate.resolve(strict=False)
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError("Выход за пределы workspace запрещён.") from exc
    if not allow_missing and not candidate.exists():
        raise FileNotFoundError(f"Не найдено: {_rel(candidate)}")
    return candidate


def _resolve_user_path(raw: str | None, state: dict[str, Any], *, allow_missing: bool = True) -> Path:
    if not raw:
        last_file = state.get("last_file")
        if last_file:
            return _safe_path(last_file, allow_missing=allow_missing)
        current_dir = state.get("current_dir") or "."
        if current_dir == ".":
            return WORKSPACE
        return _safe_path(current_dir, allow_missing=allow_missing)

    value = str(raw).strip().replace("\\", "/")
    # The model is asked for workspace-relative paths. If it gives only a filename,
    # prefer the current directory, unless that exact root-level path already exists.
    if "/" not in value and value not in {".", ".."}:
        current = state.get("current_dir") or "."
        if current != ".":
            current_candidate = _safe_path(f"{current}/{value}", allow_missing=True)
            if current_candidate.exists() or not _safe_path(value, allow_missing=True).exists():
                return _safe_path(f"{current}/{value}", allow_missing=allow_missing)
        return _safe_path(value, allow_missing=allow_missing)
    return _safe_path(value, allow_missing=allow_missing)


def _project_catalog() -> list[dict[str, str]]:
    projects: list[dict[str, str]] = []
    for item in sorted(WORKSPACE.iterdir(), key=lambda p: p.name.lower()):
        if item.name in IGNORED_DIRS or item.name.startswith(".") or not item.is_dir() or _is_link(item):
            continue
        projects.append({"name": item.name, "path": _rel(item)})
    return projects[:80]


def _tree(path: Path, max_depth: int = 3, max_items: int = 90) -> str:
    lines: list[str] = []
    count = 0

    def walk(folder: Path, depth: int) -> None:
        nonlocal count
        if depth > max_depth or count >= max_items:
            return
        try:
            children = sorted(folder.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        except OSError:
            return
        for child in children:
            if count >= max_items:
                return
            if child.name in IGNORED_DIRS or child.name.startswith(".") or _is_link(child):
                continue
            prefix = "  " * depth
            if child.is_dir():
                lines.append(f"{prefix}[DIR] {child.name}/")
                count += 1
                walk(child, depth + 1)
            else:
                lines.append(f"{prefix}[FILE] {child.name} ({child.stat().st_size} bytes)")
                count += 1

    walk(path, 0)
    return "\n".join(lines) if lines else "(папка пуста или недоступна)"


def _workspace_snapshot(state: dict[str, Any]) -> str:
    projects = _project_catalog()
    active = state.get("active_project")
    current = state.get("current_dir") or "."
    lines = [
        f"Активный проект: {active or 'не выбран'}",
        f"Текущая папка: {current}",
        f"Последний файл: {state.get('last_file') or 'не выбран'}",
        "Проекты/папки верхнего уровня:",
    ]
    lines.extend(f"- {p['name']} (путь: {p['path']})" for p in projects)
    if active:
        try:
            folder = _safe_path(active, allow_missing=False)
            if folder.is_dir():
                lines.append(f"\nСтруктура активного проекта {active}:")
                lines.append(_tree(folder))
        except Exception:
            pass
    return "\n".join(lines)


def _parse_json(raw: str | None) -> dict[str, Any] | None:
    if not raw:
        return None
    text = raw.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.I)
    text = re.sub(r"\s*```$", "", text)
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else None
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.S)
        if not match:
            return None
        try:
            value = json.loads(match.group(0))
            return value if isinstance(value, dict) else None
        except json.JSONDecodeError:
            return None


def _list_dir(path: Path) -> str:
    if not path.is_dir():
        return f"Это не папка: {_rel(path)}"
    rows = []
    for item in sorted(path.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
        if item.name in IGNORED_DIRS or item.name.startswith(".") or _is_link(item):
            continue
        if item.is_dir():
            rows.append(f"📁 {item.name}/")
        else:
            try:
                rows.append(f"📄 {item.name} — {item.stat().st_size} байт")
            except OSError:
                rows.append(f"📄 {item.name}")
        if len(rows) >= MAX_LIST_ITEMS:
            break
    return f"Содержимое «{_rel(path)}»:\n" + ("\n".join(rows) if rows else "(пусто)")


def _search(query: str, start: Path) -> str:
    if not query.strip():
        return "Не получилось понять, что именно искать."
    terms = [x.lower() for x in re.split(r"\s+", query.strip()) if x]
    found: list[str] = []
    try:
        for current, dirs, files in os.walk(start, topdown=True, followlinks=False):
            current_path = Path(current)
            dirs[:] = [
                name for name in dirs
                if name not in IGNORED_DIRS
                and not name.startswith(".")
                and not _is_link(current_path / name)
            ]
            for name in dirs + files:
                item = current_path / name
                if _is_link(item):
                    continue
                if all(term in name.lower() for term in terms):
                    found.append(("📁 " if item.is_dir() else "📄 ") + _rel(item))
                if len(found) >= MAX_LIST_ITEMS:
                    break
            if len(found) >= MAX_LIST_ITEMS:
                break
    except OSError:
        pass
    return "Результаты поиска:\n" + ("\n".join(found) if found else "Ничего не найдено.")


def _read_text(path: Path) -> str:
    if not path.is_file():
        raise ValueError(f"Это не файл: {_rel(path)}")
    if path.stat().st_size > MAX_READ_BYTES:
        raise ValueError("Файл слишком большой для чтения целиком.")
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("Файл не является текстовым UTF-8 или содержит бинарные данные.") from exc


def _backup(path: Path) -> str | None:
    if not path.exists() or not path.is_file():
        return None
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    backup = WORKSPACE / ".taya_backups" / stamp / _rel(path)
    backup.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, backup)
    return _rel(backup)


def _write_text(path: Path, content: str, *, backup_existing: bool = True) -> str:
    if not isinstance(content, str):
        raise ValueError("Модель не подготовила текст файла.")
    if path.exists() and path.is_dir():
        raise ValueError("По этому пути находится папка, а не файл.")
    backup = _backup(path) if backup_existing and path.exists() else None
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".taya_tmp")
    temp.write_text(content, encoding="utf-8", newline="")
    temp.replace(path)
    suffix = f"\nРезервная копия: {backup}" if backup else ""
    return f"Файл сохранён: {_rel(path)}{suffix}"


def _delete(path: Path) -> str:
    if path == WORKSPACE:
        raise ValueError("Корневую папку workspace удалять нельзя.")
    send2trash(str(path))
    return f"Объект отправлен в корзину Windows: {_rel(path)}"


def _move(path: Path, destination: Path) -> str:
    if path == WORKSPACE:
        raise ValueError("Нельзя перемещать корневую папку workspace.")
    if destination.exists():
        raise FileExistsError("В месте назначения уже существует объект с таким именем.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if path.is_dir():
        try:
            destination.resolve(strict=False).relative_to(path.resolve())
            raise ValueError("Нельзя переместить папку внутрь самой себя.")
        except ValueError as exc:
            if str(exc).startswith("Нельзя"):
                raise
    path.rename(destination)
    return f"Перемещено: {_rel(path)} → {_rel(destination)}"


async def _plan(message: str, state: dict[str, Any], conversation_context: str,
                observations: list[str]) -> dict[str, Any] | None:
    snapshot = _workspace_snapshot(state)
    prompt = (
        "СООБЩЕНИЕ ПОЛЬЗОВАТЕЛЯ:\n" + message +
        "\n\nСОХРАНЁННЫЙ ДИАЛОГ И КОНТЕКСТ:\n" + (conversation_context or "нет") +
        "\n\nСОСТОЯНИЕ И СТРУКТУРА WORKSPACE:\n" + snapshot +
        "\n\nРЕЗУЛЬТАТЫ УЖЕ ВЫПОЛНЕННЫХ ШАГОВ:\n" +
        ("\n\n".join(observations[-5:]) if observations else "нет") +
        "\n\nВыбери следующий шаг. Если задача уже выполнена, верни finish и краткий итог."
    )
    raw = await ask_llm(prompt=prompt, system_prompt=PLANNER_PROMPT)
    data = _parse_json(raw)
    if not data:
        logger.warning("Файловый агент: модель не вернула корректный JSON")
        return None
    allowed = {
        "none", "clarify", "select_project", "set_directory", "list", "search",
        "read", "create_file", "create_folder", "edit_file", "append", "delete",
        "rename", "move", "finish",
    }
    if data.get("action") not in allowed:
        return None
    return data


async def _edit_file(path: Path, instruction: str, message: str,
                     conversation_context: str, observations: list[str]) -> str:
    original = await asyncio.to_thread(_read_text, path)
    if len(original) > MAX_EDIT_CHARS:
        return (
            f"Файл слишком большой для безопасного анализа одним запросом "
            f"({len(original)} символов). Я не стала его менять."
        )
    prompt = f"""ЗАПРОС ПОЛЬЗОВАТЕЛЯ:
{message}

КОНКРЕТНАЯ ИНСТРУКЦИЯ К ФАЙЛУ:
{instruction}

КОНТЕКСТ ДИАЛОГА:
{conversation_context}

РЕЗУЛЬТАТЫ ИССЛЕДОВАНИЯ ПРОЕКТА:
{chr(10).join(observations[-4:])}

ПУТЬ ФАЙЛА: {_rel(path)}

ИСХОДНОЕ СОДЕРЖИМОЕ ФАЙЛА:
<file>
{original}
</file>

Подготовь минимальный набор точных замен по формату из системной инструкции."""
    raw = await ask_llm(prompt=prompt, system_prompt=EDITOR_PROMPT)
    patch = _parse_json(raw)
    edits = patch.get("edits") if patch else None
    if not isinstance(edits, list) or not edits:
        return "Модель не подготовила корректный набор изменений. Файл не тронут."
    if len(edits) > 12:
        return "Модель предложила слишком много отдельных изменений. Файл не тронут."

    updated = original
    applied = 0
    for edit in edits:
        if not isinstance(edit, dict):
            return "Модель вернула некорректную структуру изменений. Файл не тронут."
        old = edit.get("old")
        new = edit.get("new")
        if not isinstance(old, str) or not old or not isinstance(new, str):
            return "В наборе изменений отсутствует точный исходный или новый фрагмент. Файл не тронут."
        count = updated.count(old)
        if count != 1:
            return (
                "Не удалось однозначно сопоставить один из фрагментов с файлом "
                f"(совпадений: {count}). Ничего не записано."
            )
        updated = updated.replace(old, new, 1)
        applied += 1

    if updated == original:
        return "Изменений не получилось. Файл оставлен без изменений."

    backup = await asyncio.to_thread(_backup, path)
    await asyncio.to_thread(_write_text, path, updated, backup_existing=False)
    logger.info("Файл отредактирован агентом: %s; замен: %s", _rel(path), applied)
    summary = str(patch.get("summary") or "Изменения применены.").strip()
    return f"✅ {summary}\nФайл: {_rel(path)}\nРезервная копия: {backup}"


# Kept separate to make confirmation execution explicit and easy to audit.
async def _execute_confirmation(action: dict[str, Any]) -> str:
    state = await get_workspace_state()
    old_path = action["path"]
    if action["kind"] == "delete":
        result = await asyncio.to_thread(_delete, _safe_path(old_path, allow_missing=False))
        def affected(value: str | None) -> bool:
            return bool(value) and (value == old_path or value.startswith(old_path.rstrip("/") + "/"))
        updates = {}
        if affected(state.get("last_file")):
            updates.update(last_file=None, set_file=True)
        if affected(state.get("active_project")):
            updates.update(active_project=None, set_project=True)
        if affected(state.get("current_dir")):
            updates.update(current_dir=".", set_dir=True)
        if updates:
            await set_workspace_state(**updates)
        return result

    if action["kind"] in {"move", "rename"}:
        src = _safe_path(old_path, allow_missing=False)
        dst = _safe_path(action["destination"], allow_missing=True)
        result = await asyncio.to_thread(_move, src, dst)
        new_path = _rel(dst)
        def remap(value: str | None) -> str | None:
            if not value:
                return value
            if value == old_path:
                return new_path
            prefix = old_path.rstrip("/") + "/"
            if value.startswith(prefix):
                return new_path.rstrip("/") + "/" + value[len(prefix):]
            return value
        await set_workspace_state(
            active_project=remap(state.get("active_project")),
            current_dir=remap(state.get("current_dir")),
            last_file=remap(state.get("last_file")),
            set_project=True, set_dir=True, set_file=True,
        )
        return result
    return "Неизвестный тип подтверждения."


async def _confirm_pending(text: str) -> str | None:
    global _PENDING
    async with _PENDING_LOCK:
        if not _PENDING:
            return None
        if time.monotonic() - _PENDING["created"] > 600:
            _PENDING = None
            return "Подтверждение устарело. Повтори запрос, если операция ещё нужна."
        value = (text or "").strip().lower()
        yes = {"да", "давай", "подтверждаю", "выполняй", "согласен", "согласна", "ок", "окей", "подтверждаю удаление", "подтверждаю перенос", "подтверждаю переименование"}
        no = {"нет", "отмена", "отмени", "не надо", "не удаляй", "не перемещай", "не переименовывай"}
        is_yes = value in yes or bool(re.match(r"^(да|ага|конечно|подтверждаю|выполняй)([\s,!.]|$)", value))
        is_no = value in no or bool(re.match(r"^(нет|не надо|отмена|отмени)([\s,!.]|$)", value))
        if is_no:
            _PENDING = None
            return "Хорошо, операцию отменила."
        if not is_yes:
            # A new substantive request supersedes the old pending confirmation.
            _PENDING = None
            return None
        action = _PENDING
        _PENDING = None
        return await _execute_confirmation(action)


async def handle_file_message(message: str, conversation_context: str | None = None) -> str | None:
    """Обрабатывает только подтверждённые файловые/рабочие команды.

    Обычный разговор возвращает None без обращения к LLM.
    """
    global _PENDING
    text = (message or "").strip()
    if not text:
        return None
    try:
        had_pending = _PENDING is not None
        if not had_pending and not await should_handle_file_message(text):
            return None

        confirmed = await _confirm_pending(text)
        if confirmed is not None:
            return confirmed
        # Если ожидалось подтверждение, но пришла новая тема, не отправляем её
        # повторно в файловый планировщик — пусть её обработает обычный роутер.
        if had_pending and _PENDING is None:
            return None

        state = await get_workspace_state()
        context = conversation_context or await build_workspace_context()
        observations: list[str] = []

        for _ in range(MAX_AGENT_STEPS):
            data = await _plan(text, state, context, observations)
            if not data:
                return None
            action = data["action"]

            if action == "none":
                return None
            if action == "clarify":
                return str(data.get("question") or "Уточни, пожалуйста, какой именно проект или файл ты имеешь в виду.")
            if action == "finish":
                return str(data.get("response") or "Готово.")

            if action == "select_project":
                project = data.get("project") or data.get("path")
                folder = _resolve_user_path(project, state, allow_missing=False)
                if not folder.is_dir():
                    return "Выбранный проект не является папкой."
                project_path = _rel(folder)
                state = await set_workspace_state(
                    active_project=project_path, current_dir=project_path,
                    last_file=None, set_project=True, set_dir=True, set_file=True,
                )
                result = f"Активный проект переключён: {project_path}\n\n{_tree(folder)}"
                observations.append(result)
                if len(observations) >= MAX_AGENT_STEPS:
                    return "📂 Теперь работаем с проектом «" + folder.name + "».\n\n" + _tree(folder)
                continue

            if action == "set_directory":
                folder = _resolve_user_path(data.get("path"), state, allow_missing=False)
                if not folder.is_dir():
                    return "Указанный путь не является папкой."
                directory = _rel(folder)
                project = state.get("active_project")
                if project:
                    try:
                        folder.relative_to(_safe_path(project, allow_missing=False))
                    except ValueError:
                        project = None
                state = await set_workspace_state(
                    active_project=project, current_dir=directory,
                    set_project=True, set_dir=True,
                )
                observations.append(f"Текущая папка установлена: {directory}\n{_tree(folder, max_depth=2)}")
                continue

            if action == "list":
                list_path = data.get("path") or state.get("current_dir") or "."
                folder = _resolve_user_path(str(list_path), state, allow_missing=False)
                if not folder.is_dir():
                    return "Это не папка."
                active_project = state.get("active_project")
                if active_project:
                    try:
                        folder.relative_to(_safe_path(active_project, allow_missing=False))
                    except ValueError:
                        active_project = None
                await set_workspace_state(
                    active_project=active_project, current_dir=_rel(folder),
                    set_project=True, set_dir=True,
                )
                result = _list_dir(folder)
                if data.get("continue") is True:
                    observations.append(result)
                    continue
                return result + "\n\nТекущую папку запомнила."

            if action == "search":
                raw_path = data.get("path")
                start = _resolve_user_path(raw_path, state, allow_missing=False) if raw_path else _safe_path(state.get("current_dir") or ".", allow_missing=False)
                if start.is_file():
                    start = start.parent
                result = await asyncio.to_thread(_search, str(data.get("query") or ""), start)
                observations.append(result[:9000])
                if data.get("continue") is not True:
                    return result
                continue

            if action == "read":
                path = _resolve_user_path(data.get("path"), state, allow_missing=False)
                content = await asyncio.to_thread(_read_text, path)
                await set_workspace_state(last_file=_rel(path), set_file=True)
                result = f"СОДЕРЖИМОЕ ФАЙЛА {_rel(path)}:\n{content[:12000]}"
                if data.get("continue") is True:
                    observations.append(result)
                    continue
                return result

            if action == "create_folder":
                path = _resolve_user_path(data.get("path"), state, allow_missing=True)
                if path.exists():
                    return "Такая папка или файл уже существует."
                path.mkdir(parents=True, exist_ok=False)
                await set_workspace_state(current_dir=_rel(path), set_dir=True)
                return f"✅ Создала папку: {_rel(path)}"

            if action == "create_file":
                path = _resolve_user_path(data.get("path"), state, allow_missing=True)
                if path.exists():
                    return "Файл уже существует. Если нужно изменить его содержимое, скажи об этом — я сохраню резервную копию перед изменением."
                content = data.get("content")
                if content is None:
                    content = ""
                result = await asyncio.to_thread(_write_text, path, str(content), backup_existing=False)
                await set_workspace_state(last_file=_rel(path), set_file=True)
                return "✅ " + result

            if action == "append":
                path = _resolve_user_path(data.get("path"), state, allow_missing=False)
                if not path.is_file():
                    return "Это не файл."
                addition = data.get("content")
                if not isinstance(addition, str):
                    return "Не поняла, какой текст нужно добавить."
                original = await asyncio.to_thread(_read_text, path)
                result = await asyncio.to_thread(_write_text, path, original + addition, backup_existing=True)
                await set_workspace_state(last_file=_rel(path), set_file=True)
                return "✅ Текст добавлен. " + result

            if action == "edit_file":
                path = _resolve_user_path(data.get("path"), state, allow_missing=False)
                instruction = str(data.get("instruction") or text)
                result = await _edit_file(path, instruction, text, context, observations)
                if result.startswith("✅"):
                    await set_workspace_state(last_file=_rel(path), set_file=True)
                return result

            if action == "delete":
                path = _resolve_user_path(data.get("path"), state, allow_missing=False)
                if path == WORKSPACE:
                    return "Корневую рабочую папку удалить нельзя."
                _PENDING = {"kind": "delete", "path": _rel(path), "created": time.monotonic()}
                return f"⚠️ Удалить «{_rel(path)}» и отправить в корзину Windows?\nОтветь «да» для подтверждения или «нет» для отмены."

            if action in {"rename", "move"}:
                src = _resolve_user_path(data.get("path"), state, allow_missing=False)
                destination_raw = data.get("destination")
                if not destination_raw:
                    return "Не удалось определить новое имя или место назначения."
                dst = _resolve_user_path(destination_raw, state, allow_missing=True)
                if action == "rename" and "/" not in str(destination_raw).replace("\\", "/"):
                    dst = src.with_name(str(destination_raw).strip())
                    _safe_path(_rel(dst), allow_missing=True)
                elif action == "move" and dst.exists() and dst.is_dir():
                    dst = _safe_path(f"{_rel(dst)}/{src.name}", allow_missing=True)
                _PENDING = {
                    "kind": "rename" if action == "rename" else "move",
                    "path": _rel(src), "destination": _rel(dst),
                    "created": time.monotonic(),
                }
                return f"⚠️ Переместить/переименовать «{_rel(src)}» → «{_rel(dst)}»?\nОтветь «да» или «нет»."

        if observations:
            return "Я изучила часть проекта, но не успела безопасно завершить задачу. Вот что удалось выяснить:\n\n" + observations[-1][:3000]
        return None

    except (ValueError, FileNotFoundError, PermissionError, OSError) as exc:
        logger.warning("Файловый агент: %s", exc)
        return f"Не получилось выполнить операцию: {exc}"
    except Exception:
        logger.exception("Критическая ошибка файлового агента")
        return "При работе с проектом произошла ошибка. Подробности записаны в журнал."

