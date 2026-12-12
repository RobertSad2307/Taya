
import asyncio
import json

from app.services.information_extractor import extract_information


TEST_MESSAGES = [
    "Мне нравится заниматься математикой.",

    "Завтра хочу позаниматься математикой.",

    "Завтра в 10 утра у меня занятие по математике.",

    "Когда-нибудь хочу купить новую машину.",

    "Мне нужно сдать три задания по математике до понедельника.",

    "Сегодня я купил новую тетрадь.",

    "В пятницу встреча с преподавателем.",

    "Привет, как дела?"
]


async def main():
    for index, message in enumerate(TEST_MESSAGES, start=1):

        print("\n" + "=" * 60)
        print(f"ТЕСТ №{index}")
        print(f"СООБЩЕНИЕ: {message}")

        result = await extract_information(message)

        if result is None:
            print("ОШИБКА: модель не вернула корректный JSON.")
            continue

        print("\nРЕЗУЛЬТАТ:")
        print(json.dumps(
            result,
            ensure_ascii=False,
            indent=4
        ))


if __name__ == "__main__":
    asyncio.run(main())
