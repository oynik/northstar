"""Tests for Phase 1 walking skeleton: fixture, budget parser, and FastAPI endpoints."""

from datetime import UTC, datetime

from fastapi.testclient import TestClient

from api.main import app
from core.fixtures import TEXTBOOK_CREATORS
from core.skeleton import (
    DEFAULT_BUDGET_INR,
    build_skeleton_plan,
    compute_approval_record,
    parse_budget_inr,
)

client = TestClient(app)


def test_fixture_has_seven_anonymised_simulated_creators() -> None:
    assert len(TEXTBOOK_CREATORS) == 7
    assert [c.code for c in TEXTBOOK_CREATORS] == [f"C-0{i}" for i in range(1, 8)]
    for creator in TEXTBOOK_CREATORS:
        assert creator.is_test_fixture is True
        assert creator.price_label == "SIMULATED"
        assert creator.views_label == "DATA"


def test_parse_budget_keyword_rules() -> None:
    assert parse_budget_inr("Promote sunscreen with ₹10 lakh").budget_inr == 1_000_000
    assert parse_budget_inr("cut budget to 6L").budget_inr == 600_000
    assert parse_budget_inr("budget is ₹6,00,000 for college launch").budget_inr == 600_000
    assert parse_budget_inr("try 1.5 crore nationwide").budget_inr == 15_000_000
    assert parse_budget_inr("test with Rs 50k").budget_inr == 50_000
    assert parse_budget_inr("spend 10,00,000 on skincare").budget_inr == 1_000_000

    fallback = parse_budget_inr("Promote our sunscreen to college students")
    assert fallback.budget_inr == DEFAULT_BUDGET_INR
    assert fallback.assumed is True


def test_skeleton_plan_respects_budget_and_40_percent_cap() -> None:
    plan = build_skeleton_plan("Sunscreen launch with ₹10 lakh")
    assert plan.is_test_fixture is True
    assert plan.total_spend_inr <= plan.budget_inr
    assert plan.remaining_budget_inr == plan.budget_inr - plan.total_spend_inr
    assert plan.total_posts > 0

    cap = plan.budget_inr * 0.40
    for item in plan.items:
        assert item.spend_inr <= cap
        assert 1 <= item.posts <= 2
        assert item.price_label == "SIMULATED"

    # C-01 costs ₹6,00,000 which exceeds the 40% cap (₹4,00,000) on ₹10 lakh.
    selected_codes = {item.creator_code for item in plan.items}
    assert "C-01" not in selected_codes


def test_skeleton_plan_is_deterministic_and_handles_tiny_budget() -> None:
    p1 = build_skeleton_plan("Launch campaign ₹6 lakh")
    p2 = build_skeleton_plan("Launch campaign ₹6 lakh")
    assert p1 == p2

    tiny = build_skeleton_plan("Tiny test ₹10k")
    assert tiny.total_spend_inr == 0
    assert tiny.total_posts == 0
    assert len(tiny.skipped_creators) == 7


def test_health_plan_and_approve_endpoints() -> None:
    health = client.get("/health")
    assert health.status_code == 200
    h_data = health.json()
    assert h_data["status"] == "ok"
    assert h_data["is_test_fixture"] is True

    resp = client.post(
        "/api/plan",
        json={"sentence": "Promote our sunscreen to college students with ₹10 lakh"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["brief"]["budget_inr"] == 1_000_000
    assert data["brief"]["budget_assumed"] is False
    assert data["plan"]["is_test_fixture"] is True
    assert data["plan"]["total_spend_inr"] <= 1_000_000
    assert "SIMULATED" in data["plan"]["fixture_notice"]
    assert all(item["price_label"] == "SIMULATED" for item in data["plan"]["items"])

    approve = client.post(
        "/api/approve",
        json={"brief": data["brief"], "plan": data["plan"]},
    )
    assert approve.status_code == 200
    rec = approve.json()
    assert rec["approval_id"].startswith("APR-")
    assert len(rec["plan_hash"]) == 64
    assert rec["model_version"] == data["plan"]["model_version"]
    assert rec["is_test_fixture"] is True


def test_approval_hash_is_deterministic() -> None:
    ts = datetime(2026, 12, 31, 9, 0, 0, tzinfo=UTC)
    r1 = compute_approval_record({"budget_inr": 1000}, {"items": []}, approved_at=ts)
    r2 = compute_approval_record({"budget_inr": 1000}, {"items": []}, approved_at=ts)
    assert r1["plan_hash"] == r2["plan_hash"]
    assert r1["approval_id"] == r2["approval_id"]


def test_plan_rejects_empty_sentence() -> None:
    resp = client.post("/api/plan", json={"sentence": ""})
    assert resp.status_code == 422
