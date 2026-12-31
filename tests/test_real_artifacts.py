"""End-to-end verification tests against the real exported YouNiverse artifacts."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from api.main import create_app

ROOT = Path(__file__).resolve().parent.parent
ARTIFACTS = ROOT / "artifacts"


def test_real_artifacts_present_and_privacy_clean() -> None:
    assert (ARTIFACTS / "candidates.parquet").is_file()
    assert (ARTIFACTS / "actuals.parquet").is_file()
    assert (ARTIFACTS / "eval_report.json").is_file()
    assert (ARTIFACTS / "leak_report.json").is_file()
    assert (ARTIFACTS / "model_card.md").is_file()
    assert (ARTIFACTS / "backtest_report.json").is_file()

    eval_report = json.loads((ARTIFACTS / "eval_report.json").read_text(encoding="utf-8"))
    assert eval_report["beats_recent_median"] is True
    assert eval_report["beats_recent_mean"] is True
    assert eval_report["n_test"] == 222_545
    assert 0.70 <= eval_report["coverage"] <= 0.90

    leak_report = json.loads((ARTIFACTS / "leak_report.json").read_text(encoding="utf-8"))
    assert leak_report["all_automated_checks_passed"] is True
    assert leak_report["checks"]["cutoff_perturbation_identical"] is True


def test_live_api_serves_real_youniverse_creators_and_fastforward(monkeypatch) -> None:
    monkeypatch.setenv("USE_FIXTURE", "0")
    monkeypatch.setenv("DEMO_OFFLINE", "1")
    client = TestClient(create_app())

    health = client.get("/health")
    assert health.status_code == 200
    h = health.json()
    assert h["is_test_fixture"] is False
    assert h["artifact_version"] == "youniverse-lgb-4.6.0"

    plan_resp = client.post(
        "/api/plan",
        json={"sentence": "Promote our sunscreen to college students with ₹10 lakh"},
    )
    assert plan_resp.status_code == 200
    data = plan_resp.json()
    assert data["plan"]["is_test_fixture"] is False
    assert data["plan"]["total_spend_inr"] <= 1_000_000
    assert data["plan"]["total_posts"] > 0
    assert data["firewall_ok"] is True
    assert all(item["creator_code"].startswith("C-") for item in data["plan"]["items"])
    assert all(item["price_label"] == "SIMULATED" for item in data["plan"]["items"])
    assert all(item["views_label"] == "MODEL" for item in data["plan"]["items"])

    # Approve and run real fast-forward against actuals.parquet!
    approve = client.post(
        "/api/approve",
        json={"brief": data["brief"], "plan": data["plan"]},
    )
    assert approve.status_code == 200
    assert approve.json()["is_test_fixture"] is False

    ff = client.post(
        "/api/fastforward",
        json={"brief": data["brief"], "plan": data["plan"]},
    )
    assert ff.status_code == 200
    ff_data = ff.json()
    assert ff_data["is_test_fixture"] is False
    assert ff_data["disclaimer"] == "These are organic uploads, not sponsored posts."
    assert len(ff_data["rows"]) == len(data["plan"]["items"])

    # Real leak report served cleanly.
    leak = client.get("/api/leak-report")
    assert leak.status_code == 200
    assert leak.json()["all_automated_checks_passed"] is True
