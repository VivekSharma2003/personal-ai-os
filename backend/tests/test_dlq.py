"""
Tests for Dead-Letter Queue (DLQ) service and API routes.
"""
import uuid
import pytest
import pytest_asyncio
from httpx import AsyncClient

from app.db.redis import get_redis


@pytest_asyncio.fixture(autouse=True)
async def _reset_rate_limit():
    await get_redis().delete("ratelimit:127.0.0.1:default")
    yield


@pytest.mark.asyncio
async def test_dlq_enqueue_list_and_stats(client: AsyncClient):
    uid = str(uuid.uuid4())
    resp = await client.post(
        "/api/dlq",
        json={
            "source": "webhook",
            "task_name": "deliver_rule_updated",
            "payload": {"webhook_id": "wh_123", "attempt": 1},
            "error_type": "TimeoutError",
            "error_message": "Upstream timed out after 10s",
            "max_attempts": 3,
            "user_id": uid,
            "correlation_id": "corr-abc-1",
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["source"] == "webhook"
    assert data["status"] == "pending"
    assert data["attempts"] == 1
    assert data["next_retry_at"] is not None
    entry_id = data["id"]

    # List & filter
    list_resp = await client.get("/api/dlq", params={"source": "webhook", "user_id": uid})
    assert list_resp.status_code == 200
    listed = list_resp.json()
    assert listed["total"] == 1
    assert listed["items"][0]["id"] == entry_id

    # Get single
    get_resp = await client.get(f"/api/dlq/{entry_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["correlation_id"] == "corr-abc-1"

    # Stats
    stats_resp = await client.get("/api/dlq/stats")
    assert stats_resp.status_code == 200
    stats = stats_resp.json()
    assert stats["total"] >= 1
    assert stats["by_source"]["webhook"] >= 1


@pytest.mark.asyncio
async def test_dlq_retry_exhaustion_and_force(client: AsyncClient):
    resp = await client.post(
        "/api/dlq",
        json={
            "source": "llm_call",
            "task_name": "extract_rules",
            "payload": {"conversation_id": "c1"},
            "error_type": "RateLimitError",
            "error_message": "429 Too Many Requests",
            "max_attempts": 2,
        },
    )
    assert resp.status_code == 201
    entry_id = resp.json()["id"]

    # Retry 1 -> attempts becomes 2, status=retrying
    r1 = await client.post(f"/api/dlq/{entry_id}/retry", json={})
    assert r1.status_code == 200
    assert r1.json()["attempts"] == 2
    assert r1.json()["status"] == "retrying"

    # Retry 2 -> attempts >= max_attempts -> auto-discarded
    r2 = await client.post(f"/api/dlq/{entry_id}/retry", json={})
    assert r2.status_code == 200
    assert r2.json()["status"] == "discarded"

    # Retry on discarded without force -> 409 Conflict
    r3 = await client.post(f"/api/dlq/{entry_id}/retry", json={"force": False})
    assert r3.status_code == 409

    # Force retry -> allowed
    r4 = await client.post(f"/api/dlq/{entry_id}/retry", json={"force": True})
    assert r4.status_code == 200
    assert r4.json()["status"] == "retrying"
    assert r4.json()["attempts"] == 3


@pytest.mark.asyncio
async def test_dlq_resolve_discard_and_purge(client: AsyncClient):
    r1 = await client.post(
        "/api/dlq",
        json={
            "source": "scheduler",
            "task_name": "decay_sweep",
            "payload": {},
            "error_type": "RuntimeError",
            "error_message": "Transient DB error",
        },
    )
    entry_id = r1.json()["id"]

    res = await client.post(
        f"/api/dlq/{entry_id}/resolve",
        json={"note": "Re-ran manually and succeeded"},
    )
    assert res.status_code == 200
    assert res.json()["status"] == "resolved"
    assert res.json()["resolved_at"] is not None
    assert res.json()["resolution_note"] == "Re-ran manually and succeeded"

    purge = await client.delete("/api/dlq/purge", params={"older_than_days": 0})
    assert purge.status_code == 200
    assert purge.json()["deleted"] >= 1

    missing = await client.get(f"/api/dlq/{entry_id}")
    assert missing.status_code == 404
