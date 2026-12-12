"""Постоянный рабочий контекст Таи: активный проект и недавний диалог.

Хранит данные в существующей SQLite-базе data/taya.db.
Ничего не удаляет и не пересоздаёт из уже существующих таблиц.
"""
from __future__ import annotations

import asyncio
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DB_PATH = PROJECT_ROOT / "data" / "taya.db"

_INIT_LOCK = threading.Lock()
_INITIALIZED = False


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def _connection() -> Iterator[sqlite3.Connection]:
    """Открывает SQLite-соединение и гарантированно закрывает его."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout = 30000")
        conn.execute("PRAGMA foreign_keys = ON")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _init_sync() -> None:
    """Безопасно создаёт только две таблицы рабочего контекста, если их нет."""
    global _INITIALIZED
    if _INITIALIZED:
        return
    with _INIT_LOCK:
        if _INITIALIZED:
            return
        with _connection() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute(
                """CREATE TABLE IF NOT EXISTS taya_workspace_state (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    active_project TEXT,
                    current_dir TEXT NOT NULL DEFAULT '.',
                    last_file TEXT,
                    updated_at TEXT NOT NULL
                )"""
            )
            conn.execute(
                """INSERT OR IGNORE INTO taya_workspace_state
                   (id, active_project, current_dir, last_file, updated_at)
                   VALUES (1, NULL, '.', NULL, ?)""",
                (_now(),),
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS taya_workspace_turns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )"""
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_taya_workspace_turns_created "
                "ON taya_workspace_turns(id DESC)"
            )
        _INITIALIZED = True


def _get_state_sync() -> dict[str, Any]:
    _init_sync()
    with _connection() as conn:
        row = conn.execute(
            "SELECT active_project, current_dir, last_file, updated_at "
            "FROM taya_workspace_state WHERE id = 1"
        ).fetchone()
    if row is None:
        return {
            "active_project": None,
            "current_dir": ".",
            "last_file": None,
            "updated_at": None,
        }
    return dict(row)


def _set_state_sync(
    active_project: str | None = None,
    current_dir: str | None = None,
    last_file: str | None = None,
    *,
    set_project: bool = False,
    set_dir: bool = False,
    set_file: bool = False,
) -> dict[str, Any]:
    _init_sync()
    with _connection() as conn:
        row = conn.execute(
            "SELECT active_project, current_dir, last_file "
            "FROM taya_workspace_state WHERE id = 1"
        ).fetchone()
        current = dict(row) if row else {
            "active_project": None,
            "current_dir": ".",
            "last_file": None,
        }

        if set_project:
            current["active_project"] = active_project
        if set_dir:
            current["current_dir"] = current_dir or "."
        if set_file:
            current["last_file"] = last_file

        conn.execute(
            """INSERT INTO taya_workspace_state
               (id, active_project, current_dir, last_file, updated_at)
               VALUES (1, ?, ?, ?, ?)
               ON CONFLICT(id) DO UPDATE SET
                   active_project = excluded.active_project,
                   current_dir = excluded.current_dir,
                   last_file = excluded.last_file,
                   updated_at = excluded.updated_at""",
            (
                current["active_project"],
                current["current_dir"],
                current["last_file"],
                _now(),
            ),
        )
    current["updated_at"] = _now()
    return current


def _add_turn_sync(role: str, content: str) -> None:
    _init_sync()
    role = (role or "").strip().lower()
    if role not in {"user", "assistant", "system", "tool"}:
        raise ValueError(f"Недопустимая роль сообщения: {role}")
    content = str(content or "").strip()
    if not content:
        return
    with _connection() as conn:
        conn.execute(
            "INSERT INTO taya_workspace_turns(role, content, created_at) "
            "VALUES (?, ?, ?)",
            (role, content[:12000], _now()),
        )
        conn.execute(
            "DELETE FROM taya_workspace_turns WHERE id NOT IN "
            "(SELECT id FROM taya_workspace_turns ORDER BY id DESC LIMIT 60)"
        )


def _recent_turns_sync(limit: int = 8) -> list[dict[str, str]]:
    _init_sync()
    safe_limit = max(1, min(int(limit), 60))
    with _connection() as conn:
        rows = conn.execute(
            "SELECT role, content, created_at FROM taya_workspace_turns "
            "ORDER BY id DESC LIMIT ?",
            (safe_limit,),
        ).fetchall()
    return [dict(row) for row in reversed(rows)]


async def get_workspace_state() -> dict[str, Any]:
    return await asyncio.to_thread(_get_state_sync)


async def set_workspace_state(
    *,
    active_project: str | None = None,
    current_dir: str | None = None,
    last_file: str | None = None,
    set_project: bool = False,
    set_dir: bool = False,
    set_file: bool = False,
) -> dict[str, Any]:
    return await asyncio.to_thread(
        _set_state_sync,
        active_project,
        current_dir,
        last_file,
        set_project=set_project,
        set_dir=set_dir,
        set_file=set_file,
    )


async def add_conversation_turn(role: str, content: str) -> None:
    await asyncio.to_thread(_add_turn_sync, role, content)


async def get_recent_conversation(limit: int = 8) -> list[dict[str, str]]:
    return await asyncio.to_thread(_recent_turns_sync, limit)


async def build_workspace_context(limit: int = 8) -> str:
    state, turns = await asyncio.gather(
        get_workspace_state(),
        get_recent_conversation(limit),
    )
    lines = [
        "СОХРАНЁННОЕ РАБОЧЕЕ СОСТОЯНИЕ:",
        f"Активный проект: {state.get('active_project') or 'не выбран'}",
        f"Текущая папка: {state.get('current_dir') or '.'}",
        f"Последний файл: {state.get('last_file') or 'не выбран'}",
    ]
    if turns:
        lines.append("\nПОСЛЕДНИЙ ДИАЛОГ:")
        for turn in turns:
            label = "Пользователь" if turn["role"] == "user" else "Тая"
            lines.append(f"{label}: {turn['content'][:1400]}")
    return "\n".join(lines)
