
import asyncio

from app.services.message_processor import (
    retrieve_memories,
    build_memory_context,
)


async def main():
    test_messages = [
        "Что ты помнишь обо мне?",
        "Чем я предпочитаю заниматься утром?",
        "Что ты знаешь о моих увлечениях?",
        "Какие у меня сейчас проекты?",
    ]

    for message in test_messages:
        print("\n" + "=" * 60)
        print("ЗАПРОС:", message)

        memories = await retrieve_memories(message)

        print("НАЙДЕНО ВОСПОМИНАНИЙ:", len(memories))
        print(build_memory_context(memories))


if __name__ == "__main__":
    asyncio.run(main())
