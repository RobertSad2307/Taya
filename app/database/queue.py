"""Слой очереди сообщений: персистентная очередь в SQLite."""
from __future__ import annotations

from typing import Any

import aiosqlite

from app.database.db import DB_PATH


async def enqueue_message(
    telegram_message_id: int,
    chat_id: int,
    user_id: int,
    message_text: str,
    batch_id: str | None = None,
) -> int | None:
    """Сохраняет входящее сообщение в очередь."""

    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """
            INSERT OR IGNORE INTO message_queue (
                telegram_message_id,
                chat_id,
                user_id,
                message_text,
                batch_id
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                telegram_message_id,
                chat_id,
                user_id,
                message_text,
                batch_id,
            ),
        )

        await db.commit()

        if cursor.lastrowid:
            return cursor.lastrowid

        cursor = await db.execute(
            """
            SELECT id FROM message_queue
            WHERE chat_id = ? AND telegram_message_id = ?
            """,
            (chat_id, telegram_message_id),
        )

        row = await cursor.fetchone()

        return row[0] if row else None


async def get_pending_messages(limit: int = 50) -> list[Any]:
    """Получает ожидающие сообщения в порядке поступления."""

    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """
            SELECT id, telegram_message_id, chat_id, user_id,
                   message_text, received_at, batch_id
            FROM message_queue
            WHERE status = 'pending'
            ORDER BY received_at ASC, id ASC
            LIMIT ?
            """,
            (limit,),
        )

        return await cursor.fetchall()


async def mark_processing(message_id: int) -> bool:
    """Отмечает сообщение как находящееся в обработке."""

    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """
            UPDATE message_queue
            SET status = 'processing',
                attempts = attempts + 1
            WHERE id = ? AND status = 'pending'
            """,
            (message_id,),
        )

        await db.commit()

        return cursor.rowcount > 0


async def mark_completed(message_id: int, response: str) -> None:
    """Отмечает сообщение обработанным и сохраняет ответ."""

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            UPDATE message_queue
            SET status = 'completed',
                response = ?,
                processed_at = CURRENT_TIMESTAMP,
                error = NULL
            WHERE id = ?
            """,
            (response, message_id),
        )

        await db.commit()


async def mark_failed(message_id: int, error: str) -> None:
    """Сохраняет ошибку обработки."""

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            UPDATE message_queue
            SET status = 'failed',
                error = ?
            WHERE id = ?
            """,
            (error, message_id),
        )

        await db.commit()


async def recover_queue() -> int:
    """Возвращает незавершённые сообщения в очередь после перезапуска."""

    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """
            UPDATE message_queue
            SET status = 'pending',
                error = 'Восстановлено после перезапуска'
            WHERE status = 'processing'
            """
        )

        await db.commit()

        return cursor.rowcount