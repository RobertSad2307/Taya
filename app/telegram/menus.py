"""
Система Inline Keyboard меню для Таи.

Многоуровневая навигация:
- Главное меню: категории
- Подкатегории: конкретные действия
- Callback queries: обработка нажатий

Использует aiogram FSM для состояния меню.
"""
from __future__ import annotations

from aiogram import Router, F
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from aiogram.filters import Command

from app.core.config import ADMIN_ID
from app.core.logger import logger

import app.telegram.handlers as _handlers

router = Router()


def _set_input_mode(mode: str, prompt: str) -> None:
    """Устанавливает режим ожидания ввода и редактирует сообщение-меню."""
    _handlers._pending_input_mode = mode


# --- Главное меню ---
def get_main_menu() -> InlineKeyboardMarkup:
    """Главное меню с категориями."""
    keyboard = [
        [
            InlineKeyboardButton(text="📝 Задачи", callback_data="menu:tasks"),
            InlineKeyboardButton(text="📁 Проекты", callback_data="menu:projects"),
        ],
        [
            InlineKeyboardButton(text="📅 События", callback_data="menu:events"),
            InlineKeyboardButton(text="🎓 Расписание", callback_data="menu:schedule"),
        ],
        [
            InlineKeyboardButton(text="🧠 Память", callback_data="menu:memory"),
            InlineKeyboardButton(text="📊 Статистика", callback_data="menu:stats"),
        ],
        [
            InlineKeyboardButton(text="⚙️ Диагностика", callback_data="menu:diag"),
        ],
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


# --- Меню задач ---
def get_tasks_menu() -> InlineKeyboardMarkup:
    """Меню задач."""
    keyboard = [
        [InlineKeyboardButton(text="📋 Показать активные", callback_data="tasks:list")],
        [InlineKeyboardButton(text="➕ Добавить задачу", callback_data="tasks:add_prompt")],
        [InlineKeyboardButton(text="✅ Завершить задачу", callback_data="tasks:done_prompt")],
        [InlineKeyboardButton(text="🗑 Удалить задачу", callback_data="tasks:delete_prompt")],
        [InlineKeyboardButton(text="💥 Удалить ВСЕ задачи", callback_data="tasks:delete_all")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="menu:main")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


# --- Меню проектов ---
def get_projects_menu() -> InlineKeyboardMarkup:
    """Меню проектов."""
    keyboard = [
        [InlineKeyboardButton(text="📋 Показать активные", callback_data="projects:list")],
        [InlineKeyboardButton(text="➕ Добавить проект", callback_data="projects:add_prompt")],
        [InlineKeyboardButton(text="🗑 Удалить проект", callback_data="projects:delete_prompt")],
        [InlineKeyboardButton(text="💥 Удалить ВСЕ проекты", callback_data="projects:delete_all")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="menu:main")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


# --- Меню событий ---
def get_events_menu() -> InlineKeyboardMarkup:
    """Меню событий."""
    keyboard = [
        [InlineKeyboardButton(text="📋 Ближайшие события", callback_data="events:list")],
        [InlineKeyboardButton(text="➕ Добавить событие", callback_data="events:add_prompt")],
        [InlineKeyboardButton(text="🔁 Повторяющиеся", callback_data="events:recurring")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="menu:main")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


# --- Меню памяти ---
def get_memory_menu() -> InlineKeyboardMarkup:
    """Меню памяти."""
    keyboard = [
        [InlineKeyboardButton(text="🔍 Поиск", callback_data="memory:search_prompt")],
        [InlineKeyboardButton(text="🏷 Теги", callback_data="memory:tags")],
        [InlineKeyboardButton(text="🧠 Запомнить факт", callback_data="memory:remember_prompt")],
        [InlineKeyboardButton(text="🗑 Забыть (по ID)", callback_data="memory:forget_prompt")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="menu:main")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


# --- Меню статистики ---
def get_stats_menu() -> InlineKeyboardMarkup:
    """Меню статистики."""
    keyboard = [
        [InlineKeyboardButton(text="📊 Статистика БД", callback_data="stats:db")],
        [InlineKeyboardButton(text="📋 Сводка", callback_data="stats:summary")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="menu:main")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


# --- Меню диагностики ---
def get_diag_menu() -> InlineKeyboardMarkup:
    """Меню диагностики."""
    keyboard = [
        [InlineKeyboardButton(text="🏓 Ping", callback_data="diag:ping")],
        [InlineKeyboardButton(text="📊 Статус бота", callback_data="diag:status")],
        [InlineKeyboardButton(text="💾 Бэкап БД", callback_data="diag:backup")],
        [InlineKeyboardButton(text="📦 Экспорт", callback_data="diag:export")],
        [InlineKeyboardButton(text="📥 Импорт", callback_data="diag:import_prompt")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="menu:main")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


# --- Меню расписания ---
def get_schedule_menu() -> InlineKeyboardMarkup:
    """Меню расписания занятий."""
    keyboard = [
        [InlineKeyboardButton(text="📅 Сегодня", callback_data="schedule:today")],
        [InlineKeyboardButton(text="📋 Всё расписание", callback_data="schedule:all")],
        [InlineKeyboardButton(text="➕ Добавить занятие", callback_data="schedule:add_prompt")],
        [InlineKeyboardButton(text="🗑 Очистить расписание", callback_data="schedule:clear")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="menu:main")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


# --- Обработчик главного меню ---
@router.callback_query(F.data == "menu:main")
async def handle_main_menu(callback: CallbackQuery) -> None:
    """Показывает главное меню."""
    await callback.message.edit_text(
        "🤖 главное меню Таи:",
        reply_markup=get_main_menu(),
    )
    await callback.answer()


# --- Обработчик /menu команды ---
@router.message(Command("menu"))
async def handle_menu_command(message: Message) -> None:
    """Команда /menu — показывает главное меню."""
    if message.from_user.id != ADMIN_ID:
        return
    await message.answer(
        "🤖 главное меню Таи:",
        reply_markup=get_main_menu(),
    )


# --- Обработчик нажатий на категории ---
@router.callback_query(F.data.startswith("menu:"))
async def handle_menu_category(callback: CallbackQuery) -> None:
    """Обрабатывает нажатия на категории главного меню."""
    category = callback.data.split(":")[1]

    if category == "tasks":
        await callback.message.edit_text(
            "📝 Меню задач:",
            reply_markup=get_tasks_menu(),
        )
    elif category == "projects":
        await callback.message.edit_text(
            "📁 Меню проектов:",
            reply_markup=get_projects_menu(),
        )
    elif category == "events":
        await callback.message.edit_text(
            "📅 Меню событий:",
            reply_markup=get_events_menu(),
        )
    elif category == "memory":
        await callback.message.edit_text(
            "🧠 Меню памяти:",
            reply_markup=get_memory_menu(),
        )
    elif category == "stats":
        await callback.message.edit_text(
            "📊 Меню статистики:",
            reply_markup=get_stats_menu(),
        )
    elif category == "diag":
        await callback.message.edit_text(
            "⚙️ Меню диагностики:",
            reply_markup=get_diag_menu(),
        )
    elif category == "schedule":
        await callback.message.edit_text(
            "🎓 <b>Расписание занятий</b>",
            reply_markup=get_schedule_menu(),
            parse_mode="HTML"
        )

    await callback.answer()


# --- Обработчики действий для задач ---
@router.callback_query(F.data == "tasks:list")
async def handle_tasks_list(callback: CallbackQuery) -> None:
    """Показать активные задачи."""
    from app.telegram.handlers import handle_tasks_command
    await handle_tasks_command(callback.message)
    await callback.answer()


@router.callback_query(F.data == "tasks:add_prompt")
async def handle_tasks_add_prompt(callback: CallbackQuery) -> None:
    """Запрос на добавление задачи."""
    _set_input_mode("add_task", None)
    await callback.message.edit_text(
        "✏️ Отправь мне название задачи следующим сообщением.\n\n(или /cancel — отмена)",
        reply_markup=None,
    )
    await callback.answer()


@router.callback_query(F.data == "tasks:done_prompt")
async def handle_tasks_done_prompt(callback: CallbackQuery) -> None:
    """Запрос на завершение задачи."""
    _set_input_mode("done_task", None)
    await callback.message.edit_text(
        "✅ Отправь мне ID задачи, которую нужно завершить.\n\n(или /cancel — отмена)",
        reply_markup=None,
    )
    await callback.answer()


# --- Обработчики действий для проектов ---
@router.callback_query(F.data == "projects:list")
async def handle_projects_list(callback: CallbackQuery) -> None:
    """Показать активные проекты."""
    from app.telegram.handlers import handle_projects_command
    await handle_projects_command(callback.message)
    await callback.answer()


@router.callback_query(F.data == "projects:add_prompt")
async def handle_projects_add_prompt(callback: CallbackQuery) -> None:
    """Запрос на добавление проекта."""
    _set_input_mode("add_task", None)  # через общий режим создания записи
    await callback.message.edit_text(
        "📁 Функция добавления проектов через кнопки будет доступна позже.\n"
        "Сейчас используй команду для управления проектами.",
        reply_markup=None,
    )
    await callback.answer()


# --- Обработчики действий для событий ---
@router.callback_query(F.data == "events:list")
async def handle_events_list(callback: CallbackQuery) -> None:
    """Показать ближайшие события."""
    from app.telegram.handlers import handle_events_command
    await handle_events_command(callback.message)
    await callback.answer()


@router.callback_query(F.data == "events:add_prompt")
async def handle_events_add_prompt(callback: CallbackQuery) -> None:
    """Запрос на добавление события."""
    _set_input_mode("repeat_event", None)
    await callback.message.edit_text(
        "📅 Отправь мне название повторяющегося события.\n\n(например: Еженедельная встреча по понедельникам)",
        reply_markup=None,
    )
    await callback.answer()


@router.callback_query(F.data == "events:recurring")
async def handle_events_recurring(callback: CallbackQuery) -> None:
    """Показать повторяющиеся события."""
    from app.telegram.handlers import handle_recurring_command
    await handle_recurring_command(callback.message)
    await callback.answer()


# --- Обработчики действий для памяти ---
@router.callback_query(F.data == "memory:search_prompt")
async def handle_memory_search_prompt(callback: CallbackQuery) -> None:
    """Запрос на поиск в памяти."""
    _set_input_mode("search", None)
    await callback.message.edit_text(
        "🔍 Отправь мне поисковый запрос следующим сообщением.\n\n(или /cancel — отмена)",
        reply_markup=None,
    )
    await callback.answer()


@router.callback_query(F.data == "memory:tags")
async def handle_memory_tags(callback: CallbackQuery) -> None:
    """Показать список тегов."""
    from app.telegram.handlers import handle_tags_command
    await handle_tags_command(callback.message)
    await callback.answer()


@router.callback_query(F.data == "memory:remember_prompt")
async def handle_memory_remember_prompt(callback: CallbackQuery) -> None:
    """Запрос на запоминание факта."""
    _set_input_mode("remember", None)
    await callback.message.edit_text(
        "🧠 Отправь мне факт, который нужно запомнить, следующим сообщением.\n\n(или /cancel — отмена)",
        reply_markup=None,
    )
    await callback.answer()


@router.callback_query(F.data == "memory:forget_prompt")
async def handle_memory_forget_prompt(callback: CallbackQuery) -> None:
    """Запрос на удаление воспоминания."""
    _set_input_mode("forget", None)
    await callback.message.edit_text(
        "🗑 Отправь мне ID воспоминания, которое нужно удалить.\n\n(или /cancel — отмена)",
        reply_markup=None,
    )
    await callback.answer()


# --- Обработчики действий для статистики ---
@router.callback_query(F.data == "stats:db")
async def handle_stats_db(callback: CallbackQuery) -> None:
    """Показать статистику БД."""
    from app.telegram.handlers import handle_stats_command
    await handle_stats_command(callback.message)
    await callback.answer()


@router.callback_query(F.data == "stats:summary")
async def handle_stats_summary(callback: CallbackQuery) -> None:
    """Показать сводку."""
    from app.telegram.handlers import handle_summary_command
    await handle_summary_command(callback.message)
    await callback.answer()


# --- Обработчики действий для диагностики ---
@router.callback_query(F.data == "diag:ping")
async def handle_diag_ping(callback: CallbackQuery) -> None:
    """Быстрая проверка бота."""
    await callback.message.answer("🏓 Pong!")
    await callback.answer()


@router.callback_query(F.data == "diag:status")
async def handle_diag_status(callback: CallbackQuery) -> None:
    """Показать статус бота."""
    from app.telegram.handlers import handle_status_command
    await handle_status_command(callback.message)
    await callback.answer()


@router.callback_query(F.data == "diag:backup")
async def handle_diag_backup(callback: CallbackQuery) -> None:
    """Бэкап БД."""
    from app.telegram.handlers import handle_backup_command
    await handle_backup_command(callback.message)
    await callback.answer()


@router.callback_query(F.data == "diag:export")
async def handle_diag_export(callback: CallbackQuery) -> None:
    """Экспорт данных."""
    from app.telegram.handlers import handle_export_command
    await handle_export_command(callback.message)
    await callback.answer()


@router.callback_query(F.data == "diag:import_prompt")
async def handle_diag_import_prompt(callback: CallbackQuery) -> None:
    """Запрос на импорт."""
    _set_input_mode("import", None)
    await callback.message.edit_text(
        "📥 Отправь мне JSON-файл экспорта следующим сообщением.",
        reply_markup=None,
    )
    await callback.answer()


# --- Удаление задач ---
@router.callback_query(F.data == "tasks:delete_prompt")
async def handle_tasks_delete_prompt(callback: CallbackQuery) -> None:
    """Запрос на удаление задачи по ID."""
    _set_input_mode("delete_task", None)
    await callback.message.edit_text(
        "🗑 Отправь мне ID задачи, которую нужно удалить.\n\n(или /cancel — отмена)",
        reply_markup=None,
    )
    await callback.answer()


@router.callback_query(F.data == "tasks:delete_all")
async def handle_tasks_delete_all(callback: CallbackQuery) -> None:
    """Удалить все задачи."""
    from app.telegram.handlers import handle_delete_all_tasks_command
    await handle_delete_all_tasks_command(callback.message)
    await callback.answer()


# --- Удаление проектов ---
@router.callback_query(F.data == "projects:delete_prompt")
async def handle_projects_delete_prompt(callback: CallbackQuery) -> None:
    """Запрос на удаление проекта по ID."""
    _set_input_mode("delete_project", None)
    await callback.message.edit_text(
        "🗑 Отправь мне ID проекта, который нужно удалить.\n\n(или /cancel — отмена)",
        reply_markup=None,
    )
    await callback.answer()


@router.callback_query(F.data == "projects:delete_all")
async def handle_projects_delete_all(callback: CallbackQuery) -> None:
    """Удалить все проекты."""
    from app.telegram.handlers import handle_delete_all_projects_command
    await handle_delete_all_projects_command(callback.message)
    await callback.answer()


# --- Расписание занятий ---
@router.callback_query(F.data == "schedule:today")
async def handle_schedule_today(callback: CallbackQuery) -> None:
    """Показать расписание на сегодня."""
    from app.telegram.handlers import handle_schedule_command
    # Создаём фиктивное сообщение с командой /schedule сегодня
    from aiogram.types import Message
    fake_message = Message(
        message_id=callback.message.message_id,
        date=callback.message.date,
        chat=callback.message.chat,
        from_user=callback.message.from_user,
        text="/schedule сегодня"
    )
    await handle_schedule_command(fake_message)
    await callback.answer()


@router.callback_query(F.data == "schedule:all")
async def handle_schedule_all(callback: CallbackQuery) -> None:
    """Показать всё расписание."""
    from app.telegram.handlers import handle_schedule_command
    from aiogram.types import Message
    fake_message = Message(
        message_id=callback.message.message_id,
        date=callback.message.date,
        chat=callback.message.chat,
        from_user=callback.message.from_user,
        text="/schedule"
    )
    await handle_schedule_command(fake_message)
    await callback.answer()


@router.callback_query(F.data == "schedule:add_prompt")
async def handle_schedule_add_prompt(callback: CallbackQuery) -> None:
    """Запускает пошаговый визард добавления занятия (шаг 1: выбор дня)."""
    _handlers._start_schedule_wizard()
    await callback.message.edit_text(
        "📅 <b>Добавление занятия — шаг 1/5</b>\n\n"
        "Выбери день недели:",
        parse_mode="HTML",
        reply_markup=_get_wizard_day_keyboard(),
    )
    await callback.answer()


def _get_wizard_day_keyboard() -> InlineKeyboardMarkup:
    """Кнопки выбора дня недели (Пн–Сб) для визарда расписания."""
    days = [("Пн", 1), ("Вт", 2), ("Ср", 3), ("Чт", 4), ("Пт", 5), ("Сб", 6)]
    # По 3 кнопки в ряд: две строки
    keyboard = [
        [InlineKeyboardButton(text=days[i][0], callback_data=f"schedule:wiz_day:{days[i][1]}")
         for i in range(j, j + 3)]
        for j in (0, 3)
    ]
    keyboard.append([
        InlineKeyboardButton(text="❌ Отмена", callback_data="schedule:wiz_cancel")
    ])
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def _get_wizard_time_keyboard() -> InlineKeyboardMarkup:
    """Кнопки выбора времени (08:00–13:00, шаг 1 час) для визарда.

    callback_data содержит только индекс слота (wiz_time:0..5),
    без двоеточий в данных — иначе split(':') ломает разбор.
    """
    slots = _handlers.WIZARD_TIME_SLOTS
    keyboard = [
        [InlineKeyboardButton(text=t, callback_data=f"schedule:wiz_time:{i}")
         for i, t in enumerate(slots[j:j + 3], start=j)]
        for j in range(0, len(slots), 3)
    ]
    keyboard.append([
        InlineKeyboardButton(text="❌ Отмена", callback_data="schedule:wiz_cancel")
    ])
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


@router.callback_query(F.data.startswith("schedule:wiz_day:"))
async def handle_wizard_day(callback: CallbackQuery) -> None:
    """Визард расписания, шаг 1: выбран день — показываем выбор времени."""
    if _handlers._schedule_wizard is None:
        await callback.answer("⚠️ Визард не активен. Начни заново.", show_alert=False)
        return
    try:
        day = int(callback.data.split(":")[2])
    except (ValueError, IndexError):
        await callback.answer("❌ Неверный день")
        return
    if not 1 <= day <= 6:
        await callback.answer("❌ Неверный день")
        return

    from app.database.schedule import DAYS_RU
    _handlers._schedule_wizard["day"] = day
    _handlers._schedule_wizard["step"] = 2
    await callback.message.edit_text(
        f"📅 <b>Добавление занятия — шаг 2/5</b>\n"
        f"День: <b>{DAYS_RU[day]}</b>\n\n"
        f"🕐 Выбери время начала:",
        parse_mode="HTML",
        reply_markup=_get_wizard_time_keyboard(),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("schedule:wiz_time:"))
async def handle_wizard_time(callback: CallbackQuery) -> None:
    """Визард расписания, шаг 2: выбрано время — просим название предмета."""
    if _handlers._schedule_wizard is None:
        await callback.answer("⚠️ Визард не активен. Начни заново.", show_alert=False)
        return
    # В callback_data — индекс слота, время берём из WIZARD_TIME_SLOTS
    try:
        slot_idx = int(callback.data.split(":")[2])
        time_str = _handlers.WIZARD_TIME_SLOTS[slot_idx]
    except (ValueError, IndexError):
        await callback.answer("❌ Неверное время")
        return
    if time_str not in _handlers.WIZARD_TIME_SLOTS:
        await callback.answer("❌ Неверное время")
        return

    from app.database.schedule import DAYS_RU
    day = _handlers._schedule_wizard.get("day")
    _handlers._schedule_wizard["time"] = time_str
    _handlers._schedule_wizard["step"] = 3
    await callback.message.edit_text(
        f"🕐 <b>Добавление занятия — шаг 3/5</b>\n"
        f"{DAYS_RU[day]} • {time_str}\n\n"
        f"📚 Отправь название предмета следующим сообщением.\n"
        f"(или /cancel — отмена)",
        parse_mode="HTML",
        reply_markup=None,
    )
    await callback.answer()


@router.callback_query(F.data == "schedule:wiz_cancel")
async def handle_wizard_cancel(callback: CallbackQuery) -> None:
    """Отмена визарда расписания."""
    _handlers._reset_schedule_wizard()
    await callback.message.edit_text("❌ Добавление занятия отменено.")
    await callback.answer()


@router.callback_query(F.data == "schedule:clear")
async def handle_schedule_clear(callback: CallbackQuery) -> None:
    """Очистить всё расписание."""
    from app.database.schedule import clear_schedule
    count = await clear_schedule()
    if count > 0:
        await callback.message.answer(f"🗑 Расписание очищено. Удалено занятий: <b>{count}</b>", parse_mode="HTML")
    else:
        await callback.message.answer("🤷 Расписание и так пусто.")
    await callback.answer()