
from app.services.information_extractor import remove_duplicate_events


def test_duplicate_is_removed():
    data = {
        "tasks": [
            {"title": "Позаниматься математикой"}
        ],
        "events": [
            {"title": "Занятие по математике"},
            {"title": "Встреча с преподавателем"}
        ]
    }

    result = remove_duplicate_events(data)

    assert len(result["events"]) == 1
    assert result["events"][0]["title"] == "Встреча с преподавателем"

    print("ТЕСТ 1 ПРОЙДЕН: дубликат удалён.")


def test_unrelated_event_remains():
    data = {
        "tasks": [
            {"title": "Купить продукты"}
        ],
        "events": [
            {"title": "Экзамен по физике"}
        ]
    }

    result = remove_duplicate_events(data)

    assert len(result["events"]) == 1

    print("ТЕСТ 2 ПРОЙДЕН: отдельное событие сохранено.")


if __name__ == "__main__":
    test_duplicate_is_removed()
    test_unrelated_event_remains()

    print("\nВсе тесты успешно пройдены!")
