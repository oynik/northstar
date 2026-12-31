"""Phase 0 smoke tests verifying repository scaffold and safety hygiene."""

import importlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_required_directories_exist() -> None:
    expected = [
        ".agents/rules",
        ".agents/skills/phase-gate",
        ".github/workflows",
        "docs",
        "domain",
        "pipeline",
        "core",
        "agents",
        "api",
        "web",
        "eval",
        "tests",
        "notebooks",
        "artifacts",
    ]
    for rel in expected:
        assert (ROOT / rel).is_dir(), f"Missing directory: {rel}"


def test_required_root_files_exist() -> None:
    expected = [
        "AGENTS.md",
        "README.md",
        "Makefile",
        "pyproject.toml",
        ".gitignore",
        ".env.example",
        "requirements-dev.txt",
        "requirements-api.txt",
        "domain/creators.yaml",
        "docs/IMPLEMENTATION_PLAN.md",
        "docs/GIT_WORKFLOW.md",
        ".github/workflows/ci.yml",
        ".github/PULL_REQUEST_TEMPLATE.md",
        ".agents/skills/phase-gate/SKILL.md",
    ]
    for rel in expected:
        assert (ROOT / rel).is_file(), f"Missing file: {rel}"


def test_python_packages_importable() -> None:
    for pkg in ("pipeline", "core", "agents", "api", "eval"):
        module = importlib.import_module(pkg)
        assert module is not None


def test_gitignore_blocks_sensitive_and_raw_data() -> None:
    content = (ROOT / ".gitignore").read_text(encoding="utf-8")
    required_patterns = [
        "data/",
        "*.jsonl.gz",
        "*.tsv.gz",
        ".env*",
        "!.env.example",
        "id_map*",
        "node_modules/",
        ".venv/",
        ".next/",
    ]
    for pattern in required_patterns:
        assert pattern in content, f"Missing .gitignore rule: {pattern}"


def test_env_example_contains_no_real_secrets_or_hash_salt_assignment() -> None:
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    assignments = {}
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        key, _, value = stripped.partition("=")
        assignments[key.strip()] = value.strip()

    assert "HASH_SALT" not in assignments, "HASH_SALT must stay in Kaggle Secrets only"
    assert assignments.get("LLM_API_KEY", "") == "", "LLM_API_KEY must stay blank in .env.example"
    assert assignments.get("DEMO_OFFLINE") == "1"
