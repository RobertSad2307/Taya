
import asyncio

from app.database.history import log_event, get_history


async def main():
    await log_event(
        event_type="project",
        content="Создана система памяти Таи.",
        source="test"
    )

    await log_event(
        event_type="decision",
        content="Для хранения данных используется SQLite.",
        source="test"
    )

    events = await get_history()

    print("\nИстория событий Таи:\n")

    for event in events:
        print(
            f"ID: {event[0]}\n"
            f"Тип: {event[1]}\n"
            f"Содержание: {event[2]}\n"
            f"Источник: {event[3]}\n"
            f"Дата: {event[4]}\n"
        )


if __name__ == "__main__":
    asyncio.run(main())
