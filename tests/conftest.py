"""Pytest fixture wiring: keep textbook-fixture tests deterministic when real artifacts exist."""

from __future__ import annotations

import pytest

_FIXTURE_TEST_MODULES = frozenset(
    {
        "test_phase1_api.py",
        "test_phase7_api.py",
        "test_phase9_standout.py",
    }
)


@pytest.fixture(autouse=True)
def _select_fixture_for_legacy_tests(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    if request.path.name in _FIXTURE_TEST_MODULES:
        monkeypatch.setenv("USE_FIXTURE", "1")
