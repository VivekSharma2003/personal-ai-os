"""
Personal AI OS - Dead-Letter Queue (DLQ) Model

Persists failed asynchronous tasks, webhook deliveries, scheduler jobs,
and background LLM operations for inspection, exponential-backoff retry,
and resolution.
"""
import uuid
from datetime import datetime, UTC
from sqlalchemy import Column, DateTime, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID, JSONB

from app.db.session import Base


class DeadLetterEntry(Base):
    __tablename__ = "dead_letter_entries"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source = Column(String(64), nullable=False, index=True)
    task_name = Column(String(128), nullable=False, index=True)
    payload = Column(JSONB, default=dict, nullable=False)
    error_type = Column(String(128), nullable=False)
    error_message = Column(Text, nullable=False)
    stack_trace = Column(Text, nullable=True)

    # Lifecycle: pending | retrying | resolved | discarded
    status = Column(String(32), default="pending", nullable=False, index=True)
    attempts = Column(Integer, default=1, nullable=False)
    max_attempts = Column(Integer, default=5, nullable=False)
    next_retry_at = Column(DateTime(timezone=True), nullable=True)

    user_id = Column(UUID(as_uuid=True), nullable=True, index=True)
    correlation_id = Column(String(128), nullable=True, index=True)

    resolved_at = Column(DateTime(timezone=True), nullable=True)
    resolution_note = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
        nullable=False,
    )
