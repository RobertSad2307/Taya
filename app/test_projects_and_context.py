
import asyncio
import aiosqlite

from app.database.db import init_db, DB_PATH
from app.database.projects import create_project
from app.database.tasks import create_task
from app.services.context_builder import build_context


async def main():
    project_id = None
    task_id = None

    try:
        print("\n1. Проверка и обновление базы данных...")
        await init_db()

        print("\n2. Создание тестового проекта...")
        project_id = await create_project(
            title="ТЕСТОВЫЙ ПРОЕКТ ТАИ",
            description="Проверка системы проектов",
            priority=1
        )

        print("Проект создан:", project_id)

        print("\n3. Создание задачи внутри проекта...")
        task_id = await create_task(
            title="ТЕСТОВАЯ ЗАДАЧА ТАИ",
            description="Проверка связи задачи с проектом",
            priority=1,
            project_id=project_id
        )

        print("Задача создана:", task_id)

        print("\n4. Проверка связи в базе...")
        async with aiosqlite.connect(DB_PATH) as db:
            cursor = await db.execute(
                "SELECT project_id FROM tasks WHERE id = ?",
                (task_id,)
            )
            row = await cursor.fetchone()

            assert row is not None
            assert row[0] == project_id

        print("Связь проекта и задачи подтверждена.")

        print("\n5. Проверка сборщика контекста...")
        context = await build_context(
            "Какие у меня сейчас проекты?"
        )

        print("\nПОЛУЧЕННЫЙ КОНТЕКСТ:")
        print(context)

        assert "ТЕСТОВЫЙ ПРОЕКТ ТАИ" in context
        assert "ТЕСТОВАЯ ЗАДАЧА ТАИ" in context

        print("\nТЕСТ УСПЕШНО ПРОЙДЕН!")

    finally:
        print("\n6. Удаление временных тестовых записей...")

        async with aiosqlite.connect(DB_PATH) as db:
            if task_id is not None:
                await db.execute(
                    "DELETE FROM tasks WHERE id = ?",
                    (task_id,)
                )

            if project_id is not None:
                await db.execute(
                    "DELETE FROM projects WHERE id = ?",
                    (project_id,)
                )

            await db.commit()

        print("Тестовые записи очищены.")


if __name__ == "__main__":
    asyncio.run(main())
