"""Phase 7 tests: number firewall, guarded tools, ask-when-it-matters, full offline journey."""

from __future__ import annotations

from fastapi.testclient import TestClient

from api.llm import (
    AddExclusionTool,
    ApproveTool,
    SetBudgetTool,
    SetGoalTool,
    WhyNotTool,
    route_message_keyword,
)
from api.main import app
from core.ledger import Ledger, validate_and_render

client = TestClient(app)


def test_number_firewall_blocks_digits_words_and_unknown_ids() -> None:
    ledger = Ledger()
    f1 = ledger.add("spend", "Spend", 1_000_000, "₹10,00,000", "SIMULATED", "Optimiser")
    f2 = ledger.add("views", "Views", 1_294_000, "1.29M", "MODEL", "Forecast")
    fallback = f"Spend is {{{{{f1}}}}} for {{{{{f2}}}}} expected views."

    # Valid template passes and fills exact ledger strings.
    ok = validate_and_render(
        f"Plan uses {{{{{f1}}}}} for {{{{{f2}}}}} views.", ledger, fallback_template=fallback
    )
    assert ok.accepted is True
    assert ok.used_fallback is False
    assert "₹10,00,000" in ok.text and "1.29M" in ok.text

    # Stray digits rejected.
    bad_digits = validate_and_render("This costs 50000 more.", ledger, fallback_template=fallback)
    assert bad_digits.accepted is False
    assert bad_digits.used_fallback is True

    # Number words & multipliers rejected ("double", "half", "twice", "percent").
    for phrase in (
        "This will double your reach.",
        "It cuts spend in half.",
        "Expected views are twice the median.",
        "We cap spend at forty percent.",
        "Budget is ten lakh.",
    ):
        res = validate_and_render(phrase, ledger, fallback_template=fallback)
        assert res.accepted is False, f"Firewall should reject: {phrase}"
        assert res.used_fallback is True
        assert res.text == ok.text.replace("Plan uses", "Spend is").replace(
            "views.", "expected views."
        )

    # Unknown ledger ID rejected.
    bad_id = validate_and_render("Spend is {{f999}}.", ledger, fallback_template=fallback)
    assert bad_id.accepted is False
    assert bad_id.used_fallback is True
    assert "Unknown ledger ID" in (bad_id.rejection_reason or "")


def test_keyword_tool_router_validates_all_six_tools() -> None:
    assert isinstance(route_message_keyword("Why not C-01?"), WhyNotTool)
    assert route_message_keyword("Why not C-01?").creator_code == "C-01"
    assert isinstance(route_message_keyword("Cut budget to ₹6 lakh"), SetBudgetTool)
    assert route_message_keyword("Cut budget to ₹6 lakh").budget_inr == 600_000
    assert isinstance(route_message_keyword("play safer"), SetGoalTool)
    assert route_message_keyword("play safer").goal == "safer"
    assert isinstance(route_message_keyword("exclude C-02"), AddExclusionTool)
    assert route_message_keyword("exclude C-02").creator_code == "C-02"
    assert isinstance(route_message_keyword("avoid political"), AddExclusionTool)
    assert isinstance(route_message_keyword("approve this plan"), ApproveTool)


def test_full_journey_passes_with_demo_offline(monkeypatch) -> None:
    monkeypatch.setenv("DEMO_OFFLINE", "1")
    monkeypatch.delenv("LLM_API_KEY", raising=False)

    # 1. Health
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["demo_offline"] is True

    # 2. Initial plan from one sentence (PuLP exact 1,294k textbook optimal!)
    plan_resp = client.post(
        "/api/plan",
        json={"sentence": "Promote our sunscreen to college students with ₹10 lakh"},
    )
    assert plan_resp.status_code == 200
    data = plan_resp.json()
    assert data["plan"]["total_spend_inr"] == 1_000_000
    assert data["plan"]["total_expected_views"] == 1_294_000
    assert data["range"]["plain_label"] == "8 times in 10"
    assert len(data["ledger"]) > 0
    assert data["firewall_ok"] is True
    # Ask-only-when-it-matters: textbook fixture differs by >5% between reach and engagement.
    assert data["question"] is not None
    assert data["question"]["engagement_loss_ratio"] >= 0.05

    # 3. Chat: "Why not C-01?" -> exact 184k views lost
    wn_resp = client.post(
        "/api/chat",
        json={"brief": data["brief"], "message": "Why not C-01?"},
    )
    assert wn_resp.status_code == 200
    wn = wn_resp.json()
    assert wn["action"] == "why_not"
    assert wn["used_fallback"] is True
    assert wn["plan"]["why_not"]["feasible"] is True
    assert wn["plan"]["why_not"]["value_lost"] == 184_000.0
    assert wn["firewall_ok"] is True

    # 4. Chat: "Cut budget to ₹6 lakh" -> exact 830k optimal plan + diff
    cut_resp = client.post(
        "/api/chat",
        json={"brief": data["brief"], "message": "Cut budget to ₹6 lakh"},
    )
    assert cut_resp.status_code == 200
    cut = cut_resp.json()
    assert cut["action"] == "set_budget"
    assert cut["new_brief"]["budget_inr"] == 600_000
    assert cut["plan"]["total_expected_views"] == 830_000
    assert cut["diff"]["changed"] is True
    assert cut["diff"]["spend_delta_inr"] == -400_000

    # 5. Approve
    approve_resp = client.post(
        "/api/approve",
        json={"brief": cut["new_brief"], "plan": cut["plan"]},
    )
    assert approve_resp.status_code == 200
    rec = approve_resp.json()
    assert rec["approval_id"].startswith("APR-")

    # 6. Fast-forward includes mandatory organic disclaimer
    ff_resp = client.post(
        "/api/fastforward",
        json={"plan": cut["plan"], "brief": cut["new_brief"]},
    )
    assert ff_resp.status_code == 200
    ff = ff_resp.json()
    assert ff["disclaimer"] == "These are organic uploads, not sponsored posts."
