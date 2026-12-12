
import asyncio

from app.database.tasks import (
    create_task,
    get_task_by_id,
    update_task,
    get_tasks
)


async def main():
    print("1. Создаём задачу...")

    task_id = await create_task(
        title="Подготовить домашнее задание",
        description="Тестовая задача для Таи",
        priority=2,
        due_at="2026-11-28 18:00"
    )

    print(f"Задача создана. ID: {task_id}")

    print("\n2. Получаем задачу по ID...")

    task = await get_task_by_id(task_id)
    print(task)

    print("\n3. Изменяем задачу...")

    updated = await update_task(
        task_id,
        title="Подготовить задания по математике",
        priority=1
    )

    print(f"Обновление успешно: {updated}")

    print("\n4. Проверяем результат...")

    task = await get_task_by_id(task_id)
    print(task)

    print("\n5. Получаем список задач...")

    tasks = await get_tasks()

    for item in tasks:
        print(item)


if __name__ == "__main__":
    asyncio.run(main())
