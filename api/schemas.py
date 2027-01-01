"""Pydantic request and response schemas for the Northstar API (Phase 7)."""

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
    sentence: str | None = Field(
        default=None,
        min_length=1,
        max_length=500,
        description="Plain-language campaign goal including budget.",
    )
    brief: dict[str, Any] | None = Field(
        default=None,
        description="Existing campaign brief JSON for stateless re-planning.",
    )
    history: list[dict[str, str]] | None = Field(
        default=None,
        description="Optional prior pre-plan chat turns ({role, text}) for multi-turn scoping.",
    )
    force_plan: bool = Field(
        default=False,
        description="When true, compile history + sentence directly into a campaign plan.",
    )


class ChatRequest(BaseModel):
    brief: dict[str, Any]
    message: str = Field(..., min_length=1, max_length=500)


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


class FastForwardRequest(BaseModel):
    plan: dict[str, Any]
    brief: dict[str, Any] | None = None
