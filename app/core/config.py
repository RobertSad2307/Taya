"""
Централизованная конфигурация Таи через pydantic-settings.

Все настройки читаются из .env в корне проекта.
Валидация типов и значений происходит один раз при импорте:
если конфиг неверный — бот не стартанёт с внятной ошибкой.
"""
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]

load_dotenv(BASE_DIR / ".env")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Telegram ---
    bot_token: str = Field(alias="BOT_TOKEN")
    admin_id: int = Field(alias="ADMIN_ID")

    # --- LLM-провайдер (OpenAI-совместимый API) ---
    llm_base_url: str = Field("http://localhost:1235/v1", alias="LLM_BASE_URL")
    llm_api_key: str = Field("lm-studio", alias="LLM_API_KEY")
    llm_model_name: str = Field("qwen/qwen3.5-9b", alias="LLM_MODEL_NAME")
    llm_timeout: float = Field(120.0, alias="LLM_TIMEOUT")
    llm_temperature: float = Field(0.7, alias="LLM_TEMPERATURE")
    llm_max_tokens: int = Field(1000, alias="LLM_MAX_TOKENS")

    # Префикс, отключающий размышление модели (Qwen и подобные).
    # Пустая строка — не добавлять префикс.
    no_think_prefix: str = Field("/no_think", alias="NO_THINK_PREFIX")

    # --- Таймзона (IANA) ---
    timezone: str = Field("Asia/Yekaterinburg", alias="TIMEZONE")

    # --- Память ---
    memory_dedup_threshold: float = Field(0.96, alias="MEMORY_DEDUP_THRESHOLD")

    # --- Scheduler ---
    scheduler_check_interval: int = Field(60, alias="SCHEDULER_CHECK_INTERVAL")
    scheduler_remind_before_minutes: int = Field(15, alias="SCHEDULER_REMIND_BEFORE_MINUTES")

    # --- Healthcheck ---
    healthcheck_port: int = Field(8080, alias="HEALTHCHECK_PORT")

    # --- Логирование ---
    log_json: bool = Field(False, alias="LOG_JSON")

    @field_validator("llm_temperature")
    @classmethod
    def _check_temperature(cls, value: float) -> float:
        if not 0.0 <= value <= 2.0:
            raise ValueError("LLM_TEMPERATURE должна быть в диапазоне 0..2")
        return value

    @field_validator("memory_dedup_threshold")
    @classmethod
    def _check_threshold(cls, value: float) -> float:
        if not 0.0 <= value <= 1.0:
            raise ValueError("MEMORY_DEDUP_THRESHOLD должна быть в диапазоне 0..1")
        return value

    @field_validator("llm_max_tokens")
    @classmethod
    def _check_max_tokens(cls, value: int) -> int:
        if value < 1:
            raise ValueError("LLM_MAX_TOKENS должна быть больше нуля")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]


settings = get_settings()

# --- Обратная совместимость: старые имена констант ---
# Пока весь код переведён на settings.X, эти алиасы
# гарантируют, что существующие импорты не сломаются.

BOT_TOKEN = settings.bot_token
ADMIN_ID = settings.admin_id

LLM_BASE_URL = settings.llm_base_url
LLM_API_KEY = settings.llm_api_key
LLM_MODEL_NAME = settings.llm_model_name
LLM_TIMEOUT = settings.llm_timeout
LLM_TEMPERATURE = settings.llm_temperature
LLM_MAX_TOKENS = settings.llm_max_tokens
NO_THINK_PREFIX = settings.no_think_prefix

TIMEZONE = settings.timezone
MEMORY_DEDUP_THRESHOLD = settings.memory_dedup_threshold