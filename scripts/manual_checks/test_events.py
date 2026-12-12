
import asyncio

from app.database.events import create_event, get_events


async def main():
    print("Создаю тестовое событие...")

    event_id = await create_event(
        title="Математика",
        description="Занятие по математике",
        start_at="2026-11-28 10:00",
        location="Университет"
    )

    print(f"Событие сохранено. ID: {event_id}")

    print("\nПолучаю список событий...")

    events = await get_events()

    for event in events:
        print(event)


if __name__ == "__main__":
    asyncio.run(main())
