"""
Лёгкий HTTP healthcheck-сервер для мониторинга.

Слушает на configurable port (по умолчанию 8080).
Эндпоинты:
  GET /health — 200 OK + JSON со статусом
  GET /metrics — JSON с метриками LLM

Запускается как фоновая задача asyncio alongside polling.
"""
from __future__ import annotations

import asyncio
import time

from aiohttp import web

from app.core.logger import logger


def create_health_app() -> web.App:
    """Создаёт aiohttp-приложение для healthcheck."""

    start_time = time.monotonic()

    async def health_handler(request: web.Request) -> web.Response:
        uptime = time.monotonic() - start_time
        from app.utils.metrics import llm_stats

        return web.json_response({
            "status": "ok",
            "uptime_seconds": round(uptime, 1),
            "llm_calls": llm_stats.total_calls,
            "llm_errors": llm_stats.total_errors,
        })

    async def metrics_handler(request: web.Request) -> web.Response:
        from app.utils.metrics import llm_stats
        return web.json_response(llm_stats.summary())

    app = web.Application()
    app.router.add_get("/health", health_handler)
    app.router.add_get("/metrics", metrics_handler)
    return app


async def start_health_server(host: str = "127.0.0.1", port: int = 8080) -> web.AppRunner:
    """Запускает healthcheck-сервер. Возвращает runner для остановки."""
    app = create_health_app()
    runner = web.AppRunner(app)
    await runner.setup()

    site = web.TCPSite(runner, host, port)
    await site.start()
    logger.info("Healthcheck сервер запущен на http://%s:%d", host, port)
    return runner