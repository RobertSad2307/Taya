
import asyncio

from app.services.context_builder import build_context


async def main():
    questions = [
        "Что ты помнишь обо мне?",
        "Чем я предпочитаю заниматься утром?",
        "Какие у меня сейчас проекты?",
        "Какие у меня активные задачи?",
        "Что у меня запланировано?",
    ]

    for question in questions:
        print("\n" + "=" * 65)
        print("ВОПРОС:", question)
        print("=" * 65)

        context = await build_context(question)
        print(context)


if __name__ == "__main__":
    asyncio.run(main())
