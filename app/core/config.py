import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parents[2]

load_dotenv(BASE_DIR / ".env")


def _get(key: str, default: str = "") -> str:
    return os.getenv(key, default).strip()


# --- Telegram ---

BOT_TOKEN = _get("BOT_TOKEN")
ADMIN_ID_RAW = _get("ADMIN_ID")

if not BOT_TOKEN:
    raise RuntimeError("Не указан BOT_TOKEN в .env")

if not ADMIN_ID_RAW.isdigit():
    raise RuntimeError("Не указан корректный ADMIN_ID в .env")

ADMIN_ID = int(ADMIN_ID_RAW)

# --- LLM-провайдер ---
# Сейчас это локальный LM Studio (OpenAI-совместимый API).
# Чтобы сменить модель или провайдера, достаточно поменять значения в .env.

LLM_BASE_URL = _get("LLM_BASE_URL", "http://localhost:1235/v1")
LLM_API_KEY = _get("LLM_API_KEY", "lm-studio")
LLM_MODEL_NAME = _get("LLM_MODEL_NAME", "qwen/qwen3.5-9b")
LLM_TIMEOUT = float(_get("LLM_TIMEOUT", "120"))
LLM_TEMPERATURE = float(_get("LLM_TEMPERATURE", "0.7"))
LLM_MAX_TOKENS = int(_get("LLM_MAX_TOKENS", "1000"))

# Префикс, отключающий «размышление» модели (Qwen и подобные).
# Если модель его не поддерживает, поставь NO_THINK_PREFIX= (пусто) в .env.
NO_THINK_PREFIX = _get("NO_THINK_PREFIX", "/no_think")

# --- Таймзона ---

TIMEZONE = _get("TIMEZONE", "Asia/Yekaterinburg")

# --- Память ---

MEMORY_DEDUP_THRESHOLD = float(_get("MEMORY_DEDUP_THRESHOLD", "0.96"))