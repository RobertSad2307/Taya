"""
Метрики бота: счётчики вызовов LLM, задержки, токены.

Потокобезопасно (asyncio). Счётчики живут в памяти процесса.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field


@dataclass
class LLMStats:
    """Статистика вызовов LLM."""

    total_calls: int = 0
    total_errors: int = 0
    total_time_ms: float = 0.0
    total_tokens_prompt: int = 0
    total_tokens_completion: int = 0
    _recent_latencies: list[float] = field(default_factory=list)
    _max_recent: int = 50

    def record_call(self, latency_ms: float, tokens_prompt: int = 0, tokens_completion: int = 0) -> None:
        self.total_calls += 1
        self.total_time_ms += latency_ms
        self.total_tokens_prompt += tokens_prompt
        self.total_tokens_completion += tokens_completion
        self._recent_latencies.append(latency_ms)
        if len(self._recent_latencies) > self._max_recent:
            self._recent_latencies.pop(0)

    def record_error(self) -> None:
        self.total_errors += 1

    @property
    def avg_latency_ms(self) -> float:
        return self.total_time_ms / self.total_calls if self.total_calls else 0.0

    @property
    def p95_latency_ms(self) -> float:
        if not self._recent_latencies:
            return 0.0
        sorted_l = sorted(self._recent_latencies)
        idx = int(len(sorted_l) * 0.95)
        return sorted_l[min(idx, len(sorted_l) - 1)]

    def summary(self) -> dict:
        return {
            "total_calls": self.total_calls,
            "total_errors": self.total_errors,
            "avg_latency_ms": round(self.avg_latency_ms, 1),
            "p95_latency_ms": round(self.p95_latency_ms, 1),
            "tokens_prompt": self.total_tokens_prompt,
            "tokens_completion": self.total_tokens_completion,
        }


# Глобальный singleton метрик
llm_stats = LLMStats()