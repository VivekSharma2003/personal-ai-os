"""
Personal AI OS - Feature Flag & Dynamic Rollout Service

Evaluates feature flags deterministically using SHA-256 bucketing,
allow/block lists, and context attribute rules.
"""
import hashlib
import logging
from datetime import datetime, UTC
from typing import Any, Dict, List, Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.feature_flag import FeatureFlag

logger = logging.getLogger(__name__)


def compute_bucket(flag_key: str, subject_id: str) -> int:
    """Return a deterministic bucket in [0, 99] for a (flag_key, subject_id) pair."""
    digest = hashlib.sha256(f"{flag_key}:{subject_id}".encode("utf-8")).hexdigest()
    return int(digest[:12], 16) % 100


def _matches_rules(rules: Dict[str, Any], context: Dict[str, Any]) -> bool:
    """Check whether *context* satisfies all targeting *rules*."""
    for attr, expected in rules.items():
        if attr not in context:
            return False
        actual = context[attr]
        if isinstance(expected, list):
            if actual not in expected:
                return False
        elif actual != expected:
            return False
    return True


def evaluate_flag_object(
    flag: Optional[FeatureFlag],
    key: str,
    subject_id: Optional[str] = None,
    context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Pure evaluation logic for a FeatureFlag row."""
    if flag is None:
        return {"key": key, "enabled": False, "reason": "flag_not_found", "bucket": None, "variants": {}}

    if not flag.enabled:
        return {"key": key, "enabled": False, "reason": "disabled_globally", "bucket": None, "variants": {}}

    variants = flag.variants or {}

    if subject_id and subject_id in (flag.blocked_users or []):
        return {"key": key, "enabled": False, "reason": "blocked_user", "bucket": None, "variants": {}}

    if subject_id and subject_id in (flag.allowed_users or []):
        return {"key": key, "enabled": True, "reason": "allowed_user", "bucket": None, "variants": variants}

    if flag.rules:
        if not _matches_rules(flag.rules, context or {}):
            return {"key": key, "enabled": False, "reason": "rule_mismatch", "bucket": None, "variants": {}}

    pct = flag.rollout_percentage
    if pct >= 100:
        return {"key": key, "enabled": True, "reason": "rollout_100", "bucket": None, "variants": variants}
    if pct <= 0:
        return {"key": key, "enabled": False, "reason": "rollout_0", "bucket": None, "variants": {}}

    if not subject_id:
        return {"key": key, "enabled": False, "reason": "missing_subject_id", "bucket": None, "variants": {}}

    bucket = compute_bucket(flag.key, subject_id)
    included = bucket < pct
    return {
        "key": key,
        "enabled": included,
        "reason": "rollout_included" if included else "rollout_excluded",
        "bucket": bucket,
        "variants": variants if included else {},
    }


class FeatureFlagService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_flag(
        self,
        key: str,
        name: str,
        description: Optional[str] = None,
        enabled: bool = False,
        rollout_percentage: int = 0,
        allowed_users: Optional[List[str]] = None,
        blocked_users: Optional[List[str]] = None,
        rules: Optional[Dict[str, Any]] = None,
        variants: Optional[Dict[str, Any]] = None,
    ) -> FeatureFlag:
        existing = await self.get_flag(key)
        if existing is not None:
            raise ValueError(f"Feature flag '{key}' already exists")

        flag = FeatureFlag(
            key=key,
            name=name,
            description=description,
            enabled=enabled,
            rollout_percentage=rollout_percentage,
            allowed_users=allowed_users or [],
            blocked_users=blocked_users or [],
            rules=rules or {},
            variants=variants or {},
        )
        self.db.add(flag)
        await self.db.commit()
        await self.db.refresh(flag)
        return flag

    async def get_flag(self, key: str) -> Optional[FeatureFlag]:
        result = await self.db.execute(select(FeatureFlag).where(FeatureFlag.key == key))
        return result.scalars().first()

    async def list_flags(self) -> List[FeatureFlag]:
        result = await self.db.execute(select(FeatureFlag).order_by(FeatureFlag.key.asc()))
        return list(result.scalars().all())

    async def update_flag(self, key: str, **fields: Any) -> Optional[FeatureFlag]:
        flag = await self.get_flag(key)
        if not flag:
            return None

        updatable = {
            "name",
            "description",
            "enabled",
            "rollout_percentage",
            "allowed_users",
            "blocked_users",
            "rules",
            "variants",
        }
        for attr, value in fields.items():
            if attr in updatable and value is not None:
                setattr(flag, attr, value)

        flag.updated_at = datetime.now(UTC)
        await self.db.commit()
        await self.db.refresh(flag)
        return flag

    async def delete_flag(self, key: str) -> bool:
        flag = await self.get_flag(key)
        if not flag:
            return False
        await self.db.delete(flag)
        await self.db.commit()
        return True

    async def evaluate(
        self,
        key: str,
        subject_id: Optional[str] = None,
        context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        flag = await self.get_flag(key)
        return evaluate_flag_object(flag, key=key, subject_id=subject_id, context=context)

    async def evaluate_all(
        self,
        subject_id: Optional[str] = None,
        context: Optional[Dict[str, Any]] = None,
        keys: Optional[List[str]] = None,
    ) -> Dict[str, Dict[str, Any]]:
        stmt = select(FeatureFlag)
        if keys:
            stmt = stmt.where(FeatureFlag.key.in_(keys))
        flags = (await self.db.execute(stmt)).scalars().all()
        flag_map = {f.key: f for f in flags}

        target_keys = keys if keys else list(flag_map.keys())
        return {
            k: evaluate_flag_object(flag_map.get(k), key=k, subject_id=subject_id, context=context)
            for k in target_keys
        }
