
import asyncio
from app.database.db import init_db


async def main():
    print("Тая запускает систему памяти...")
    await init_db()
    print("Система памяти успешно запущена!")


if __name__ == "__main__":
    asyncio.run(main())
