
import asyncio

from app.services.context_builder import build_context


async def main():
    questions = [
        "Какие у меня сейчас проекты?",
        "Какие у меня задачи?",
        "Что ты помнишь обо мне?",
        "Над чем я сейчас работаю?",
        "Какие задачи входят в проект Проверка памяти Таи?",
    ]

    for question in questions:
        print("\n" + "=" * 60)
        print("ВОПРОС:", question)
        print("=" * 60)

        context = await build_context(question)

        if context:
            print(context)
        else:
            print("КОНТЕКСТ ПУСТОЙ!")


if __name__ == "__main__":
    asyncio.run(main())
