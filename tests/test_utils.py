"""Тесты для utility модулей: cache, event_bus, rate_limiter."""
import asyncio
import time

import pytest

from app.utils.cache import BoundedTTLCache
from app.utils.event_bus import EventBus, get_event_bus
from app.utils.rate_limiter import RateLimiter


class TestBoundedTTLCache:
    """Тесты для LRU-кэша с TTL."""

    def test_put_and_get(self):
        cache: BoundedTTLCache[str, str] = BoundedTTLCache(max_size=10, ttl=60.0)
        cache.put("key1", "value1")
        assert cache.get("key1") == "value1"

    def test_miss_returns_none(self):
        cache: BoundedTTLCache[str, str] = BoundedTTLCache(max_size=10, ttl=60.0)
        assert cache.get("nonexistent") is None

    def test_ttl_expiration(self):
        cache: BoundedTTLCache[str, str] = BoundedTTLCache(max_size=10, ttl=0.1)
        cache.put("key", "value")
        assert cache.get("key") == "value"
        time.sleep(0.15)
        assert cache.get("key") is None

    def test_max_size_eviction(self):
        cache: BoundedTTLCache[str, str] = BoundedTTLCache(max_size=3, ttl=60.0)
        cache.put("a", "1")
        cache.put("b", "2")
        cache.put("c", "3")
        cache.put("d", "4")  # вытеснит "a"
        assert cache.get("a") is None
        assert cache.get("b") == "2"
        assert cache.get("d") == "4"
        assert len(cache) == 3

    def test_lru_order(self):
        cache: BoundedTTLCache[str, str] = BoundedTTLCache(max_size=3, ttl=60.0)
        cache.put("a", "1")
        cache.put("b", "2")
        cache.put("c", "3")
        # Обращение к "a" делает его самым свежим
        assert cache.get("a") == "1"
        cache.put("d", "4")  # вытеснит "b" (самый старый)
        assert cache.get("b") is None
        assert cache.get("a") == "1"

    def test_invalidate(self):
        cache: BoundedTTLCache[str, str] = BoundedTTLCache(max_size=10, ttl=60.0)
        cache.put("key", "value")
        cache.invalidate("key")
        assert cache.get("key") is None

    def test_clear(self):
        cache: BoundedTTLCache[str, str] = BoundedTTLCache(max_size=10, ttl=60.0)
        cache.put("a", "1")
        cache.put("b", "2")
        cache.clear()
        assert len(cache) == 0

    def test_contains(self):
        cache: BoundedTTLCache[str, str] = BoundedTTLCache(max_size=10, ttl=60.0)
        cache.put("key", "value")
        assert "key" in cache
        assert "missing" not in cache


class TestEventBus:
    """Тесты для event bus."""

    @pytest.mark.asyncio
    async def test_publish_subscribe(self):
        bus = EventBus()
        queue = bus.subscribe("test_event")
        count = await bus.publish("test_event", {"data": 42})
        assert count == 1
        result = queue.get_nowait()
        assert result == {"data": 42}

    @pytest.mark.asyncio
    async def test_multiple_subscribers(self):
        bus = EventBus()
        q1 = bus.subscribe("event")
        q2 = bus.subscribe("event")
        count = await bus.publish("event", "hello")
        assert count == 2
        assert q1.get_nowait() == "hello"
        assert q2.get_nowait() == "hello"

    @pytest.mark.asyncio
    async def test_no_subscribers(self):
        bus = EventBus()
        count = await bus.publish("nobody_listening", "data")
        assert count == 0

    @pytest.mark.asyncio
    async def test_unsubscribe(self):
        bus = EventBus()
        queue = bus.subscribe("event")
        bus.unsubscribe("event", queue)
        count = await bus.publish("event", "data")
        assert count == 0

    @pytest.mark.asyncio
    async def test_subscriber_count(self):
        bus = EventBus()
        bus.subscribe("a")
        bus.subscribe("a")
        bus.subscribe("b")
        counts = bus.subscriber_count
        assert counts["a"] == 2
        assert counts["b"] == 1

    def test_singleton(self):
        bus1 = get_event_bus()
        bus2 = get_event_bus()
        assert bus1 is bus2


class TestRateLimiter:
    """Тесты для rate limiter."""

    @pytest.mark.asyncio
    async def test_min_interval(self):
        limiter = RateLimiter(min_interval=0.1, max_per_minute=0)
        start = time.monotonic()
        await limiter.acquire()
        await limiter.acquire()
        elapsed = time.monotonic() - start
        assert elapsed >= 0.09  # ~0.1s между вызовами

    @pytest.mark.asyncio
    async def test_max_per_minute(self):
        limiter = RateLimiter(min_interval=0.0, max_per_minute=3)
        # 3 вызова должны пройти мгновенно
        for _ in range(3):
            await limiter.acquire()
        stats = limiter.stats
        assert stats["calls_last_minute"] >= 3

    @pytest.mark.asyncio
    async def test_record_error_backoff(self):
        limiter = RateLimiter(min_interval=0.0, backoff_base=2.0, max_backoff=30.0)
        # record_error() инкрементит счётчик и возвращает backoff_base^count
        b1 = limiter.record_error()  # errors=1, backoff=2^1=2
        b2 = limiter.record_error()  # errors=2, backoff=2^2=4
        b3 = limiter.record_error()  # errors=3, backoff=2^3=8
        assert b1 == 2.0
        assert b2 == 4.0
        assert b3 == 8.0

    @pytest.mark.asyncio
    async def test_record_success_resets(self):
        limiter = RateLimiter(min_interval=0.0, backoff_base=2.0)
        limiter.record_error()
        limiter.record_error()
        limiter.record_success()
        assert limiter._consecutive_errors == 0

    @pytest.mark.asyncio
    async def test_stats(self):
        limiter = RateLimiter(min_interval=0.01, max_per_minute=100)
        await limiter.acquire()
        await limiter.acquire()
        stats = limiter.stats
        assert stats["calls_last_minute"] >= 2
        assert stats["consecutive_errors"] == 0