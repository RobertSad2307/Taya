"""
Потокобезопасный LRU-кэш с TTL.

Ограничивает память: максимум _max_size записей,
старые вытесняются по принципу LRU.
"""
from __future__ import annotations

import threading
import time
from collections import OrderedDict
from typing import Any, Generic, TypeVar

K = TypeVar("K")
V = TypeVar("V")


class BoundedTTLCache(Generic[K, V]):
    """
    LRU-кэш с TTL и максимум записей.

    Parameters
    ----------
    max_size : int
        Максимальное количество записей.
    ttl : float
        Время жизни записи в секундах.
    """

    def __init__(self, max_size: int = 256, ttl: float = 120.0) -> None:
        self._max_size = max_size
        self._ttl = ttl
        self._cache: OrderedDict[K, tuple[float, V]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: K) -> V | None:
        """Возвращает значение или None, если запись устарела/отсутствует."""
        with self._lock:
            entry = self._cache.get(key)
            if entry is None:
                return None
            timestamp, value = entry
            if time.monotonic() - timestamp > self._ttl:
                del self._cache[key]
                return None
            # Перемещаем в конец (most recently used)
            self._cache.move_to_end(key)
            return value

    def put(self, key: K, value: V) -> None:
        """Добавляет запись. Вытесняет старые при превышении max_size."""
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
            self._cache[key] = (time.monotonic(), value)
            while len(self._cache) > self._max_size:
                self._cache.popitem(last=False)

    def invalidate(self, key: K) -> None:
        """Удаляет конкретную запись."""
        with self._lock:
            self._cache.pop(key, None)

    def clear(self) -> None:
        """Полностью очищает кэш."""
        with self._lock:
            self._cache.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._cache)

    def __contains__(self, key: K) -> bool:
        return self.get(key) is not None