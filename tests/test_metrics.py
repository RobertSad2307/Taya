"""Тесты для app.utils.metrics."""
import pytest
from app.utils.metrics import LLMStats


class TestLLMStats:
    def test_initial_state(self):
        stats = LLMStats()
        assert stats.total_calls == 0
        assert stats.total_errors == 0
        assert stats.avg_latency_ms == 0.0

    def test_record_call(self):
        stats = LLMStats()
        stats.record_call(100.0, tokens_prompt=10, tokens_completion=20)
        stats.record_call(200.0, tokens_prompt=15, tokens_completion=25)

        assert stats.total_calls == 2
        assert stats.avg_latency_ms == 150.0
        assert stats.total_tokens_prompt == 25
        assert stats.total_tokens_completion == 45

    def test_record_error(self):
        stats = LLMStats()
        stats.record_error()
        stats.record_error()
        assert stats.total_errors == 2

    def test_p95_latency(self):
        stats = LLMStats()
        for i in range(100):
            stats.record_call(float(i))

        # p95 из 0..99 должен быть около 94-95
        assert 90 <= stats.p95_latency_ms <= 99

    def test_summary(self):
        stats = LLMStats()
        stats.record_call(50.0, 5, 10)
        stats.record_error()

        s = stats.summary()
        assert s["total_calls"] == 1
        assert s["total_errors"] == 1
        assert s["avg_latency_ms"] == 50.0
        assert s["tokens_prompt"] == 5
        assert s["tokens_completion"] == 10

    def test_recent_latencies_capped(self):
        stats = LLMStats()
        for i in range(100):
            stats.record_call(float(i))

        assert len(stats._recent_latencies) == 50