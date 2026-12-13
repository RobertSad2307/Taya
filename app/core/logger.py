"""Настройка логирования Таи."""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from logging.handlers import RotatingFileHandler

BASE_DIR = Path(__file__).resolve().parents[2]
LOG_DIR = BASE_DIR / "logs"

LOG_DIR.mkdir(parents=True, exist_ok=True)

LOG_FILE = LOG_DIR / "taya.log"


class JsonFormatter(logging.Formatter):
    """Форматирует логи в JSON для структурированного анализа."""

    def format(self, record: logging.LogRecord) -> str:
        log_data = {
            "timestamp": self.formatTime(record),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info and record.exc_info[0]:
            log_data["exception"] = self.formatException(record.exc_info)
        return json.dumps(log_data, ensure_ascii=False)


def setup_logger() -> logging.Logger:
    logger = logging.getLogger("taya")

    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)

    # Определяем формат из ENV
    use_json = os.environ.get("LOG_JSON", "").lower() in ("1", "true", "yes")

    if use_json:
        formatter: logging.Formatter = JsonFormatter()
    else:
        formatter = logging.Formatter(
            "%(asctime)s | %(levelname)s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )

    # Вывод в консоль
    console = logging.StreamHandler()
    console.setFormatter(formatter)

    # Запись в файл с ограничением размера
    file_handler = RotatingFileHandler(
        LOG_FILE,
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )

    file_handler.setFormatter(formatter)

    logger.addHandler(console)
    logger.addHandler(file_handler)

    return logger


logger = setup_logger()