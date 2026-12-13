# Тая — личный ИИ-ассистент в Telegram

Telegram-бот с долговременной памятью, управлением задачами и проектами,
файловым агентом и локальной языковой моделью (LM Studio / любой
OpenAI-совместимый API).

## Архитектура

```
Сообщение Telegram
        │
        ▼
 telegram/handlers.py ── проверка ADMIN_ID, только приватный чат
        │
        ▼
 services/message_batcher.py ── копит сообщения (батчинг)
        │                       и фиксирует их в SQLite-очереди
        ▼
 services/message_processor.py ── маршрутизация:
        │
        ├─ файловый запрос?  → services/file_manager.py (агент с планом)
        ├─ команда управления? → services/task_project_manager.py
        └─ обычный разговор →  LLM + контекст из памяти
        │
        ▼
 services/information_extractor.py ── фоновое извлечение фактов (JSON)
        │
        ▼
 database/ ── SQLite: memories (FTS5), projects, tasks,
              events, history, message_queue, workspace-контекст
```

### Ключевые решения

- **Конфигурация** — `app/core/config.py` (pydantic-settings).
  Все настройки читаются из `.env`, валидируются при старте.
- **LLM-провайдер** — `app/services/llm_client.py`: интерфейс `LLMProvider`,
  реализация `OpenAICompatProvider`. Смена модели — через `.env`, не через код.
- **Поиск памяти** — FTS5 (полнотекстовый индекс) с откатом на LIKE.
- **Миграции БД** — `app/database/migrations.py`, версионные,
  хранятся в таблице `schema_version`.
- **Интенты** — `app/services/intent_classifier.py`: LLM-классификация
  с кэшем на 120 секунд; при недоступности модели работает fallback
  на фразовые детекторы.
- **Очередь сообщений** — каждый батч пишется в `message_queue`;
  после перезапуска незавершённые сообщения восстанавливаются.

## Установка

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
```

Скопируйте `.env.example` в `.env` и заполните:

```
BOT_TOKEN=токен_бота_от_BotFather
ADMIN_ID=ваш_telegram_id
LLM_BASE_URL=http://localhost:1235/v1
LLM_MODEL_NAME=имя_модели_в_LM_Studio
TIMEZONE=Asia/Yekaterinburg
```

## Запуск

```powershell
.\start_taya.bat
```

или вручную:

```powershell
.\.venv\Scripts\python -m app.main
```

## Тесты

```powershell
.\.venv\Scripts\python -m pytest tests\
```

Тесты используют временные базы SQLite и не трогают боевые данные.

## Структура проекта

```
app/
  core/          конфигурация, логгер
  database/      SQLite-слой: db, migrations, memory, tasks,
                 projects, events, history, queue
  services/      бизнес-логика: LLM-клиент, экстрактор,
                 менеджер задач, файловый агент, интенты,
                 батчер сообщений, парсер дат
  telegram/      хендлеры aiogram
tests/           pytest-тесты
workspace/       рабочая папка файлового агента
data/            SQLite-база (в git не попадает)
logs/            логи (в git не попадают)
```

## Безопасность

- Бот принимает сообщения **только** от `ADMIN_ID` и только в личке.
- Файловый агент работает **только** внутри `workspace/`,
  проверяет пути на выход за пределы, запрещает symlink/junction,
  destructive-операции (удаление, перенос) требуют подтверждения.
- `.env`, база и логи исключены из git (`.gitignore`).

## CI

GitHub Actions (`.github/workflows/tests.yml`) запускает pytest
при каждом push в main. Python 3.14, windows-latest.

## Покрытие тестами

139 тестов покрывают:
- память (сохранение, дедупликация, FTS-поиск)
- парсер русских дат
- классификатор интентов
- CRUD проектов и задач
- очередь сообщений и история
- парсер JSON из ответов модели
- валидация данных
- контекст и рабочее пространство
- файловый агент (пути, маршрутизация)
- utility-модули (cache, event bus, rate limiter, metrics)
- scheduler (напоминания)
- healthcheck HTTP-сервер
- importer (валидация экспорта)

## Команды бота

- `/status` — диагностика: uptime, счётчик сообщений, кэш интентов,
  статус LLM, метрики, количество воспоминаний
- `/help` — справка о возможностях
- `/tasks` — список активных задач
- `/projects` — список активных проектов
- `/events` — ближайшие события
- `/add <название>` — быстрое добавление задачи
- `/done <id>` — завершить задачу
- `/search <запрос>` — полнотекстовый поиск в воспоминаниях
- `/forget <id>` — мягко отключить воспоминание
- `/stats` — статистика по базе данных
- `/export` — выгрузка всех данных в JSON-файл
- `/import` — восстановление из файла экспорта

## Scheduler

Автоматически проверяет задачи и события каждые 60 секунд:
- напоминания о событиях за 15 минут
- задачи с дедлайном в ближайшие 2 часа
- просроченные задачи

## Utility-модули

- `app/utils/cache.py` — LRU-кэш с TTL (потокобезопасный)
- `app/utils/event_bus.py` — in-process pub/sub
- `app/utils/rate_limiter.py` — ограничение частоты вызовов
- `app/utils/metrics.py` — счётчики LLM-вызовов и задержек
- `app/utils/tg_safe.py` — safe_send_message с retry при 429
- `app/utils/healthcheck.py` — HTTP healthcheck сервер (:8080)
- `app/services/importer.py` — импорт данных из JSON-экспорта

## Ручные скрипты

`scripts/manual_checks/` — скрипты для интерактивной проверки
компонентов (требуют запущенную БД и модель).