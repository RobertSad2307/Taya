"""
Простой in-process event bus (pub/sub).

Позволяет модулям слаженно реагировать на события
без жёсткой связности через импорты.
"""
from __future__ import annotations

import asyncio
from collections import defaultdict
from typing import Any, Callable, Coroutine


class EventBus:
    """
    Асинхронный event bus.

    Подписчики получают события через asyncio.Queue.
    Each subscriber gets events via asyncio.Queue.
    """

    def __init__(self) -> None:
        self._subscribers: dict[str, list[asyncio.Queue]] = defaultdict(list)
        self._lock = asyncio.Lock()

    def subscribe(self, event_type: str) -> asyncio.Queue:
        """Подписывается на событие. Возвращает Queue для чтения."""
        queue: asyncio.Queue = asyncio.Queue()
        self._subscribers[event_type].append(queue)
        return queue

    def unsubscribe(self, event_type: str, queue: asyncio.Queue) -> None:
        """Отписывает очередь от события."""
        try:
            self._subscribers[event_type].remove(queue)
        except ValueError:
            pass

    async def publish(self, event_type: str, data: Any = None) -> int:
        """
        Публикует событие. Возвращает количество подписчиков,
        которым отправлено событие.
        """
        queues = self._subscribers.get(event_type, [])
        count = 0
        for queue in queues:
            try:
                queue.put_nowait(data)
                count += 1
            except asyncio.QueueFull:
                # Подписчик не успевает — пропускаем.
                pass
        return count

    @property
    def subscriber_count(self) -> dict[str, int]:
        """Диагностика: сколько подписчиков на каждое событие."""
        return {k: len(v) for k, v in self._subscribers.items()}


# Глобальный singleton
_bus = EventBus()


def get_event_bus() -> EventBus:
    """Возвращает глобальный event bus."""
    return _bus