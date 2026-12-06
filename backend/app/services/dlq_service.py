"""
Personal AI OS - Dead-Letter Queue (DLQ) Service

Manages failed async tasks/events with exponential backoff scheduling,
retry attempt tracking, resolution/discard workflows, and bulk purging.
"""
import logging
from datetime import datetime, timedelta, UTC
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dead_letter import DeadLetterEntry

logger = logging.getLogger(__name__)


def compute_next_retry(attempts: int, base_delay_seconds: int = 30) -> datetime:
    """Compute next retry timestamp using capped exponential backoff."""
    exponent = max(0, min(attempts - 1, 10))
    delay = base_delay_seconds * (2 ** exponent)
    return datetime.now(UTC) + timedelta(seconds=delay)


class DeadLetterService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def enqueue(
        self,
        source: str,
        task_name: str,
        payload: Dict[str, Any],
        error_type: str,
        error_message: str,
        stack_trace: Optional[str] = None,
        max_attempts: int = 5,
        base_delay_seconds: int = 30,
        user_id: Optional[UUID] = None,
        correlation_id: Optional[str] = None,
    ) -> DeadLetterEntry:
        """Record a failed task in the dead-letter queue."""
        entry = DeadLetterEntry(
            source=source,
            task_name=task_name,
            payload=payload or {},
            error_type=error_type,
            error_message=error_message,
            stack_trace=stack_trace,
            status="pending",
            attempts=1,
            max_attempts=max_attempts,
            next_retry_at=compute_next_retry(1, base_delay_seconds),
            user_id=user_id,
            correlation_id=correlation_id,
        )
        self.db.add(entry)
        await self.db.commit()
        await self.db.refresh(entry)
        logger.warning(
            "DLQ entry created: id=%s source=%s task=%s error=%s",
            entry.id,
            source,
            task_name,
            error_type,
        )
        return entry

    async def get_entry(self, entry_id: UUID) -> Optional[DeadLetterEntry]:
        result = await self.db.execute(
            select(DeadLetterEntry).where(DeadLetterEntry.id == entry_id)
        )
        return result.scalars().first()

    async def list_entries(
        self,
        source: Optional[str] = None,
        status: Optional[str] = None,
        user_id: Optional[UUID] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> Tuple[List[DeadLetterEntry], int]:
        filters = []
        if source:
            filters.append(DeadLetterEntry.source == source)
        if status:
            filters.append(DeadLetterEntry.status == status)
        if user_id:
            filters.append(DeadLetterEntry.user_id == user_id)

        count_stmt = select(func.count(DeadLetterEntry.id)).where(*filters)
        total = (await self.db.execute(count_stmt)).scalar() or 0

        stmt = (
            select(DeadLetterEntry)
            .where(*filters)
            .order_by(DeadLetterEntry.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        rows = (await self.db.execute(stmt)).scalars().all()
        return list(rows), int(total)

    async def retry_entry(
        self,
        entry_id: UUID,
        force: bool = False,
        base_delay_seconds: int = 30,
    ) -> Optional[DeadLetterEntry]:
        """Advance retry counter and schedule next attempt, or discard if exhausted."""
        entry = await self.get_entry(entry_id)
        if not entry:
            return None

        if entry.status in ("resolved", "discarded") and not force:
            raise ValueError(f"Cannot retry entry in '{entry.status}' state without force=true")

        if entry.attempts >= entry.max_attempts and not force:
            entry.status = "discarded"
            entry.resolved_at = datetime.now(UTC)
            entry.resolution_note = "Max retry attempts exhausted"
        else:
            entry.attempts += 1
            entry.status = "retrying"
            entry.next_retry_at = compute_next_retry(entry.attempts, base_delay_seconds)
            entry.resolved_at = None

        entry.updated_at = datetime.now(UTC)
        await self.db.commit()
        await self.db.refresh(entry)
        return entry

    async def _finalize(
        self, entry_id: UUID, target_status: str, note: Optional[str] = None
    ) -> Optional[DeadLetterEntry]:
        entry = await self.get_entry(entry_id)
        if not entry:
            return None
        now = datetime.now(UTC)
        entry.status = target_status
        entry.resolved_at = now
        entry.resolution_note = note
        entry.updated_at = now
        await self.db.commit()
        await self.db.refresh(entry)
        return entry

    async def resolve_entry(self, entry_id: UUID, note: Optional[str] = None) -> Optional[DeadLetterEntry]:
        return await self._finalize(entry_id, "resolved", note)

    async def discard_entry(self, entry_id: UUID, note: Optional[str] = None) -> Optional[DeadLetterEntry]:
        return await self._finalize(entry_id, "discarded", note)

    async def purge_resolved(self, older_than_days: int = 30) -> int:
        """Delete resolved/discarded entries older than *older_than_days* (0 = all finalized)."""
        stmt = delete(DeadLetterEntry).where(
            DeadLetterEntry.status.in_(["resolved", "discarded"])
        )
        if older_than_days > 0:
            cutoff = datetime.now(UTC) - timedelta(days=older_than_days)
            stmt = stmt.where(DeadLetterEntry.resolved_at <= cutoff)

        result = await self.db.execute(stmt)
        await self.db.commit()
        return int(result.rowcount or 0)

    async def get_stats(self) -> Dict[str, Any]:
        total = (await self.db.execute(select(func.count(DeadLetterEntry.id)))).scalar() or 0

        status_rows = (
            await self.db.execute(
                select(DeadLetterEntry.status, func.count(DeadLetterEntry.id)).group_by(DeadLetterEntry.status)
            )
        ).all()
        by_status = {row[0]: int(row[1]) for row in status_rows}

        source_rows = (
            await self.db.execute(
                select(DeadLetterEntry.source, func.count(DeadLetterEntry.id)).group_by(DeadLetterEntry.source)
            )
        ).all()
        by_source = {row[0]: int(row[1]) for row in source_rows}

        exhausted = (
            await self.db.execute(
                select(func.count(DeadLetterEntry.id)).where(
                    DeadLetterEntry.status.in_(["pending", "retrying"]),
                    DeadLetterEntry.attempts >= DeadLetterEntry.max_attempts,
                )
            )
        ).scalar() or 0

        return {
            "total": int(total),
            "by_status": by_status,
            "by_source": by_source,
            "exhausted_count": int(exhausted),
        }
