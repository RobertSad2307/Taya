
import re
from difflib import SequenceMatcher

import aiosqlite

from app.core.config import MEMORY_DEDUP_THRESHOLD
from app.core.logger import logger
from app.database.db import DB_PATH


def normalize_text(text: str) -> str:
    text = (text or "").lower().replace("ё", "е")
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def similarity(first: str, second: str) -> float:
    first_norm = normalize_text(first)
    second_norm = normalize_text(second)

    if not first_norm or not second_norm:
        return 0.0

    if first_norm == second_norm:
        return 1.0

    # Ранняя фильтрация: если длины отличаются более чем в 3 раза,
    # similarity точно ниже порога дедупликации (0.96).
    len_ratio = min(len(first_norm), len(second_norm)) / max(len(first_norm), len(second_norm))
    if len_ratio < 0.5:
        return 0.0

    return SequenceMatcher(
        None,
        first_norm,
        second_norm,
    ).ratio()


async def save_memory(
    content: str,
    category: str = "general",
    confidence: float = 1.0,
    source: str = "conversation",
):
    """
    Сохраняет воспоминание.
    Очевидный повтор обновляет существующую запись,
    а не создаёт новую.
    """
    if not content or not content.strip():
        raise ValueError("Содержание воспоминания не может быть пустым")

    content = content.strip()
    confidence = max(0.0, min(1.0, float(confidence)))

    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row

        cursor = await db.execute(
            """
            SELECT id, content, category, confidence
            FROM memories
            WHERE is_active = 1
            ORDER BY updated_at DESC
            LIMIT 500
            """
        )

        rows = await cursor.fetchall()
        duplicate = None

        for row in rows:
            if similarity(content, row["content"]) >= MEMORY_DEDUP_THRESHOLD:
                duplicate = row
                break

        if duplicate:
            old_confidence = float(duplicate["confidence"] or 0)
            new_confidence = max(old_confidence, confidence)

            old_category = duplicate["category"]
            new_category = (
                category
                if old_category == "general" and category != "general"
                else old_category
            )

            await db.execute(
                """
                UPDATE memories
                SET confidence = ?,
                    category = ?,
                    source = COALESCE(?, source),
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (
                    new_confidence,
                    new_category,
                    source,
                    duplicate["id"],
                ),
            )

            await db.commit()
            return duplicate["id"]

        cursor = await db.execute(
            """
            INSERT INTO memories (
                content,
                category,
                confidence,
                source
            )
            VALUES (?, ?, ?, ?)
            """,
            (content, category, confidence, source),
        )

        await db.commit()
        memory_id = cursor.lastrowid

        # Авто-тегирование по категории
        if category and category != "general":
            try:
                from app.database.tags import tag_memory
                await tag_memory(memory_id, category)
            except Exception:
                pass  # Теги — необязательны, не ломаем сохранение

        return memory_id


def _fts_query(words: list[str]) -> str:
    """
    Собирает FTS5-выражение из слов запроса.
    Каждое слово ищется с префиксным матчингом (слово*),
    слова соединяются через OR — совпадение по любому из них.
    """
    return " OR ".join(f'"{word}"*' for word in words)


async def search_memories(query: str, limit: int = 10):
    """
    Ищет воспоминания через полнотекстовый индекс FTS5.
    Если FTS-индекс пуст или недоступен — откатывается
    на прежний поиск через LIKE.
    """
    if not query or not query.strip():
        return []

    words = list(dict.fromkeys(
        word
        for word in normalize_text(query).split()
        if len(word) >= 3
    ))

    if not words:
        return []

    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row

        # 1. Основной путь — FTS5.
        try:
            cursor = await db.execute(
                """
                SELECT m.id, m.content, m.category,
                       m.confidence, m.created_at,
                       bm25(memories_fts) AS rank
                FROM memories_fts
                JOIN memories m ON m.id = memories_fts.rowid
                WHERE memories_fts MATCH ?
                  AND m.is_active = 1
                ORDER BY rank
                LIMIT ?
                """,
                (_fts_query(words), limit),
            )

            rows = await cursor.fetchall()

            if rows:
                return rows
        except Exception:
            logger.exception("FTS-поиск не сработал, откат на LIKE")

        # 2. Fallback — прежний поиск по подстроке.
        conditions = " OR ".join(
            "LOWER(content) LIKE ?" for _ in words
        )

        params = [f"%{word}%" for word in words]

        cursor = await db.execute(
            f"""
            SELECT id, content, category, confidence, created_at
            FROM memories
            WHERE is_active = 1
              AND ({conditions})
            ORDER BY confidence DESC, updated_at DESC
            LIMIT ?
            """,
            (*params, limit),
        )

        return await cursor.fetchall()


async def get_recent_memories(limit: int = 20):
    """Возвращает последние активные воспоминания."""
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """
            SELECT id, content, category, confidence, created_at
            FROM memories
            WHERE is_active = 1
            ORDER BY updated_at DESC
            LIMIT ?
            """,
            (limit,),
        )

        return await cursor.fetchall()


async def deactivate_memory(memory_id: int):
    """Мягко отключает воспоминание без удаления из базы."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            UPDATE memories
            SET is_active = 0,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (memory_id,),
        )

        await db.commit()
