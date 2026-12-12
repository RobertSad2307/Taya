
import asyncio
import aiosqlite

from app.database.db import DB_PATH


async def main():
    async with aiosqlite.connect(DB_PATH) as db:

        print("\n=== ПОСЛЕДНИЕ ВОСПОМИНАНИЯ ===")

        cursor = await db.execute("""
            SELECT id, content, category, confidence, source, created_at
            FROM memories
            ORDER BY id DESC
            LIMIT 5
        """)

        for row in await cursor.fetchall():
            print(row)

        print("\n=== ПОСЛЕДНИЕ ЗАДАЧИ ===")

        cursor = await db.execute("""
            SELECT id, title, description, status, priority, due_at
            FROM tasks
            ORDER BY id DESC
            LIMIT 5
        """)

        for row in await cursor.fetchall():
            print(row)

        print("\n=== ПОСЛЕДНИЕ СОБЫТИЯ ===")

        cursor = await db.execute("""
            SELECT id, title, description, start_at, location, source
            FROM events
            ORDER BY id DESC
            LIMIT 5
        """)

        for row in await cursor.fetchall():
            print(row)


if __name__ == "__main__":
    asyncio.run(main())
