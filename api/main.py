"""Stateless FastAPI entrypoint (Phase 7): plan, chat, approve, fastforward, health."""

from __future__ import annotations

import os
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from api.llm import (
    AddExclusionTool,
    ApproveTool,
    ExplainTool,
    SetBudgetTool,
    SetGoalTool,
    WhyNotTool,
    is_demo_offline,
    parse_sentence_to_brief,
    route_message,
)
from api.schemas import (
    ApproveRequest,
    ApproveResponse,
    ChatRequest,
    FastForwardRequest,
    HealthResponse,
    PlanRequest,
)
from core.service import (
    compute_plan_diff,
    execute_campaign_plan,
    load_artifact_status,
    run_fastforward,
)
from core.skeleton import compute_approval_record


def _get_allowed_origins() -> list[str]:
    raw = os.getenv("ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


def _normalise_brief(brief: dict[str, Any]) -> dict[str, Any]:
    out = dict(brief)
    out.setdefault("product", "campaign product")
    out.setdefault("audience", "general audience")
    out.setdefault("budget_inr", 1_000_000)
    out.setdefault("goal", "reach")
    out.setdefault("topics", ["skincare", "college_life"])
    out.setdefault("avoid", [])
    out.setdefault("go_live", "2019-04-22")
    out.setdefault("price_model", "mixed")
    out.setdefault("price_overrides", {})
    out.setdefault(
        "rules",
        {
            "max_share_per_creator": 0.40,
            "max_posts": 2,
            "second_post_multiplier": 0.80,
        },
    )
    out.setdefault("forced_in", [])
    out.setdefault("forced_out", [])
    out.setdefault("assumed", [])
    return out


def create_app() -> FastAPI:
    app = FastAPI(
        title="Northstar API",
        version="0.7.0",
        description="Creator campaign budget co-pilot — stateless decision engine & guarded API.",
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
        status = load_artifact_status()
        return HealthResponse(
            status="ok",
            artifact_version=status["artifact_version"],
            demo_offline=is_demo_offline(),
            is_test_fixture=status["is_test_fixture"],
        )

    @app.post("/api/plan")
    def create_plan(payload: PlanRequest) -> dict[str, Any]:
        if payload.brief is not None:
            brief = _normalise_brief(payload.brief)
        elif payload.sentence is not None and payload.sentence.strip():
            brief = parse_sentence_to_brief(payload.sentence)
        else:
            raise HTTPException(
                status_code=422, detail="Provide either a non-empty 'sentence' or a 'brief'."
            )
        return execute_campaign_plan(brief)

    @app.post("/api/chat")
    def chat(payload: ChatRequest) -> dict[str, Any]:
        old_brief = _normalise_brief(payload.brief)
        before_result = execute_campaign_plan(old_brief)
        new_brief = _normalise_brief(dict(old_brief))
        new_brief["forced_in"] = list(old_brief.get("forced_in", []))
        new_brief["forced_out"] = list(old_brief.get("forced_out", []))
        new_brief["avoid"] = list(old_brief.get("avoid", []))
        new_brief["assumed"] = list(old_brief.get("assumed", []))

        tool_call, used_fallback = route_message(payload.message)
        why_not_code: str | None = None
        action_name = tool_call.tool

        if isinstance(tool_call, SetBudgetTool):
            new_brief["budget_inr"] = tool_call.budget_inr
            new_brief["budget_assumed"] = False
            new_brief["assumed"] = [a for a in new_brief["assumed"] if a != "budget_inr"]
        elif isinstance(tool_call, SetGoalTool):
            new_brief["goal"] = tool_call.goal
            new_brief["assumed"] = [a for a in new_brief["assumed"] if a != "goal"]
        elif isinstance(tool_call, WhyNotTool):
            why_not_code = tool_call.creator_code
        elif isinstance(tool_call, AddExclusionTool):
            if tool_call.creator_code and tool_call.creator_code not in new_brief["forced_out"]:
                new_brief["forced_out"].append(tool_call.creator_code)
                new_brief["forced_in"] = [
                    c for c in new_brief["forced_in"] if c != tool_call.creator_code
                ]
            if tool_call.term and tool_call.term not in new_brief["avoid"]:
                new_brief["avoid"].append(tool_call.term)
        elif isinstance(tool_call, ApproveTool):
            approval = None
            if before_result.get("plan") is not None:
                model_version = str(before_result["plan"].get("model_version", "fixture-pulp-v0.7"))
                approval = compute_approval_record(
                    brief=new_brief,
                    plan=before_result["plan"],
                    model_version=model_version,
                )
            return {
                "action": action_name,
                "new_brief": new_brief,
                **before_result,
                "diff": {"changed": False, "creators": [], "spend_delta_inr": 0},
                "approval": approval,
                "used_fallback": used_fallback,
            }
        elif isinstance(tool_call, ExplainTool):
            pass

        after_result = execute_campaign_plan(new_brief, why_not_code=why_not_code)
        diff = compute_plan_diff(before_result.get("plan"), after_result.get("plan"))
        return {
            "action": action_name,
            "new_brief": new_brief,
            **after_result,
            "diff": diff,
            "approval": None,
            "used_fallback": used_fallback or after_result.get("used_fallback", False),
        }

    @app.post("/api/approve", response_model=ApproveResponse)
    def approve_plan(payload: ApproveRequest) -> ApproveResponse:
        model_version = str(payload.plan.get("model_version") or "fixture-pulp-v0.7")
        record = compute_approval_record(
            brief=payload.brief,
            plan=payload.plan,
            model_version=model_version,
        )
        return ApproveResponse(**record)

    @app.post("/api/fastforward")
    def fastforward(payload: FastForwardRequest) -> dict[str, Any]:
        return run_fastforward(payload.plan)

    return app


app = create_app()
