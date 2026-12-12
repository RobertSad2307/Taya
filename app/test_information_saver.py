
import asyncio

from app.services.information_saver import save_extracted_information
from app.database.memory import get_recent_memories
from app.database.tasks import get_tasks
from app.database.events import get_events


async def main():
    test_data = {
        "memories": [
            {
                "content": "Предпочитаю заниматься сложными задачами утром.",
                "category": "preferences"
            }
        ],
        "tasks": [
            {
                "title": "Сдать три задания по математике",
                "description": "Тестовая задача Таи",
                "priority": 2,
                "due_at": None
            }
        ],
        "events": [
            {
                "title": "Занятие по математике",
                "description": "Тестовое событие Таи",
                "start_at": "2026-11-28 10:00",
                "end_at": None,
                "location": "Университет"
            }
        ]
    }

    print("1. Сохраняем извлечённую информацию...")

    result = await save_extracted_information(
        test_data,
        source="test"
    )

    print(result)

    print("\n2. Проверяем воспоминания...")
    memories = await get_recent_memories(5)

    for memory in memories:
        print(memory)

    print("\n3. Проверяем задачи...")
    tasks = await get_tasks()

    for task in tasks:
        print(task)

    print("\n4. Проверяем события...")
    events = await get_events(5)

    for event in events:
        print(event)


if __name__ == "__main__":
    asyncio.run(main())
