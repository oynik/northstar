"""Phase 10 tests: hardening (413/429), privacy scan, artifact hygiene, and deploy configs."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

from fastapi.testclient import TestClient

from api.main import create_app

ROOT = Path(__file__).resolve().parent.parent


def test_request_size_limit_returns_413() -> None:
    app = create_app()
    client = TestClient(app)
    huge = "x" * 300_000
    resp = client.post(
        "/api/plan",
        content=json.dumps({"sentence": huge}),
        headers={"Content-Type": "application/json"},
    )
    assert resp.status_code == 413
    assert "too large" in resp.json()["detail"].lower()


def test_chat_rate_limit_returns_429(monkeypatch) -> None:
    monkeypatch.setenv("CHAT_RATE_LIMIT", "2")
    app = create_app()
    client = TestClient(app)

    plan_resp = client.post("/api/plan", json={"sentence": "sunscreen ₹10 lakh"})
    assert plan_resp.status_code == 200
    brief = plan_resp.json()["brief"]

    assert (
        client.post("/api/chat", json={"brief": brief, "message": "play safer"}).status_code == 200
    )
    assert client.post("/api/chat", json={"brief": brief, "message": "reach"}).status_code == 200
    third = client.post("/api/chat", json={"brief": brief, "message": "play safer"})
    assert third.status_code == 429
    assert "rate limit" in third.json()["detail"].lower()


def test_deploy_files_and_real_data_summary_valid() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "python:3.12-slim" in dockerfile
    assert "requirements-api.txt" in dockerfile
    assert "uvicorn api.main:app" in dockerfile

    assert (ROOT / ".dockerignore").is_file()
    assert (ROOT / "render.yaml").is_file()
    assert (ROOT / "web" / "vercel.json").is_file()
    assert (ROOT / "docs" / "DEPLOY.md").is_file()

    # Validate real Kaggle data_summary.json carries zero raw IDs or titles.
    summary = json.loads((ROOT / "artifacts" / "data_summary.json").read_text(encoding="utf-8"))
    assert summary["channels_selected"] == 10_000
    assert summary["titles_shipped"] is False
    assert summary["raw_ids_shipped"] is False
    assert summary["niche_creators_before_2019_04_01"]["skincare"] > 0

    # Ensure requirements-api.txt NEVER includes LightGBM.
    api_reqs = (ROOT / "requirements-api.txt").read_text(encoding="utf-8").lower()
    assert "lightgbm==" not in api_reqs
    assert "\nlightgbm" not in api_reqs


def test_no_raw_channel_ids_or_secrets_in_tracked_source() -> None:
    secret_re = re.compile(
        r"(AIza[0-9A-Za-z_-]{20,}|ghp_[0-9A-Za-z]{20,}|sk-[0-9A-Za-z]{20,}|UC[0-9A-Za-z_-]{22})"
    )
    skip_dirs = {
        ".git",
        ".venv",
        "node_modules",
        ".next",
        ".pytest_cache",
        ".ruff_cache",
        "__pycache__",
    }
    hits = []
    for path in ROOT.rglob("*"):
        if any(part in skip_dirs for part in path.parts):
            continue
        if path.is_file() and path.suffix.lower() in {
            ".py",
            ".ts",
            ".tsx",
            ".json",
            ".yaml",
            ".yml",
            ".md",
        }:
            text = path.read_text(encoding="utf-8", errors="ignore")
            for _match in secret_re.finditer(text):
                hits.append(str(path.relative_to(ROOT)))
    assert hits == [], f"Potential secret or raw channel ID found in: {hits}"


def test_notebook_03_train_has_autodetect_and_valid_ast() -> None:
    nb = json.loads((ROOT / "notebooks" / "03_train.ipynb").read_text(encoding="utf-8"))
    assert nb["nbformat"] == 4
    source = "\n".join(
        "".join(c.get("source", [])) for c in nb["cells"] if c["cell_type"] == "code"
    )
    assert 'rglob("features.parquet")' in source
    assert "candidates.parquet" in source
    assert "actuals.parquet" in source
    assert "model_card.md" in source
    ast.parse(source)
