
import asyncio
from app.database.memory import save_memory, search_memories


async def main():
    await save_memory(
        content="Это первое тестовое воспоминание Таи.",
        category="test",
        confidence=1.0
    )

    results = await search_memories("первое тестовое")

    print("\nНайденные воспоминания:")

    for memory in results:
        print(memory)


if __name__ == "__main__":
    asyncio.run(main())
