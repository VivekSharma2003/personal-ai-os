"""
Personal AI OS - Redis Distributed Lock Service

Provides atomic, token-fenced distributed locks in Redis so background jobs,
schedulers, and multi-worker handlers can coordinate safely without races.
"""
import json
import logging
import time
import uuid
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Dict, List, Optional

from app.db.redis import get_redis

logger = logging.getLogger(__name__)

_KEY_PREFIX = "dlock:"

_RELEASE_LUA = """
local val = redis.call("GET", KEYS[1])
if not val then return 0 end
local sep = string.find(val, "|", 1, true)
local cur_token = sep and string.sub(val, 1, sep - 1) or val
if cur_token == ARGV[1] then
    return redis.call("DEL", KEYS[1])
end
return -1
"""

_EXTEND_LUA = """
local val = redis.call("GET", KEYS[1])
if not val then return 0 end
local sep = string.find(val, "|", 1, true)
local cur_token = sep and string.sub(val, 1, sep - 1) or val
if cur_token == ARGV[1] then
    return redis.call("PEXPIRE", KEYS[1], tonumber(ARGV[2]))
end
return -1
"""


def _lock_key(resource: str) -> str:
    return f"{_KEY_PREFIX}{resource}"


def _encode_value(token: str, owner_id: str, acquired_at: float, metadata: Optional[Dict[str, Any]]) -> str:
    payload = {
        "owner_id": owner_id,
        "acquired_at": acquired_at,
        "metadata": metadata or {},
    }
    return f"{token}|{json.dumps(payload)}"


def _decode_value(raw: str) -> Dict[str, Any]:
    if "|" not in raw:
        return {"token": raw, "owner_id": None, "acquired_at": None, "metadata": {}}
    token, rest = raw.split("|", 1)
    try:
        data = json.loads(rest)
    except json.JSONDecodeError:
        data = {}
    return {
        "token": token,
        "owner_id": data.get("owner_id"),
        "acquired_at": data.get("acquired_at"),
        "metadata": data.get("metadata") or {},
    }


class DistributedLockService:
    """Redis-backed distributed lock manager with fencing tokens."""

    async def acquire(
        self,
        resource: str,
        owner_id: str,
        ttl_seconds: int = 30,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        redis = get_redis()
        key = _lock_key(resource)
        token = uuid.uuid4().hex
        now = time.time()
        ttl_ms = ttl_seconds * 1000
        encoded = _encode_value(token, owner_id, now, metadata)

        ok = await redis.set(key, encoded, nx=True, px=ttl_ms)
        if ok:
            return {
                "acquired": True,
                "resource": resource,
                "token": token,
                "owner_id": owner_id,
                "ttl_ms": ttl_ms,
                "expires_at": now + ttl_seconds,
                "held_by": None,
            }

        existing_raw = await redis.get(key)
        held_by = _decode_value(existing_raw).get("owner_id") if existing_raw else None
        remaining_ttl = await redis.pttl(key)
        return {
            "acquired": False,
            "resource": resource,
            "token": None,
            "owner_id": None,
            "ttl_ms": remaining_ttl if remaining_ttl and remaining_ttl > 0 else None,
            "expires_at": None,
            "held_by": held_by,
        }

    async def release(self, resource: str, token: str) -> Dict[str, Any]:
        redis = get_redis()
        res = await redis.eval(_RELEASE_LUA, 1, _lock_key(resource), token)
        if res == 1:
            return {"released": True, "resource": resource, "reason": None}
        if res == -1:
            return {"released": False, "resource": resource, "reason": "token_mismatch"}
        return {"released": False, "resource": resource, "reason": "not_found"}

    async def extend(self, resource: str, token: str, ttl_seconds: int = 30) -> Dict[str, Any]:
        redis = get_redis()
        ttl_ms = ttl_seconds * 1000
        res = await redis.eval(_EXTEND_LUA, 1, _lock_key(resource), token, str(ttl_ms))
        if res == 1:
            return {"extended": True, "resource": resource, "ttl_ms": ttl_ms, "reason": None}
        if res == -1:
            return {"extended": False, "resource": resource, "ttl_ms": None, "reason": "token_mismatch"}
        return {"extended": False, "resource": resource, "ttl_ms": None, "reason": "not_found"}

    async def status(self, resource: str) -> Dict[str, Any]:
        redis = get_redis()
        key = _lock_key(resource)
        raw = await redis.get(key)
        if not raw:
            return {
                "resource": resource,
                "locked": False,
                "owner_id": None,
                "acquired_at": None,
                "ttl_ms": None,
                "metadata": {},
            }
        decoded = _decode_value(raw)
        ttl_ms = await redis.pttl(key)
        return {
            "resource": resource,
            "locked": True,
            "owner_id": decoded["owner_id"],
            "acquired_at": decoded["acquired_at"],
            "ttl_ms": ttl_ms if ttl_ms and ttl_ms > 0 else None,
            "metadata": decoded["metadata"],
        }

    async def list_locks(self, prefix: Optional[str] = None) -> List[Dict[str, Any]]:
        redis = get_redis()
        pattern = f"{_KEY_PREFIX}{prefix}*" if prefix else f"{_KEY_PREFIX}*"
        locks: List[Dict[str, Any]] = []
        cursor = 0
        while True:
            cursor, keys = await redis.scan(cursor=cursor, match=pattern, count=100)
            for key in keys:
                resource = key[len(_KEY_PREFIX):]
                info = await self.status(resource)
                if info["locked"]:
                    locks.append(info)
            if cursor == 0:
                break
        return locks

    async def force_release(self, resource: str) -> bool:
        redis = get_redis()
        deleted = await redis.delete(_lock_key(resource))
        return bool(deleted)

    @asynccontextmanager
    async def lock_context(
        self,
        resource: str,
        owner_id: str,
        ttl_seconds: int = 30,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> AsyncIterator[Dict[str, Any]]:
        """Async context manager that acquires a lock and releases it on exit."""
        acq = await self.acquire(resource, owner_id, ttl_seconds=ttl_seconds, metadata=metadata)
        try:
            yield acq
        finally:
            if acq["acquired"] and acq["token"]:
                await self.release(resource, acq["token"])
