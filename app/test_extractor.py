
import asyncio
import json

from app.services.information_extractor import extract_information


async def main():
    test_message = """
    Завтра в 10 утра у меня математика.
    Нужно сдать три задания по математике.
    Ещё надо купить новую тетрадь.
    В пятницу встреча с преподавателем.
    Я предпочитаю заниматься сложными задачами утром.
    """

    print("Отправляю сообщение Тае на анализ...\n")

    result = await extract_information(test_message)

    if result is None:
        print("Не удалось извлечь информацию.")
        return

    print("Результат анализа:\n")
    print(json.dumps(result, ensure_ascii=False, indent=4))


if __name__ == "__main__":
    asyncio.run(main())
