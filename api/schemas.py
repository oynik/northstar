"""Pydantic request and response schemas for the Phase 1 skeleton API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

ProvenanceBadge = Literal["MODEL", "DATA", "MANAGER", "SIMULATED"]


class HealthResponse(BaseModel):
    status: Literal["ok"]
    artifact_version: str
    demo_offline: bool
    is_test_fixture: bool


class PlanRequest(BaseModel):
    sentence: str = Field(
        ...,
        min_length=1,
        max_length=500,
        description="Plain-language campaign goal including budget, e.g. '₹10 lakh sunscreen'.",
    )


class PlanBrief(BaseModel):
    sentence: str
    budget_inr: int
    budget_assumed: bool
    matched_budget_text: str | None = None
    rules: dict[str, float | int]
    assumed: list[str]


class PlanItemResponse(BaseModel):
    creator_code: str
    posts: int
    unit_price_inr: int
    spend_inr: int
    recent_median_views: int
    expected_views: int
    followers: int
    engagement_rate: float
    price_label: ProvenanceBadge
    views_label: ProvenanceBadge


class SkippedCreatorResponse(BaseModel):
    creator_code: str
    unit_price_inr: int
    recent_median_views: int
    reason: str
    price_label: ProvenanceBadge


class PlanPayload(BaseModel):
    total_spend_inr: int
    remaining_budget_inr: int
    total_expected_views: int
    total_posts: int
    items: list[PlanItemResponse]
    skipped_creators: list[SkippedCreatorResponse]
    method: str
    model_version: str
    is_test_fixture: bool
    fixture_notice: str


class PlanResponse(BaseModel):
    brief: PlanBrief
    plan: PlanPayload


class ApproveRequest(BaseModel):
    brief: dict[str, Any]
    plan: dict[str, Any]


class ApproveResponse(BaseModel):
    approval_id: str
    plan_hash: str
    model_version: str
    approved_at: str
    is_test_fixture: bool
    storage_note: str
    brief: dict[str, Any]
    plan: dict[str, Any]
