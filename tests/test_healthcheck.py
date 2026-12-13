"""Тесты для app.utils.healthcheck."""
import pytest
from aiohttp.test_utils import TestClient, TestServer

from app.utils.healthcheck import create_health_app


@pytest.fixture
async def client():
    app = create_health_app()
    async with TestClient(TestServer(app)) as c:
        yield c


@pytest.mark.asyncio
async def test_health_endpoint(client):
    resp = await client.get("/health")
    assert resp.status == 200
    data = await resp.json()
    assert data["status"] == "ok"
    assert "uptime_seconds" in data
    assert "llm_calls" in data


@pytest.mark.asyncio
async def test_metrics_endpoint(client):
    resp = await client.get("/metrics")
    assert resp.status == 200
    data = await resp.json()
    assert "total_calls" in data
    assert "total_errors" in data