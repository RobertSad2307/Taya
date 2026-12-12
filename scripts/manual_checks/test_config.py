
from app.core.config import BOT_TOKEN, ADMIN_ID

print("Конфигурация загружена!")
print("Токен найден:", bool(BOT_TOKEN))
print("ID администратора:", ADMIN_ID or "Пока не установлен")
