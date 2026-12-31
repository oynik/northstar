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

    # Balanced topic pool surfaces both requested niches for sunscreen + college students.
    topics_selected = {item["topic"] for item in items}
    assert "Skincare" in topics_selected and "College life" in topics_selected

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
