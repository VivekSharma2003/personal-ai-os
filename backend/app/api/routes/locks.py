"""
Personal AI OS - Distributed Lock Routes
"""
from typing import Optional
from fastapi import APIRouter, HTTPException

from app.services.distributed_lock import DistributedLockService
from app.api.schemas.locks import (
    LockAcquireRequest,
    LockAcquireResponse,
    LockExtendRequest,
    LockExtendResponse,
    LockListResponse,
    LockReleaseRequest,
    LockReleaseResponse,
    LockStatusResponse,
)

router = APIRouter(prefix="/api/locks", tags=["Distributed Locks"])
_service = DistributedLockService()


@router.post("/acquire", response_model=LockAcquireResponse)
async def acquire_lock(body: LockAcquireRequest):
    """Attempt to acquire an exclusive distributed lock on a resource."""
    return await _service.acquire(
        resource=body.resource,
        owner_id=body.owner_id,
        ttl_seconds=body.ttl_seconds,
        metadata=body.metadata,
    )


@router.post("/release", response_model=LockReleaseResponse)
async def release_lock(body: LockReleaseRequest):
    """Release a distributed lock if the caller holds the matching fencing token."""
    result = await _service.release(resource=body.resource, token=body.token)
    if not result["released"] and result["reason"] == "token_mismatch":
        raise HTTPException(status_code=403, detail="Lock token mismatch")
    return result


@router.post("/extend", response_model=LockExtendResponse)
async def extend_lock(body: LockExtendRequest):
    """Extend the TTL of an existing lock held by the caller."""
    result = await _service.extend(
        resource=body.resource, token=body.token, ttl_seconds=body.ttl_seconds
    )
    if not result["extended"] and result["reason"] == "token_mismatch":
        raise HTTPException(status_code=403, detail="Lock token mismatch")
    if not result["extended"] and result["reason"] == "not_found":
        raise HTTPException(status_code=404, detail="Lock not found")
    return result


@router.get("", response_model=LockListResponse)
async def list_locks(prefix: Optional[str] = None):
    """List currently active distributed locks."""
    locks = await _service.list_locks(prefix=prefix)
    return LockListResponse(locks=locks, count=len(locks))


@router.get("/{resource:path}", response_model=LockStatusResponse)
async def get_lock_status(resource: str):
    """Inspect the current lock state for a resource."""
    return await _service.status(resource)


@router.delete("/{resource:path}")
async def force_release_lock(resource: str):
    """Force-release a lock regardless of owner token (admin operation)."""
    released = await _service.force_release(resource)
    return {"released": released, "resource": resource}
