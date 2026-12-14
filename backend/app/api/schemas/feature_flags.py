"""
Personal AI OS - Feature Flag Schemas
"""
from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field


class FeatureFlagCreateRequest(BaseModel):
    key: str = Field(..., min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9_.\-]+$")
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    enabled: bool = False
    rollout_percentage: int = Field(default=0, ge=0, le=100)
    allowed_users: List[str] = Field(default_factory=list)
    blocked_users: List[str] = Field(default_factory=list)
    rules: Dict[str, Any] = Field(default_factory=dict)
    variants: Dict[str, Any] = Field(default_factory=dict)


class FeatureFlagUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    description: Optional[str] = None
    enabled: Optional[bool] = None
    rollout_percentage: Optional[int] = Field(default=None, ge=0, le=100)
    allowed_users: Optional[List[str]] = None
    blocked_users: Optional[List[str]] = None
    rules: Optional[Dict[str, Any]] = None
    variants: Optional[Dict[str, Any]] = None


class FeatureFlagResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    key: str
    name: str
    description: Optional[str] = None
    enabled: bool
    rollout_percentage: int
    allowed_users: List[str]
    blocked_users: List[str]
    rules: Dict[str, Any]
    variants: Dict[str, Any]
    created_at: datetime
    updated_at: datetime


class FeatureFlagEvaluateRequest(BaseModel):
    subject_id: Optional[str] = None
    context: Dict[str, Any] = Field(default_factory=dict)
    keys: Optional[List[str]] = None


class FeatureFlagEvaluationResult(BaseModel):
    key: str
    enabled: bool
    reason: str
    bucket: Optional[int] = None
    variants: Dict[str, Any] = Field(default_factory=dict)


class FeatureFlagBulkEvaluationResponse(BaseModel):
    subject_id: Optional[str] = None
    results: Dict[str, FeatureFlagEvaluationResult]
