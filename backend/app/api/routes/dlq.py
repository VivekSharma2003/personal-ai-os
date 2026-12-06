"""
Personal AI OS - Dead-Letter Queue (DLQ) Routes
"""
from typing import Optional
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db
from app.services.dlq_service import DeadLetterService
from app.api.schemas.dlq import (
    DLQEnqueueRequest,
    DLQEntryResponse,
    DLQListResponse,
    DLQPurgeResponse,
    DLQResolveRequest,
    DLQRetryRequest,
    DLQStatsResponse,
)

router = APIRouter(prefix="/api/dlq", tags=["Dead-Letter Queue"])


@router.post("", response_model=DLQEntryResponse, status_code=201)
async def enqueue_dead_letter(
    body: DLQEnqueueRequest,
    db: AsyncSession = Depends(get_db),
):
    """Record a failed asynchronous task or event into the dead-letter queue."""
    svc = DeadLetterService(db)
    return await svc.enqueue(
        source=body.source,
        task_name=body.task_name,
        payload=body.payload,
        error_type=body.error_type,
        error_message=body.error_message,
        stack_trace=body.stack_trace,
        max_attempts=body.max_attempts,
        base_delay_seconds=body.base_delay_seconds,
        user_id=body.user_id,
        correlation_id=body.correlation_id,
    )


@router.get("", response_model=DLQListResponse)
async def list_dead_letters(
    source: Optional[str] = None,
    status: Optional[str] = None,
    user_id: Optional[UUID] = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    """List dead-letter queue entries with optional filtering and pagination."""
    svc = DeadLetterService(db)
    items, total = await svc.list_entries(
        source=source, status=status, user_id=user_id, limit=limit, offset=offset
    )
    return DLQListResponse(items=items, total=total, limit=limit, offset=offset)


@router.get("/stats", response_model=DLQStatsResponse)
async def get_dlq_stats(db: AsyncSession = Depends(get_db)):
    """Return aggregate DLQ counts by status, source, and exhausted entries."""
    svc = DeadLetterService(db)
    return await svc.get_stats()


@router.delete("/purge", response_model=DLQPurgeResponse)
async def purge_dead_letters(
    older_than_days: int = Query(default=30, ge=0, le=3650),
    db: AsyncSession = Depends(get_db),
):
    """Delete resolved and discarded entries older than the given number of days."""
    svc = DeadLetterService(db)
    deleted = await svc.purge_resolved(older_than_days=older_than_days)
    return DLQPurgeResponse(deleted=deleted, older_than_days=older_than_days)


@router.get("/{entry_id}", response_model=DLQEntryResponse)
async def get_dead_letter(entry_id: UUID, db: AsyncSession = Depends(get_db)):
    """Fetch a single dead-letter entry by ID."""
    svc = DeadLetterService(db)
    entry = await svc.get_entry(entry_id)
    if not entry:
        raise HTTPException(status_code=404, detail="DLQ entry not found")
    return entry


@router.post("/{entry_id}/retry", response_model=DLQEntryResponse)
async def retry_dead_letter(
    entry_id: UUID,
    body: DLQRetryRequest = DLQRetryRequest(),
    db: AsyncSession = Depends(get_db),
):
    """Trigger a retry for a dead-letter entry (updates attempt count and backoff)."""
    svc = DeadLetterService(db)
    try:
        entry = await svc.retry_entry(
            entry_id, force=body.force, base_delay_seconds=body.base_delay_seconds
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    if not entry:
        raise HTTPException(status_code=404, detail="DLQ entry not found")
    return entry


@router.post("/{entry_id}/resolve", response_model=DLQEntryResponse)
async def resolve_dead_letter(
    entry_id: UUID,
    body: DLQResolveRequest = DLQResolveRequest(),
    db: AsyncSession = Depends(get_db),
):
    """Mark a dead-letter entry as resolved."""
    svc = DeadLetterService(db)
    entry = await svc.resolve_entry(entry_id, note=body.note)
    if not entry:
        raise HTTPException(status_code=404, detail="DLQ entry not found")
    return entry


@router.post("/{entry_id}/discard", response_model=DLQEntryResponse)
async def discard_dead_letter(
    entry_id: UUID,
    body: DLQResolveRequest = DLQResolveRequest(),
    db: AsyncSession = Depends(get_db),
):
    """Mark a dead-letter entry as permanently discarded."""
    svc = DeadLetterService(db)
    entry = await svc.discard_entry(entry_id, note=body.note)
    if not entry:
        raise HTTPException(status_code=404, detail="DLQ entry not found")
    return entry
