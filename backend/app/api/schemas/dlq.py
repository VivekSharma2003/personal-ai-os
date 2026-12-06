"""
Personal AI OS - Dead-Letter Queue (DLQ) Schemas
"""
from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field


class DLQEnqueueRequest(BaseModel):
    source: str = Field(..., min_length=1, max_length=64, description="Origin subsystem, e.g. webhook, scheduler, llm")
    task_name: str = Field(..., min_length=1, max_length=128)
    payload: Dict[str, Any] = Field(default_factory=dict)
    error_type: str = Field(..., min_length=1, max_length=128)
    error_message: str = Field(..., min_length=1)
    stack_trace: Optional[str] = None
    max_attempts: int = Field(default=5, ge=1, le=50)
    base_delay_seconds: int = Field(default=30, ge=1, le=86400)
    user_id: Optional[UUID] = None
    correlation_id: Optional[str] = Field(default=None, max_length=128)


class DLQRetryRequest(BaseModel):
    force: bool = Field(default=False, description="Allow retry even if attempts >= max_attempts")
    base_delay_seconds: int = Field(default=30, ge=1, le=86400)


class DLQResolveRequest(BaseModel):
    note: Optional[str] = None


class DLQEntryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    source: str
    task_name: str
    payload: Dict[str, Any]
    error_type: str
    error_message: str
    stack_trace: Optional[str] = None
    status: str
    attempts: int
    max_attempts: int
    next_retry_at: Optional[datetime] = None
    user_id: Optional[UUID] = None
    correlation_id: Optional[str] = None
    resolved_at: Optional[datetime] = None
    resolution_note: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class DLQListResponse(BaseModel):
    items: List[DLQEntryResponse]
    total: int
    limit: int
    offset: int


class DLQStatsResponse(BaseModel):
    total: int
    by_status: Dict[str, int]
    by_source: Dict[str, int]
    exhausted_count: int


class DLQPurgeResponse(BaseModel):
    deleted: int
    older_than_days: int
