"""Campaign Auditor agent: robust z-score checks & brand-safety keywords (Phase 6).

Hard rule: every flag MUST say "worth checking" with the reason — NEVER "fake",
"fraud", or "bot".
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

import numpy as np

MAD_SCALE = 0.6745
DEFAULT_Z_THRESHOLD = 3.5
RECENT_FALL_THRESHOLD = 0.50

FlagSeverity = Literal["hard_rule", "unusual_numbers"]


@dataclass(frozen=True)
class AuditTarget:
    """Numeric & text metadata passed to the auditor (treated strictly as data)."""

    code: str
    growth_4w: float | None = None
    views_per_sub: float | None = None
    like_rate: float | None = None
    momentum: float | None = None
    n_hist: int = 0
    text_blob: str = ""  # Optional category/topic/description snippet, never executed.


@dataclass(frozen=True)
class AuditFlag:
    """Non-accusatory audit flag ('worth checking' with concrete reason)."""

    creator_code: str
    signal: str
    severity: FlagSeverity
    message: str
    value: float | None = None
    robust_z: float | None = None
    source_label: Literal["DATA"] = "DATA"


def robust_z_scores(values: list[float | None]) -> list[float | None]:
    """Compute modified z-scores 0.6745 * (x - median) / MAD, handling zero MAD safely."""
    valid = np.array([float(v) for v in values if v is not None and np.isfinite(v)], dtype=float)
    if len(valid) < 3:
        return [None for _ in values]
    median = float(np.median(valid))
    mad = float(np.median(np.abs(valid - median)))
    if mad <= 1e-12:
        # Use IQR fallback or return zeros when population is constant.
        iqr = float(np.quantile(valid, 0.75) - np.quantile(valid, 0.25))
        if iqr <= 1e-12:
            return [0.0 if (v is not None and np.isfinite(v)) else None for v in values]
        scale = iqr / 1.349
        return [
            (float(v) - median) / scale if (v is not None and np.isfinite(v)) else None
            for v in values
        ]
    return [
        MAD_SCALE * (float(v) - median) / mad if (v is not None and np.isfinite(v)) else None
        for v in values
    ]


def audit_creators(
    targets: Iterable[AuditTarget],
    brand_safety_keywords: Iterable[str] = (),
    avoid_terms: Iterable[str] = (),
    z_threshold: float = DEFAULT_Z_THRESHOLD,
    recent_fall_threshold: float = RECENT_FALL_THRESHOLD,
) -> dict[str, list[AuditFlag]]:
    """Run robust z-score and keyword brand-safety checks across the candidate pool."""
    items = list(targets)
    flags_by_code: dict[str, list[AuditFlag]] = {t.code: [] for t in items}
    if not items:
        return flags_by_code

    blocked_terms = sorted(
        {str(t).strip().lower() for t in (*brand_safety_keywords, *avoid_terms) if str(t).strip()}
    )

    metric_specs = (
        ("growth_4w", "weekly subscriber gains", "log1p"),
        ("views_per_sub", "views per subscriber", "log1p"),
        ("like_rate", "like ratio", "linear"),
    )
    for attr, human_name, scale in metric_specs:
        raw_vals = [getattr(t, attr) for t in items]
        if scale == "log1p":
            z_input: list[float | None] = [
                float(np.log1p(max(-0.99, float(v))))
                if (v is not None and np.isfinite(v))
                else None
                for v in raw_vals
            ]
        else:
            z_input = raw_vals
        z_vals = robust_z_scores(z_input)
        for target, val, z in zip(items, raw_vals, z_vals, strict=True):
            if z is None or val is None:
                continue
            if abs(z) >= z_threshold:
                direction = "high" if z > 0 else "low"
                flags_by_code[target.code].append(
                    AuditFlag(
                        creator_code=target.code,
                        signal=attr,
                        severity="unusual_numbers",
                        message=(
                            f"Worth checking: unusually {direction} {human_name} "
                            f"(robust z={z:+.2f} vs pool)."
                        ),
                        value=float(val),
                        robust_z=float(z),
                    )
                )

    for target in items:
        if (
            target.momentum is not None
            and np.isfinite(target.momentum)
            and target.momentum < recent_fall_threshold
        ):
            flags_by_code[target.code].append(
                AuditFlag(
                    creator_code=target.code,
                    signal="recent_fall",
                    severity="unusual_numbers",
                    message=(
                        f"Worth checking: recent view momentum dipped to "
                        f"{target.momentum:.2f}× of earlier baseline."
                    ),
                    value=float(target.momentum),
                )
            )

        if target.text_blob and blocked_terms:
            lowered = target.text_blob.lower()
            for term in blocked_terms:
                if term in lowered:
                    flags_by_code[target.code].append(
                        AuditFlag(
                            creator_code=target.code,
                            signal="brand_safety_keyword",
                            severity="hard_rule",
                            message=(f"Worth checking: hard rule matched excluded term '{term}'."),
                        )
                    )
                    break

    return flags_by_code
