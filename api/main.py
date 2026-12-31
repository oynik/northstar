"""FastAPI entrypoint for Phase 1 walking skeleton (stateless, no LLM, fixture data)."""

from __future__ import annotations

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.schemas import (
    ApproveRequest,
    ApproveResponse,
    HealthResponse,
    PlanBrief,
    PlanItemResponse,
    PlanPayload,
    PlanRequest,
    PlanResponse,
    SkippedCreatorResponse,
)
from core.fixtures import TEXTBOOK_FIXTURE_VERSION
from core.skeleton import SKELETON_MODEL_VERSION, build_skeleton_plan, compute_approval_record

FIXTURE_NOTICE = (
    "TEST FIXTURE DATA: Figures come from the 7-creator teaching example in Chapter 15 "
    "of the textbook. Prices are SIMULATED. Trained models arrive in Phase 4."
)


def _get_allowed_origins() -> list[str]:
    raw = os.getenv("ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


def _is_demo_offline() -> bool:
    return os.getenv("DEMO_OFFLINE", "1").strip().lower() in {"1", "true", "yes"}


def create_app() -> FastAPI:
    app = FastAPI(
        title="Northstar API",
        version="0.1.0",
        description="Creator campaign budget co-pilot — Phase 1 walking skeleton.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_get_allowed_origins(),
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type"],
    )

    @app.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            artifact_version=TEXTBOOK_FIXTURE_VERSION,
            demo_offline=_is_demo_offline(),
            is_test_fixture=True,
        )

    @app.post("/api/plan", response_model=PlanResponse)
    def create_plan(payload: PlanRequest) -> PlanResponse:
        skeleton = build_skeleton_plan(payload.sentence)
        assumed = ["goal", "go_live", "topics"]
        if skeleton.budget_assumed:
            assumed.insert(0, "budget_inr")

        brief = PlanBrief(
            sentence=payload.sentence.strip(),
            budget_inr=skeleton.budget_inr,
            budget_assumed=skeleton.budget_assumed,
            matched_budget_text=skeleton.matched_budget_text,
            rules={
                "max_share_per_creator": skeleton.max_share_per_creator,
                "max_posts": skeleton.max_posts_per_creator,
                "second_post_multiplier": skeleton.second_post_multiplier,
            },
            assumed=assumed,
        )
        plan = PlanPayload(
            total_spend_inr=skeleton.total_spend_inr,
            remaining_budget_inr=skeleton.remaining_budget_inr,
            total_expected_views=skeleton.total_expected_views,
            total_posts=skeleton.total_posts,
            items=[
                PlanItemResponse(
                    creator_code=line.creator_code,
                    posts=line.posts,
                    unit_price_inr=line.unit_price_inr,
                    spend_inr=line.spend_inr,
                    recent_median_views=line.recent_median_views,
                    expected_views=line.expected_views,
                    followers=line.followers,
                    engagement_rate=line.engagement_rate,
                    price_label=line.price_label,  # type: ignore[arg-type]
                    views_label=line.views_label,  # type: ignore[arg-type]
                )
                for line in skeleton.items
            ],
            skipped_creators=[SkippedCreatorResponse(**row) for row in skeleton.skipped_creators],
            method="greedy_recent_median_fixture",
            model_version=skeleton.model_version,
            is_test_fixture=skeleton.is_test_fixture,
            fixture_notice=FIXTURE_NOTICE,
        )
        return PlanResponse(brief=brief, plan=plan)

    @app.post("/api/approve", response_model=ApproveResponse)
    def approve_plan(payload: ApproveRequest) -> ApproveResponse:
        model_version = str(payload.plan.get("model_version") or SKELETON_MODEL_VERSION)
        record = compute_approval_record(
            brief=payload.brief,
            plan=payload.plan,
            model_version=model_version,
        )
        return ApproveResponse(**record)

    return app


app = create_app()
