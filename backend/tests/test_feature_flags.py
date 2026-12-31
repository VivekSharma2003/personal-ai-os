"""
Tests for Feature Flags & Dynamic Rollout service and API routes.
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
async def test_feature_flag_crud_and_evaluation(client: AsyncClient):
    key = f"flag_{uuid.uuid4().hex[:8]}"

    # Create flag
    create_resp = await client.post(
        "/api/feature-flags",
        json={
            "key": key,
            "name": "MoE Router v2",
            "description": "Enable next-gen MoE routing",
            "enabled": True,
            "rollout_percentage": 50,
            "allowed_users": ["vip-user"],
            "blocked_users": ["banned-user"],
            "rules": {"env": ["staging", "prod"]},
            "variants": {"model": "gpt-4o-mini"},
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["key"] == key
    assert created["enabled"] is True

    # Duplicate key -> 409
    dup = await client.post(
        "/api/feature-flags",
        json={"key": key, "name": "Dup"},
    )
    assert dup.status_code == 409

    # Blocked user always gets False
    ev_blocked = await client.post(
        f"/api/feature-flags/{key}/evaluate",
        json={"subject_id": "banned-user", "context": {"env": "prod"}},
    )
    assert ev_blocked.status_code == 200
    assert ev_blocked.json()["enabled"] is False
    assert ev_blocked.json()["reason"] == "blocked_user"

    # Allowed user always gets True + variants
    ev_allowed = await client.post(
        f"/api/feature-flags/{key}/evaluate",
        json={"subject_id": "vip-user", "context": {"env": "prod"}},
    )
    assert ev_allowed.status_code == 200
    assert ev_allowed.json()["enabled"] is True
    assert ev_allowed.json()["reason"] == "allowed_user"
    assert ev_allowed.json()["variants"] == {"model": "gpt-4o-mini"}

    # Rule mismatch -> False
    ev_mismatch = await client.post(
        f"/api/feature-flags/{key}/evaluate",
        json={"subject_id": "regular-user", "context": {"env": "dev"}},
    )
    assert ev_mismatch.status_code == 200
    assert ev_mismatch.json()["enabled"] is False
    assert ev_mismatch.json()["reason"] == "rule_mismatch"

    # Deterministic bucketing when rules match
    ev1 = await client.post(
        f"/api/feature-flags/{key}/evaluate",
        json={"subject_id": "user-123", "context": {"env": "prod"}},
    )
    ev2 = await client.post(
        f"/api/feature-flags/{key}/evaluate",
        json={"subject_id": "user-123", "context": {"env": "prod"}},
    )
    assert ev1.json()["bucket"] == ev2.json()["bucket"]
    assert ev1.json()["enabled"] == ev2.json()["enabled"]

    # Update flag to disabled globally
    patch = await client.patch(
        f"/api/feature-flags/{key}",
        json={"enabled": False},
    )
    assert patch.status_code == 200
    assert patch.json()["enabled"] is False

    ev_off = await client.post(
        f"/api/feature-flags/{key}/evaluate",
        json={"subject_id": "vip-user", "context": {"env": "prod"}},
    )
    assert ev_off.json()["enabled"] is False
    assert ev_off.json()["reason"] == "disabled_globally"

    # Bulk evaluate
    bulk = await client.post(
        "/api/feature-flags/evaluate",
        json={"subject_id": "vip-user", "keys": [key, "nonexistent_flag"]},
    )
    assert bulk.status_code == 200
    results = bulk.json()["results"]
    assert results[key]["reason"] == "disabled_globally"
    assert results["nonexistent_flag"]["reason"] == "flag_not_found"

    # Delete flag
    del_resp = await client.delete(f"/api/feature-flags/{key}")
    assert del_resp.status_code == 200
    assert del_resp.json()["deleted"] is True
