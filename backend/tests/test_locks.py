"""
Tests for Redis Distributed Lock service and API routes.
"""
import uuid
import pytest
import pytest_asyncio
from httpx import AsyncClient

from app.db.redis import get_redis
from app.services.distributed_lock import DistributedLockService


@pytest_asyncio.fixture(autouse=True)
async def _reset_rate_limit():
    await get_redis().delete("ratelimit:127.0.0.1:default")
    yield


@pytest.mark.asyncio
async def test_lock_acquire_conflict_extend_and_release(client: AsyncClient):
    resource = f"job:consolidation:{uuid.uuid4().hex[:8]}"

    # Acquire by worker-1
    acq1 = await client.post(
        "/api/locks/acquire",
        json={
            "resource": resource,
            "owner_id": "worker-1",
            "ttl_seconds": 30,
            "metadata": {"host": "node-a"},
        },
    )
    assert acq1.status_code == 200
    d1 = acq1.json()
    assert d1["acquired"] is True
    assert d1["token"] is not None
    token = d1["token"]

    # Contention by worker-2 fails
    acq2 = await client.post(
        "/api/locks/acquire",
        json={"resource": resource, "owner_id": "worker-2", "ttl_seconds": 30},
    )
    assert acq2.status_code == 200
    d2 = acq2.json()
    assert d2["acquired"] is False
    assert d2["held_by"] == "worker-1"

    # Status shows locked
    st = await client.get(f"/api/locks/{resource}")
    assert st.status_code == 200
    assert st.json()["locked"] is True
    assert st.json()["owner_id"] == "worker-1"
    assert st.json()["metadata"] == {"host": "node-a"}

    # List active locks includes our resource
    lst = await client.get("/api/locks", params={"prefix": "job:consolidation:"})
    assert lst.status_code == 200
    assert any(item["resource"] == resource for item in lst.json()["locks"])

    # Extend with wrong token -> 403
    bad_ext = await client.post(
        "/api/locks/extend",
        json={"resource": resource, "token": "wrong-token", "ttl_seconds": 60},
    )
    assert bad_ext.status_code == 403

    # Extend with right token -> 200
    ext = await client.post(
        "/api/locks/extend",
        json={"resource": resource, "token": token, "ttl_seconds": 60},
    )
    assert ext.status_code == 200
    assert ext.json()["extended"] is True
    assert ext.json()["ttl_ms"] == 60000

    # Release with wrong token -> 403
    bad_rel = await client.post(
        "/api/locks/release",
        json={"resource": resource, "token": "wrong-token"},
    )
    assert bad_rel.status_code == 403

    # Release with right token -> 200
    rel = await client.post(
        "/api/locks/release",
        json={"resource": resource, "token": token},
    )
    assert rel.status_code == 200
    assert rel.json()["released"] is True

    # Status now unlocked
    st2 = await client.get(f"/api/locks/{resource}")
    assert st2.status_code == 200
    assert st2.json()["locked"] is False


@pytest.mark.asyncio
async def test_lock_force_release_and_context_manager(client: AsyncClient):
    resource = f"force:{uuid.uuid4().hex[:8]}"
    svc = DistributedLockService()

    async with svc.lock_context(resource, owner_id="ctx-worker", ttl_seconds=15) as lock:
        assert lock["acquired"] is True
        st = await svc.status(resource)
        assert st["locked"] is True

    # Automatically released on exit
    st_after = await svc.status(resource)
    assert st_after["locked"] is False

    # Test force-release endpoint
    await client.post(
        "/api/locks/acquire",
        json={"resource": resource, "owner_id": "stuck-worker", "ttl_seconds": 60},
    )
    force = await client.delete(f"/api/locks/{resource}")
    assert force.status_code == 200
    assert force.json()["released"] is True
    assert (await svc.status(resource))["locked"] is False
