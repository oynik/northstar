"""Stateless FastAPI entrypoint (Phase 7): plan, chat, approve, fastforward, health."""

from __future__ import annotations

import json
import logging
import os
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api.llm import (
    AddExclusionTool,
    ApproveTool,
    ExplainTool,
    SetBudgetTool,
    SetGoalTool,
    WhyNotTool,
    classify_initial_intent,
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
from core.optimise import OptimiseCandidate
from core.service import (
    compute_plan_diff,
    execute_campaign_plan,
    load_active_pool,
    load_artifact_status,
    run_fastforward,
)
from core.skeleton import compute_approval_record
from core.standout import (
    build_tripwires,
    compute_flip_points,
    compute_plan_stability,
    load_leak_report,
)


def _load_dotenv_if_present() -> None:
    """Load local gitignored `.env` via stdlib (skipped during pytest for determinism)."""
    if os.getenv("PYTEST_CURRENT_TEST"):
        return
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.is_file():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv_if_present()

logger = logging.getLogger("northstar.api")
logging.basicConfig(level=logging.INFO, format="%(message)s")

MAX_BODY_BYTES = 262_144  # 256 KB
RATE_WINDOW_S = 60.0


def _get_chat_rate_limit() -> int:
    try:
        return max(1, int(os.getenv("CHAT_RATE_LIMIT", "30")))
    except ValueError:
        return 30


def _require_real_artifacts() -> bool:
    return os.getenv("REQUIRE_ARTIFACTS", "0").strip().lower() in {"1", "true", "yes"}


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
    chat_hits: dict[str, deque[float]] = defaultdict(deque)

    class _PayloadTooLargeError(Exception):
        pass

    class _HardeningASGIMiddleware:
        """Pure ASGI middleware avoiding Starlette BaseHTTPMiddleware request.body() deadlock."""

        def __init__(self, asgi_app: Any) -> None:
            self.app = asgi_app

        async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
            if scope.get("type") != "http":
                await self.app(scope, receive, send)
                return

            start = time.perf_counter()
            method = str(scope.get("method", "GET")).upper()
            path = str(scope.get("path", ""))
            headers = {k.lower(): v for k, v in scope.get("headers") or []}

            async def _send_json(status_code: int, detail: str) -> None:
                resp = JSONResponse(status_code=status_code, content={"detail": detail})
                await resp(scope, receive, send)

            content_length = headers.get(b"content-length")
            if content_length and content_length.isdigit() and int(content_length) > MAX_BODY_BYTES:
                await _send_json(413, "Request payload is too large.")
                return

            if path == "/api/chat" and method == "POST":
                limit = _get_chat_rate_limit()
                now = time.monotonic()
                client = scope.get("client")
                ip = str(client[0]) if client else "unknown"
                bucket = chat_hits[ip]
                while bucket and now - bucket[0] > RATE_WINDOW_S:
                    bucket.popleft()
                if len(bucket) >= limit:
                    await _send_json(429, "Chat rate limit exceeded. Please wait a minute.")
                    return
                bucket.append(now)

            bytes_seen = 0
            response_status = 500
            response_started = False

            async def _bounded_receive() -> dict[str, Any]:
                nonlocal bytes_seen
                msg = await receive()
                if msg.get("type") == "http.request":
                    bytes_seen += len(msg.get("body", b""))
                    if bytes_seen > MAX_BODY_BYTES:
                        raise _PayloadTooLargeError
                return msg

            async def _logging_send(msg: dict[str, Any]) -> None:
                nonlocal response_status, response_started
                if msg.get("type") == "http.response.start":
                    response_status = int(msg.get("status", 200))
                    response_started = True
                await send(msg)

            try:
                await self.app(scope, _bounded_receive, _logging_send)
            except _PayloadTooLargeError:
                if not response_started:
                    await _send_json(413, "Request payload is too large.")
                return
            except Exception:
                logger.error(
                    json.dumps({"event": "unhandled_error", "method": method, "path": path})
                )
                if not response_started:
                    await _send_json(500, "Something went wrong while computing the plan.")
                return

            elapsed_ms = round((time.perf_counter() - start) * 1000.0, 1)
            logger.info(
                json.dumps(
                    {
                        "event": "http_request",
                        "method": method,
                        "path": path,
                        "status": response_status,
                        "elapsed_ms": elapsed_ms,
                    }
                )
            )

    # Register hardening first so CORS wraps outermost (preserving CORS headers on 413/429/500).
    app.add_middleware(_HardeningASGIMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_get_allowed_origins(),
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type"],
    )

    @app.get("/health", response_model=HealthResponse)
    def health() -> Any:
        status = load_artifact_status()
        if _require_real_artifacts() and not status["has_real_artifacts"]:
            return JSONResponse(
                status_code=503,
                content={"status": "missing_artifacts", "detail": "Real artifacts required."},
            )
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
            compiled_text = payload.sentence.strip()
            if payload.force_plan:
                prior_user = [
                    str(t.get("text", "")).strip()
                    for t in (payload.history or [])[-6:]
                    if t.get("role") == "user" and str(t.get("text", "")).strip()
                ]
                compiled_text = " ".join([*prior_user, compiled_text]).strip()
            else:
                intent, text_out, used_fb = classify_initial_intent(
                    payload.sentence, history=payload.history
                )
                if intent == "chat":
                    return {
                        "intent": "chat",
                        "brief": None,
                        "plan": None,
                        "range": None,
                        "flags": [],
                        "ledger": {},
                        "question": None,
                        "price_of_caution": None,
                        "explanation": text_out,
                        "chat_reply": text_out,
                        "firewall_ok": True,
                        "used_fallback": used_fb,
                    }
                if text_out:
                    compiled_text = text_out
            brief = parse_sentence_to_brief(compiled_text)
        else:
            raise HTTPException(
                status_code=422, detail="Provide either a non-empty 'sentence' or a 'brief'."
            )
        return {"intent": "plan", **execute_campaign_plan(brief)}

    @app.post("/api/chat")
    def chat(payload: ChatRequest) -> dict[str, Any]:
        old_brief = _normalise_brief(payload.brief)
        before_result = execute_campaign_plan(old_brief)
        new_brief = _normalise_brief(dict(old_brief))
        new_brief["forced_in"] = list(old_brief.get("forced_in", []))
        new_brief["forced_out"] = list(old_brief.get("forced_out", []))
        new_brief["avoid"] = list(old_brief.get("avoid", []))
        new_brief["assumed"] = list(old_brief.get("assumed", []))

        current_budget = int(old_brief.get("budget_inr", 0) or 0) or None
        tool_call, used_fallback = route_message(payload.message, current_budget_inr=current_budget)
        why_not_code: str | None = None
        custom_question: str | None = None
        budget_change_note: str | None = None
        action_name = tool_call.tool

        if isinstance(tool_call, SetBudgetTool):
            old_budget_val = int(old_brief.get("budget_inr", 0) or 0)
            new_brief["budget_inr"] = tool_call.budget_inr
            new_brief["budget_assumed"] = False
            new_brief["assumed"] = [a for a in new_brief["assumed"] if a != "budget_inr"]
            budget_change_note = f"{old_budget_val}:{tool_call.budget_inr}"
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
                "chat_reply": "Plan approved and saved with a SHA-256 verification hash.",
                "diff": {"changed": False, "creators": [], "spend_delta_inr": 0},
                "approval": approval,
                "used_fallback": used_fallback,
            }
        elif isinstance(tool_call, ExplainTool):
            custom_question = tool_call.question or payload.message

        after_result = execute_campaign_plan(
            new_brief,
            why_not_code=why_not_code,
            custom_question=custom_question,
        )
        diff = compute_plan_diff(before_result.get("plan"), after_result.get("plan"))
        if budget_change_note and after_result.get("plan") is not None:
            from core.ledger import format_inr, format_views_compact

            old_b_str, new_b_str = budget_change_note.split(":")
            after_plan = after_result["plan"]
            after_rng = after_result.get("range") or {}
            p50_fmt = format_views_compact(after_rng.get("p50", after_plan["total_expected_views"]))
            after_result["chat_reply"] = (
                f"• Budget updated: {format_inr(int(old_b_str))} → {format_inr(int(new_b_str))}\n"
                f"• Re-solved lineup: {len(after_plan['items'])} creators · "
                f"{after_plan['total_posts']} posts ({format_inr(after_plan['total_spend_inr'])} "
                "SIMULATED)\n"
                f"• Expected reach: {p50_fmt} "
                f"(range {format_views_compact(after_rng.get('p10', 0))} to "
                f"{format_views_compact(after_rng.get('p90', 0))})"
            )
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

    @app.post("/api/standout")
    def standout(payload: dict[str, Any]) -> dict[str, Any]:
        brief = _normalise_brief(payload.get("brief") or {})
        n_worlds = max(15, min(300, int(payload.get("n_worlds", 300))))
        plan_result = execute_campaign_plan(brief)
        plan = plan_result.get("plan")
        if not plan:
            return {"stability": None, "flip_points": [], "tripwires": []}

        cards, prices, _labels, followers, _targets, _has_real, _ver = load_active_pool(brief)
        cands = [
            OptimiseCandidate(
                code=c.creator_code,
                price_inr=prices[c.creator_code],
                p50_views=c.p50_views,
                p25_views=c.p25_views,
                like_rate=c.like_rate,
                p10_views=c.p10_views,
                p90_views=c.p90_views,
            )
            for c in cards
        ]
        subs_map = {code: float(val) for code, val in followers.items()}
        usual_map = {c.creator_code: float(c.p50_views) for c in cards}
        rules = brief.get("rules") or {}
        cap = float(rules.get("max_share_per_creator", 0.40))
        second_mult = float(rules.get("second_post_multiplier", 0.80))
        goal = str(brief.get("goal", "reach"))

        stability = compute_plan_stability(
            candidates=cands,
            subs_by_code=subs_map,
            usual_by_code=usual_map,
            budget_inr=int(brief["budget_inr"]),
            goal=goal,  # type: ignore[arg-type]
            cap=cap,
            n_worlds=n_worlds,
            second_post_multiplier=second_mult,
        )
        flip_points = compute_flip_points(
            candidates=cands,
            budget_inr=int(brief["budget_inr"]),
            goal=goal,  # type: ignore[arg-type]
            cap=cap,
            forced_in=brief.get("forced_in") or (),
            forced_out=brief.get("forced_out") or (),
            second_post_multiplier=second_mult,
        )
        tripwires = build_tripwires(plan.get("items") or [])
        return {
            "stability": stability,
            "flip_points": flip_points,
            "tripwires": tripwires,
        }

    @app.get("/api/leak-report")
    def leak_report() -> dict[str, Any]:
        return load_leak_report()

    return app


app = create_app()
