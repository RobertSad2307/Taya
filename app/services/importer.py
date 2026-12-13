"""
Импорт данных из JSON-экспорта Таи.

Восстанавливает memories, tasks, projects, events из файла,
созданного командой /export. Использует INSERT OR IGNORE
для избежания дубликатов по id.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import aiosqlite

from app.core.logger import logger
from app.database.db import DB_PATH

# Таблицы и их колонки (порядок важен для INSERT)
_TABLES: dict[str, list[str]] = {
    "memories": ["id", "content", "category", "confidence", "source", "is_active", "created_at", "updated_at"],
    "tasks": ["id", "title", "description", "status", "priority", "due_at", "created_at", "updated_at", "project_id"],
    "projects": ["id", "title", "description", "status", "priority", "created_at", "updated_at"],
    "events": ["id", "title", "description", "start_at", "end_at", "location", "status", "source", "created_at"],
}


def validate_export(data: dict[str, Any]) -> dict[str, list[dict]]:
    """
    Валидирует структуру экспорта.

    Returns
    -------
    dict
        Только те таблицы, которые присутствуют и валидны.

    Raises
    ------
    ValueError
        Если данные вообще не похожи на экспорт Таи.
    """
    if not isinstance(data, dict):
        raise ValueError("Экспорт должен быть JSON-объектом")

    result: dict[str, list[dict]] = {}

    for table, columns in _TABLES.items():
        rows = data.get(table)
        if rows is None:
            continue
        if not isinstance(rows, list):
            logger.warning("Таблица %s в экспорте не список, пропускаю", table)
            continue

        valid_rows = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            # Проверяем что есть хотя бы id
            if "id" not in row:
                continue
            valid_rows.append(row)

        if valid_rows:
            result[table] = valid_rows

    if not result:
        raise ValueError("Файл не содержит знакомых таблиц (memories, tasks, projects, events)")

    return result


async def import_data(data: dict[str, Any]) -> dict[str, int]:
    """
    Импортирует данные из валидированного экспорта.

    Returns
    -------
    dict
        Количество импортированных записей по каждой таблице.
    """
    validated = validate_export(data)
    counts: dict[str, int] = {}

    async with aiosqlite.connect(DB_PATH) as db:
        for table, rows in validated.items():
            columns = _TABLES[table]
            placeholders = ", ".join("?" for _ in columns)
            col_names = ", ".join(columns)

            imported = 0
            for row in rows:
                values = [row.get(col) for col in columns]
                try:
                    await db.execute(
                        f"INSERT OR IGNORE INTO {table} ({col_names}) VALUES ({placeholders})",
                        values,
                    )
                    imported += 1
                except Exception as e:
                    logger.warning("Импорт %s id=%s пропущен: %s", table, row.get("id"), e)

            await db.commit()
            counts[table] = imported

    logger.info("Импорт завершён: %s", counts)
    return counts


async def import_from_file(filepath: str | Path) -> dict[str, int]:
    """Читает JSON-файл и импортирует его."""
    path = Path(filepath)

    if not path.exists():
        raise FileNotFoundError(f"Файл не найден: {filepath}")

    with open(path, encoding="utf-8") as f:
        data = json.load(f)

    return await import_data(data)