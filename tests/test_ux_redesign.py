"""Tests for the AI-native co-pilot redesign: rich reasoning, balanced pool, and custom Q&A."""

from __future__ import annotations

from fastapi.testclient import TestClient

from api.main import create_app


def test_real_pool_balanced_rich_reasoning_and_custom_qa(monkeypatch) -> None:
    monkeypatch.setenv("USE_FIXTURE", "0")
    monkeypatch.setenv("DEMO_OFFLINE", "1")
    client = TestClient(create_app())

    plan_resp = client.post(
        "/api/plan",
        json={"sentence": "We are launching a sunscreen for college students and have ₹10 lakh"},
    )
    assert plan_resp.status_code == 200
    data = plan_resp.json()
    items = data["plan"]["items"]
    assert len(items) >= 3
    assert data["understood_summary"]

    # Every selected creator carries niche, format, tier, confidence, and plain-English story.
    for item in items:
        assert item["topic"]
        assert item["format"]
        assert item["tier"] in {"Large", "Mid-tier", "Rising"}
        assert item["confidence_label"]
        assert item["reasoning_story"]
        assert "reasoning_aspects" in item
        assert item["topic"] in item["reasoning_story"]

    # Brand-first clean lineup: zero flagged picks in primary plan (risky creators held out).
    assert len(data["selected_flags"]) == 0
    assert all(item["audit_status"] == "No flags" for item in items)
    assert data["pool_flagged_count"] > 0

    # Closest alternatives capped at 3 (no 27-row wall).
    alts = data["plan"]["closest_alternatives"]
    assert 1 <= len(alts) <= 3

    # Custom question 1: niche & format question MUST answer directly (no boilerplate).
    q_niche = client.post(
        "/api/chat",
        json={
            "brief": data["brief"],
            "message": "Why did you pick these creators and what is their content niche?",
        },
    )
    assert q_niche.status_code == 200
    qn = q_niche.json()
    assert qn["action"] == "explain"
    assert qn["diff"]["changed"] is False
    assert "content niche" in qn["chat_reply"].lower()
    assert items[0]["creator_code"] in qn["chat_reply"]
    assert items[0]["topic"] in qn["chat_reply"]

    # Custom question 2: "Why not the biggest creator?"
    q_big = client.post(
        "/api/chat",
        json={"brief": data["brief"], "message": "Why not the biggest creator?"},
    )
    assert q_big.status_code == 200
    qb = q_big.json()
    assert qb["action"] == "explain"
    assert "biggest creator left out" in qb["chat_reply"].lower()

    # Custom question 3: Compare two creators
    first = items[0]["creator_code"]
    second = alts[0]["creator_code"]
    q_cmp = client.post(
        "/api/chat",
        json={"brief": data["brief"], "message": f"Compare {first} vs {second}"},
    )
    assert q_cmp.status_code == 200
    qc = q_cmp.json()
    assert qc["action"] == "explain"
    assert first in qc["chat_reply"] and second in qc["chat_reply"]

    # Custom question 4: Safety check never uses accusatory words
    q_safe = client.post(
        "/api/chat",
        json={"brief": data["brief"], "message": "Are these creators safe and trustworthy?"},
    )
    assert q_safe.status_code == 200
    qs = q_safe.json()
    assert "worth checking" in qs["chat_reply"].lower()
    assert "robust z" not in qs["chat_reply"].lower()
    assert "no flags" not in qs["chat_reply"].lower() or "selected" in qs["chat_reply"].lower()

    # Why-not click keeps main plan `explanation` intact while putting direct answer in `chat_reply`
    wn_resp = client.post(
        "/api/chat",
        json={"brief": data["brief"], "message": f"Why not {second}?"},
    )
    assert wn_resp.status_code == 200
    wn = wn_resp.json()
    assert wn["action"] == "why_not"
    assert "Allocated" in wn["explanation"]
    assert f"Why not {second}" in wn["chat_reply"]
    # Indian rupee formatting (no Western ₹1,075,000 pattern)
    assert "₹1," not in wn["chat_reply"] or len(wn["chat_reply"].split("₹1,")[1].split(" ")[0]) != 7


def test_budget_change_commands_actually_resolve_plan(monkeypatch) -> None:
    monkeypatch.setenv("USE_FIXTURE", "0")
    monkeypatch.setenv("DEMO_OFFLINE", "1")
    client = TestClient(create_app())

    base = client.post(
        "/api/plan",
        json={"sentence": "Product for students with ₹3 lakh budget"},
    ).json()
    assert base["brief"]["budget_inr"] == 300_000

    # Polite question phrasing with absolute amount
    r1 = client.post(
        "/api/chat",
        json={"brief": base["brief"], "message": "Can you reduce the budget to 2 lakh?"},
    ).json()
    assert r1["action"] == "set_budget"
    assert r1["new_brief"]["budget_inr"] == 200_000
    assert r1["plan"]["total_spend_inr"] <= 200_000
    assert "₹2,00,000" in r1["chat_reply"]

    # Relative rupee reduction
    r2 = client.post(
        "/api/chat",
        json={"brief": base["brief"], "message": "reduce the budget by 1 lakh"},
    ).json()
    assert r2["action"] == "set_budget"
    assert r2["new_brief"]["budget_inr"] == 200_000
    assert r2["plan"]["total_spend_inr"] <= 200_000

    # Halve phrasing
    r3 = client.post(
        "/api/chat",
        json={"brief": base["brief"], "message": "cut the budget in half"},
    ).json()
    assert r3["action"] == "set_budget"
    assert r3["new_brief"]["budget_inr"] == 150_000
    assert r3["plan"]["total_spend_inr"] <= 150_000

    # Bare integer phrasing
    r4 = client.post(
        "/api/chat",
        json={"brief": base["brief"], "message": "reduce budget to 250000"},
    ).json()
    assert r4["action"] == "set_budget"
    assert r4["new_brief"]["budget_inr"] == 250_000
    assert r4["plan"]["total_spend_inr"] <= 250_000

    # Percentage reduction
    r5 = client.post(
        "/api/chat",
        json={"brief": base["brief"], "message": "lower budget by 20%"},
    ).json()
    assert r5["action"] == "set_budget"
    assert r5["new_brief"]["budget_inr"] == 240_000

    # Incomplete request asks clearly instead of dumping a breakdown
    r6 = client.post(
        "/api/chat",
        json={"brief": base["brief"], "message": "reduce the budget"},
    ).json()
    assert r6["action"] == "explain"
    assert "what amount would you like" in r6["chat_reply"].lower()

    # "Where does the money go?" returns percentage split
    r7 = client.post(
        "/api/chat",
        json={"brief": base["brief"], "message": "Where does the money go?"},
    ).json()
    assert r7["action"] == "explain"
    assert "budget split" in r7["chat_reply"].lower()
    assert "%" in r7["chat_reply"]

    # Monotonic reach ladder & immutable simulated prices across budgets
    p200 = client.post(
        "/api/plan", json={"sentence": "Product for students with ₹2 lakh budget"}
    ).json()
    p600 = client.post(
        "/api/plan", json={"sentence": "Product for students with ₹6 lakh budget"}
    ).json()
    p1000 = client.post(
        "/api/plan", json={"sentence": "Product for students with ₹10 lakh budget"}
    ).json()
    assert (
        p200["range"]["p50"] < base["range"]["p50"] < p600["range"]["p50"] < p1000["range"]["p50"]
    )

    prices_300 = {i["creator_code"]: i["unit_price_inr"] for i in base["plan"]["items"]}
    prices_1000 = {i["creator_code"]: i["unit_price_inr"] for i in p1000["plan"]["items"]}
    for code in set(prices_300) & set(prices_1000):
        assert prices_300[code] == prices_1000[code]

    # Rising standouts answerable directly
    r8 = client.post(
        "/api/chat",
        json={"brief": p1000["brief"], "message": "Are there any rising creators in this plan?"},
    ).json()
    assert r8["action"] == "explain"
    assert "rising" in r8["chat_reply"].lower()


def test_greetings_do_not_generate_fake_plans(monkeypatch) -> None:
    monkeypatch.setenv("USE_FIXTURE", "0")
    monkeypatch.setenv("DEMO_OFFLINE", "1")
    client = TestClient(create_app())

    for greeting in ("hi", "Hello!", "what can you do?", "thanks"):
        resp = client.post("/api/plan", json={"sentence": greeting})
        assert resp.status_code == 200
        body = resp.json()
        assert body["intent"] == "chat"
        assert body["plan"] is None
        assert body["brief"] is None
        assert body["chat_reply"]

    # Real brief still returns intent="plan" and builds a real plan
    real = client.post(
        "/api/plan",
        json={"sentence": "Launch sunscreen for college students with ₹10 lakh"},
    ).json()
    assert real["intent"] == "plan"
    assert real["plan"] is not None

    # Greeting inside /api/chat stays friendly without dumping a creator list
    chat_hi = client.post(
        "/api/chat",
        json={"brief": real["brief"], "message": "hi"},
    ).json()
    assert chat_hi["action"] == "explain"
    assert "live above" in chat_hi["chat_reply"].lower()


def test_multiturn_preplan_history_compiles_into_plan(monkeypatch) -> None:
    monkeypatch.setenv("USE_FIXTURE", "0")
    monkeypatch.setenv("DEMO_OFFLINE", "1")
    client = TestClient(create_app())

    resp = client.post(
        "/api/plan",
        json={
            "sentence": "yes, for college students with ₹5 lakh budget",
            "history": [
                {"role": "user", "text": "we are launching stickers"},
                {"role": "assistant", "text": "Who is it for and what budget?"},
            ],
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["intent"] == "plan"
    assert body["brief"]["budget_inr"] == 500_000
    assert body["plan"] is not None

    forced = client.post(
        "/api/plan",
        json={
            "sentence": "build it",
            "history": [{"role": "user", "text": "sunscreen for students ₹4 lakh"}],
            "force_plan": True,
        },
    )
    assert forced.status_code == 200
    fb = forced.json()
    assert fb["intent"] == "plan"
    assert fb["brief"]["budget_inr"] == 400_000
