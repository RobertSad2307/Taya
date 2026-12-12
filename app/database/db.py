"""
Подключение к базе и инициализация схемы.

Схема описана декларативно (CREATE TABLE IF NOT EXISTS +
индексы), а изменения структуры выполняются через версионные
миграции из app.database.migrations. Таблица schema_version
хранит номер применённой миграции.
"""
from pathlib import Path

import aiosqlite

from app.core.config import BASE_DIR

DB_PATH = BASE_DIR / "data" / "taya.db"


async def init_db() -> None:
    """Создаёт таблицы и применяет миграции при необходимости."""

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA foreign_keys = ON")

        # Таблица версий схемы.
        await db.execute("""
            CREATE TABLE IF NOT EXISTS schema_version (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                version INTEGER NOT NULL DEFAULT 0
            )
        """)

        await db.execute("""
            INSERT OR IGNORE INTO schema_version (id, version)
            VALUES (1, 0)
        """)

        # --- Декларативная схема ---

        await db.execute("""
            CREATE TABLE IF NOT EXISTS message_queue (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_message_id INTEGER NOT NULL,
                chat_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                message_text TEXT NOT NULL,
                received_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                status TEXT NOT NULL DEFAULT 'pending',
                attempts INTEGER DEFAULT 0,
                batch_id TEXT,
                response TEXT,
                error TEXT,
                processed_at TEXT
            )
        """)

        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_message_queue_status
            ON message_queue(status, received_at)
        """)

        await db.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_message_queue_telegram
            ON message_queue(chat_id, telegram_message_id)
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                content TEXT NOT NULL,
                category TEXT NOT NULL,
                confidence REAL DEFAULT 1.0,
                source TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                expires_at TEXT,
                is_active INTEGER DEFAULT 1
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT,
                status TEXT NOT NULL DEFAULT 'in_progress',
                priority INTEGER DEFAULT 3,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT,
                status TEXT NOT NULL DEFAULT 'planned',
                priority INTEGER DEFAULT 3,
                due_at TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL
            )
        """)

        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_tasks_project_id
            ON tasks(project_id)
        """)

        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_tasks_status
            ON tasks(status)
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT,
                start_at TEXT,
                end_at TEXT,
                location TEXT,
                status TEXT NOT NULL DEFAULT 'planned',
                source TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_type TEXT NOT NULL,
                content TEXT NOT NULL,
                source TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # --- Миграции ---

        from app.database.migrations import apply_migrations
        await apply_migrations(db)

        await db.commit()

    from app.core.logger import logger
    logger.info("База памяти готова: %s", DB_PATH)