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

router = Router()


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
            InlineKeyboardButton(text="🧠 Память", callback_data="menu:memory"),
        ],
        [
            InlineKeyboardButton(text="📊 Статистика", callback_data="menu:stats"),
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
        [InlineKeyboardButton(text="🔙 Назад", callback_data="menu:main")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


# --- Меню проектов ---
def get_projects_menu() -> InlineKeyboardMarkup:
    """Меню проектов."""
    keyboard = [
        [InlineKeyboardButton(text="📋 Показать активные", callback_data="projects:list")],
        [InlineKeyboardButton(text="➕ Добавить проект", callback_data="projects:add_prompt")],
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

    await callback.answer()


# --- Заглушки для действий (потом интегрируем с реальными хендлерами) ---
@router.callback_query(F.data == "tasks:list")
async def handle_tasks_list(callback: CallbackQuery) -> None:
    """Показать активные задачи."""
    from app.telegram.handlers import handle_tasks_command

    # Создаём фиктивное сообщение для вызова хендлера
    # В реальном aiogram это нужно делать через state machine
    await callback.message.edit_text("📝 Загружаю задачи...", reply_markup=None)
    # TODO: интегрировать с реальным хендлером задач
    await callback.answer("Задачи загружены")


@router.callback_query(F.data == "tasks:add_prompt")
async def handle_tasks_add_prompt(callback: CallbackQuery) -> None:
    """Запрос на добавление задачи."""
    await callback.message.edit_text(
        "✏️ Отправь мне название задачи следующим сообщением.",
        reply_markup=None,
    )
    # TODO: установить состояние FSM для ожидания задачи
    await callback.answer()


# ... остальные обработчики будут добавлены при интеграции ...