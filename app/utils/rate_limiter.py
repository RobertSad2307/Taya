"""
Rate limiter для LLM-вызовов.

Защищает от слишком частых запросов к модели:
- минимальный интервал между вызовами
- максимум вызовов в секунду
- exponential backoff при ошибках
"""
from __future__ import annotations

import asyncio
import time
from typing import Any, Callable, Coroutine, TypeVar

T = TypeVar("T")


class RateLimiter:
    """
    Ограничивает частоту асинхронных вызовов.

    Parameters
    ----------
    min_interval : float
        Минимальный интервал между вызовами (секунды).
    max_per_minute : int
        Максимум вызовов в минуту (0 = без ограничения).
    backoff_base : float
        Множитель для exponential backoff при ошибках.
    max_backoff : float
        Максимальная пауза при backoff.
    """

    def __init__(
        self,
        min_interval: float = 0.5,
        max_per_minute: int = 0,
        backoff_base: float = 2.0,
        max_backoff: float = 30.0,
    ) -> None:
        self._min_interval = min_interval
        self._max_per_minute = max_per_minute
        self._backoff_base = backoff_base
        self._max_backoff = max_backoff

        self._last_call: float = 0.0
        self._call_times: list[float] = []
        self._lock = asyncio.Lock()
        self._consecutive_errors: int = 0

    async def acquire(self) -> None:
        """Ожидает, пока можно сделать следующий вызов."""
        async with self._lock:
            now = time.monotonic()

            # Минимальный интервал
            if self._last_call > 0:
                wait = self._min_interval - (now - self._last_call)
                if wait > 0:
                    await asyncio.sleep(wait)

            # Ограничение в минуту
            if self._max_per_minute > 0:
                cutoff = time.monotonic() - 60.0
                self._call_times = [t for t in self._call_times if t > cutoff]
                if len(self._call_times) >= self._max_per_minute:
                    # Ждём пока самый старый вызов выйдет за окно
                    sleep_time = self._call_times[0] - cutoff + 0.1
                    if sleep_time > 0:
                        await asyncio.sleep(sleep_time)

            self._last_call = time.monotonic()
            self._call_times.append(self._last_call)

    def record_success(self) -> None:
        """Сбрасывает счётчик ошибок при успехе."""
        self._consecutive_errors = 0

    def record_error(self) -> float:
        """
        Фиксирует ошибку. Возвращает время backoff
        которое стоит подождать перед следующей попыткой.
        """
        self._consecutive_errors += 1
        backoff = min(
            self._backoff_base ** self._consecutive_errors,
            self._max_backoff,
        )
        return backoff

    async def wait_if_backing_off(self) -> None:
        """Если были ошибки — ждёт appropriate время."""
        if self._consecutive_errors > 0:
            backoff = self.record_error()
            await asyncio.sleep(backoff)

    @property
    def stats(self) -> dict[str, Any]:
        """Диагностика."""
        now = time.monotonic()
        cutoff = now - 60.0
        recent = [t for t in self._call_times if t > cutoff]
        return {
            "calls_last_minute": len(recent),
            "consecutive_errors": self._consecutive_errors,
            "min_interval": self._min_interval,
        }