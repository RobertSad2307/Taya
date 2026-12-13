"""
Версионные миграции базы данных.

Каждая миграция — именованная функция с уникальным номером.
Применённые версии хранятся в таблице schema_version.
Новые миграции добавляются только в конец списка MIGRATIONS —
никогда не меняйте уже применённые.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable

import aiosqlite

from app.core.logger import logger


Migration = Callable[[aiosqlite.Connection], Awaitable[None]]

MIGRATIONS: list[tuple[int, str, Migration]] = []


def migration(version: int, name: str):
    """Декоратор регистрации миграции."""

    def decorator(func: Migration) -> Migration:
        MIGRATIONS.append((version, name, func))
        MIGRATIONS.sort(key=lambda item: item[0])
        return func

    return decorator


async def _current_version(db: aiosqlite.Connection) -> int:
    async with db.execute("SELECT version FROM schema_version WHERE id = 1") as cursor:
        row = await cursor.fetchone()
        return int(row[0]) if row else 0


async def _set_version(db: aiosqlite.Connection, version: int) -> None:
    await db.execute(
        "UPDATE schema_version SET version = ? WHERE id = 1",
        (version,),
    )


async def apply_migrations(db: aiosqlite.Connection) -> None:
    """Применяет все миграции новее текущей версии."""

    current = await _current_version(db)

    for version, name, func in MIGRATIONS:
        if version <= current:
            continue

        logger.info("Применение миграции v%d: %s", version, name)
        await func(db)
        await _set_version(db, version)
        await db.commit()
        logger.info("Миграция v%d применена", version)


# ---------------------------------------------------------------------------
# Миграции проекта
# ---------------------------------------------------------------------------

@migration(1, "tasks.project_id")
async def _migration_1(db: aiosqlite.Connection) -> None:
    """Добавляет project_id в tasks (для старых баз)."""

    cursor = await db.execute("PRAGMA table_info(tasks)")
    columns = [row[1] for row in await cursor.fetchall()]

    if "project_id" not in columns:
        await db.execute("""
            ALTER TABLE tasks
            ADD COLUMN project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL
        """)


@migration(2, "memories_fts")
async def _migration_2(db: aiosqlite.Connection) -> None:
    """Создаёт полнотекстовый индекс FTS5 для воспоминаний."""

    await db.execute("""
        CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
            content,
            content='memories',
            content_rowid='id'
        )
    """)

    await db.execute("""
        CREATE TRIGGER IF NOT EXISTS memories_ai AFTER INSERT ON memories
        BEGIN
            INSERT INTO memories_fts(rowid, content)
            VALUES (new.id, new.content);
        END
    """)

    await db.execute("""
        CREATE TRIGGER IF NOT EXISTS memories_ad AFTER DELETE ON memories
        BEGIN
            INSERT INTO memories_fts(memories_fts, rowid, content)
            VALUES ('delete', old.id, old.content);
        END
    """)

    await db.execute("""
        CREATE TRIGGER IF NOT EXISTS memories_au AFTER UPDATE OF content ON memories
        BEGIN
            INSERT INTO memories_fts(memories_fts, rowid, content)
            VALUES ('delete', old.id, old.content);
            INSERT INTO memories_fts(rowid, content)
            VALUES (new.id, new.content);
        END
    """)

    # Первичное наполнение индекса существующими записями.
    await db.execute("""
        INSERT INTO memories_fts(rowid, content)
        SELECT id, content FROM memories m
        WHERE NOT EXISTS (
            SELECT 1 FROM memories_fts WHERE rowid = m.id
        )
    """)


@migration(3, "workspace_context")
async def _migration_3(db: aiosqlite.Connection) -> None:
    """Создаёт таблицы рабочего контекста файлового агента."""

    await db.execute("""
        CREATE TABLE IF NOT EXISTS taya_workspace_state (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            active_project TEXT,
            current_dir TEXT NOT NULL DEFAULT '.',
            last_file TEXT,
            updated_at TEXT NOT NULL
        )
    """)

    await db.execute("""
        INSERT OR IGNORE INTO taya_workspace_state
        (id, active_project, current_dir, last_file, updated_at)
        VALUES (1, NULL, '.', NULL, datetime('now'))
    """)

    await db.execute("""
        CREATE TABLE IF NOT EXISTS taya_workspace_turns (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)

    await db.execute("""
        CREATE INDEX IF NOT EXISTS idx_taya_workspace_turns_created
        ON taya_workspace_turns(id DESC)
    """)


@migration(4, "performance_indexes")
async def _migration_4(db: aiosqlite.Connection) -> None:
    """Добавляет индексы для ускорения типичных запросов."""

    # memories: поиск активных по категории
    await db.execute("""
        CREATE INDEX IF NOT EXISTS idx_memories_active_category
        ON memories(is_active, category)
    """)

    # memories: поиск по confidence (для сортировки релевантности)
    await db.execute("""
        CREATE INDEX IF NOT EXISTS idx_memories_confidence
        ON memories(confidence DESC)
        WHERE is_active = 1
    """)

    # events: ближайшие события
    await db.execute("""
        CREATE INDEX IF NOT EXISTS idx_events_start_at
        ON events(start_at)
        WHERE status = 'planned' AND start_at IS NOT NULL
    """)

    # tasks: дедлайны
    await db.execute("""
        CREATE INDEX IF NOT EXISTS idx_tasks_due_at
        ON tasks(due_at)
        WHERE status = 'planned' AND due_at IS NOT NULL
    """)

    # history: последние события по типу
    await db.execute("""
        CREATE INDEX IF NOT EXISTS idx_history_type_created
        ON history(event_type, created_at DESC)
    """)


@migration(5, "memory_tags")
async def _migration_5(db: aiosqlite.Connection) -> None:
    """Добавляет систему тегов для воспоминаний."""

    await db.execute("""
        CREATE TABLE IF NOT EXISTS tags (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE
        )
    """)

    await db.execute("""
        CREATE TABLE IF NOT EXISTS memory_tags (
            memory_id INTEGER NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
            tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
            PRIMARY KEY (memory_id, tag_id)
        )
    """)

    await db.execute("""
        CREATE INDEX IF NOT EXISTS idx_memory_tags_tag
        ON memory_tags(tag_id)
    """)


@migration(7, "favourites")
async def _migration_7(db: aiosqlite.Connection) -> None:
    """Добавляет таблицу избранных воспоминаний."""

    await db.execute("""
        CREATE TABLE IF NOT EXISTS favourites (
            memory_id INTEGER PRIMARY KEY REFERENCES memories(id) ON DELETE CASCADE,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)


@migration(8, "class_schedule")
async def _migration_8(db: aiosqlite.Connection) -> None:
    """Добавляет таблицу расписания занятий."""

    await db.execute("""
        CREATE TABLE IF NOT EXISTS class_schedule (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            day_of_week INTEGER NOT NULL,  -- 1=Пн, 2=Вт, ..., 7=Вс
            start_time TEXT NOT NULL,       -- 'HH:MM'
            end_time TEXT NOT NULL,          -- 'HH:MM'
            subject TEXT NOT NULL,
            classroom TEXT,
            teacher TEXT,
            is_active INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    await db.execute("""
        CREATE INDEX IF NOT EXISTS idx_schedule_day
        ON class_schedule(day_of_week, start_time)
        WHERE is_active = 1
    """)


@migration(6, "recurring_events")
async def _migration_6(db: aiosqlite.Connection) -> None:
    """Добавляет поддержку повторяющихся событий."""

    await db.execute("""
        CREATE TABLE IF NOT EXISTS recurring_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT,
            recurrence TEXT NOT NULL,
            next_occurrence TEXT,
            last_triggered TEXT,
            is_active INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    await db.execute("""
        CREATE INDEX IF NOT EXISTS idx_recurring_next
        ON recurring_events(next_occurrence)
        WHERE is_active = 1
    """)