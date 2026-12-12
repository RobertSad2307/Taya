
import asyncio

from app.services.llm_client import ask_llm


async def main():
    print("Обращаюсь к Qwen...")

    answer = await ask_llm(
        "Представься и расскажи, чем ты можешь помогать своему владельцу."
    )

    print("\nОтвет Таи:")
    print(answer)


if __name__ == "__main__":
    asyncio.run(main())
