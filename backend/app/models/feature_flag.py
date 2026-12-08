"""
Personal AI OS - Feature Flag Model

Supports dynamic kill-switches, deterministic percentage rollouts,
user allowlists/blocklists, attribute targeting rules, and variant payloads.
"""
import uuid
from datetime import datetime, UTC
from sqlalchemy import Boolean, Column, DateTime, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID, JSONB

from app.db.session import Base


class FeatureFlag(Base):
    __tablename__ = "feature_flags"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    key = Column(String(128), unique=True, nullable=False, index=True)
    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)

    enabled = Column(Boolean, default=False, nullable=False)
    rollout_percentage = Column(Integer, default=0, nullable=False)

    allowed_users = Column(JSONB, default=list, nullable=False)
    blocked_users = Column(JSONB, default=list, nullable=False)
    rules = Column(JSONB, default=dict, nullable=False)
    variants = Column(JSONB, default=dict, nullable=False)

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
        nullable=False,
    )
