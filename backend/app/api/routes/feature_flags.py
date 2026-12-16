"""
Personal AI OS - Feature Flags & Dynamic Rollout Routes
"""
from typing import List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db
from app.services.feature_flag_service import FeatureFlagService
from app.api.schemas.feature_flags import (
    FeatureFlagBulkEvaluationResponse,
    FeatureFlagCreateRequest,
    FeatureFlagEvaluateRequest,
    FeatureFlagEvaluationResult,
    FeatureFlagResponse,
    FeatureFlagUpdateRequest,
)

router = APIRouter(prefix="/api/feature-flags", tags=["Feature Flags"])


@router.post("", response_model=FeatureFlagResponse, status_code=201)
async def create_feature_flag(
    body: FeatureFlagCreateRequest,
    db: AsyncSession = Depends(get_db),
):
    """Create a new feature flag."""
    svc = FeatureFlagService(db)
    try:
        return await svc.create_flag(**body.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.get("", response_model=List[FeatureFlagResponse])
async def list_feature_flags(db: AsyncSession = Depends(get_db)):
    """List all configured feature flags."""
    svc = FeatureFlagService(db)
    return await svc.list_flags()


@router.post("/evaluate", response_model=FeatureFlagBulkEvaluationResponse)
async def evaluate_all_feature_flags(
    body: FeatureFlagEvaluateRequest = FeatureFlagEvaluateRequest(),
    db: AsyncSession = Depends(get_db),
):
    """Evaluate all (or selected) feature flags for a subject and context."""
    svc = FeatureFlagService(db)
    results = await svc.evaluate_all(
        subject_id=body.subject_id,
        context=body.context,
        keys=body.keys,
    )
    return FeatureFlagBulkEvaluationResponse(subject_id=body.subject_id, results=results)


@router.get("/{key}", response_model=FeatureFlagResponse)
async def get_feature_flag(key: str, db: AsyncSession = Depends(get_db)):
    """Retrieve a feature flag by its key."""
    svc = FeatureFlagService(db)
    flag = await svc.get_flag(key)
    if not flag:
        raise HTTPException(status_code=404, detail="Feature flag not found")
    return flag


@router.patch("/{key}", response_model=FeatureFlagResponse)
async def update_feature_flag(
    key: str,
    body: FeatureFlagUpdateRequest,
    db: AsyncSession = Depends(get_db),
):
    """Update a feature flag (toggle, rollout percentage, targeting rules, variants)."""
    svc = FeatureFlagService(db)
    flag = await svc.update_flag(key, **body.model_dump(exclude_unset=True))
    if not flag:
        raise HTTPException(status_code=404, detail="Feature flag not found")
    return flag


@router.delete("/{key}")
async def delete_feature_flag(key: str, db: AsyncSession = Depends(get_db)):
    """Delete a feature flag."""
    svc = FeatureFlagService(db)
    deleted = await svc.delete_flag(key)
    if not deleted:
        raise HTTPException(status_code=404, detail="Feature flag not found")
    return {"deleted": True, "key": key}


@router.post("/{key}/evaluate", response_model=FeatureFlagEvaluationResult)
async def evaluate_feature_flag(
    key: str,
    body: FeatureFlagEvaluateRequest = FeatureFlagEvaluateRequest(),
    db: AsyncSession = Depends(get_db),
):
    """Evaluate a single feature flag for a subject and context."""
    svc = FeatureFlagService(db)
    return await svc.evaluate(key, subject_id=body.subject_id, context=body.context)
