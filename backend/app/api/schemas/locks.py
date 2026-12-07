"""
Personal AI OS - Distributed Lock Schemas
"""
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class LockAcquireRequest(BaseModel):
    resource: str = Field(..., min_length=1, max_length=256)
    owner_id: str = Field(..., min_length=1, max_length=128)
    ttl_seconds: int = Field(default=30, ge=1, le=86400)
    metadata: Dict[str, Any] = Field(default_factory=dict)


class LockReleaseRequest(BaseModel):
    resource: str = Field(..., min_length=1, max_length=256)
    token: str = Field(..., min_length=1, max_length=128)


class LockExtendRequest(BaseModel):
    resource: str = Field(..., min_length=1, max_length=256)
    token: str = Field(..., min_length=1, max_length=128)
    ttl_seconds: int = Field(default=30, ge=1, le=86400)


class LockAcquireResponse(BaseModel):
    acquired: bool
    resource: str
    token: Optional[str] = None
    owner_id: Optional[str] = None
    ttl_ms: Optional[int] = None
    expires_at: Optional[float] = None
    held_by: Optional[str] = None


class LockReleaseResponse(BaseModel):
    released: bool
    resource: str
    reason: Optional[str] = None


class LockExtendResponse(BaseModel):
    extended: bool
    resource: str
    ttl_ms: Optional[int] = None
    reason: Optional[str] = None


class LockStatusResponse(BaseModel):
    resource: str
    locked: bool
    owner_id: Optional[str] = None
    acquired_at: Optional[float] = None
    ttl_ms: Optional[int] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


class LockListResponse(BaseModel):
    locks: List[LockStatusResponse]
    count: int
