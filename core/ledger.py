"""Numeric ledger and strict number firewall (Phase 7).

Every numeric figure surfaced to the manager lives in the `Ledger` with a deterministic
ID (`f1`, `f2`, ...), source description, and provenance badge (`MODEL`, `DATA`,
`MANAGER`, or `SIMULATED`).

The LLM writes `{{f1}}` placeholders only. Before returning text to the user,
`validate_and_render()` rejects:
1. Unknown ledger IDs
2. Stray digits outside valid placeholders
3. Number words / multipliers (e.g. "double", "half", "twice", "lakh", "percent")
and falls back to a deterministic template rendered from the ledger.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal

ProvenanceBadge = Literal["MODEL", "DATA", "MANAGER", "SIMULATED"]

_PLACEHOLDER_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}")
_CREATOR_CODE_RE = re.compile(r"\bC-\d{2,4}\b")
_STRAY_DIGIT_RE = re.compile(r"\d")
_NUMBER_WORD_RE = re.compile(
    r"\b("
    r"zero|one|two|three|four|five|six|seven|eight|nine|ten|"
    r"eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|"
    r"twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|"
    r"hundred|thousand|lakh|lakhs|lac|lacs|crore|crores|million|millions|billion|billions|"
    r"dozen|half|halved|halve|quarter|double|doubled|triple|tripled|quadruple|"
    r"twice|thrice|percent|percentage|pct"
    r")\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class LedgerEntry:
    """Single auditable numeric figure backing a badge and clickable receipt."""

    id: str
    key: str
    label: str
    value: float
    formatted: str
    badge: ProvenanceBadge
    source: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "key": self.key,
            "label": self.label,
            "value": self.value,
            "formatted": self.formatted,
            "badge": self.badge,
            "source": self.source,
        }


@dataclass
class Ledger:
    """Ordered collection of numeric receipts for one plan response."""

    entries: dict[str, LedgerEntry] = field(default_factory=dict)
    _by_key: dict[str, str] = field(default_factory=dict)

    def add(
        self,
        key: str,
        label: str,
        value: float,
        formatted: str,
        badge: ProvenanceBadge,
        source: str,
    ) -> str:
        """Record a figure and return its deterministic ledger ID (`f1`, `f2`, ...)."""
        if key in self._by_key:
            return self._by_key[key]
        entry_id = f"f{len(self.entries) + 1}"
        entry = LedgerEntry(
            id=entry_id,
            key=key,
            label=label,
            value=float(value),
            formatted=formatted,
            badge=badge,
            source=source,
        )
        self.entries[entry_id] = entry
        self._by_key[key] = entry_id
        return entry_id

    def id_for(self, key: str) -> str:
        return self._by_key[key]

    def to_dict(self) -> dict[str, dict[str, Any]]:
        return {entry_id: entry.to_dict() for entry_id, entry in self.entries.items()}


@dataclass(frozen=True)
class FirewallResult:
    """Outcome of validating and substituting an explanation template."""

    text: str
    accepted: bool
    used_fallback: bool
    rejection_reason: str | None = None


def render_placeholders(template: str, ledger: Ledger) -> str:
    """Replace valid `{{fN}}` placeholders with ledger formatted values."""
    return _PLACEHOLDER_RE.sub(lambda m: ledger.entries[m.group(1)].formatted, template)


def validate_template(template: str, ledger: Ledger) -> tuple[bool, str | None]:
    """Check that `template` uses only known ledger IDs and contains no numbers/number words."""
    ids = _PLACEHOLDER_RE.findall(template)
    unknown = [item for item in ids if item not in ledger.entries]
    if unknown:
        return False, f"Unknown ledger ID(s): {', '.join(unknown)}"

    stripped = _CREATOR_CODE_RE.sub("", _PLACEHOLDER_RE.sub("", template))
    if _STRAY_DIGIT_RE.search(stripped):
        return False, "Response contained raw digits outside ledger placeholders."

    word_match = _NUMBER_WORD_RE.search(stripped)
    if word_match:
        return False, f"Response contained disallowed number word: {word_match.group(0)!r}."

    return True, None


def validate_and_render(
    candidate_template: str,
    ledger: Ledger,
    fallback_template: str,
) -> FirewallResult:
    """Validate an LLM template against the number firewall; fall back deterministically."""
    ok, reason = validate_template(candidate_template, ledger)
    if ok:
        return FirewallResult(
            text=render_placeholders(candidate_template, ledger),
            accepted=True,
            used_fallback=False,
        )

    fb_ok, _ = validate_template(fallback_template, ledger)
    if fb_ok:
        rendered = render_placeholders(fallback_template, ledger)
    else:
        # Defensive substitution if fallback prose ever hits a rule word.
        rendered = _PLACEHOLDER_RE.sub(
            lambda m: ledger.entries[m.group(1)].formatted if m.group(1) in ledger.entries else "",
            fallback_template,
        )
    return FirewallResult(
        text=rendered,
        accepted=False,
        used_fallback=True,
        rejection_reason=reason,
    )


def format_inr(value: float) -> str:
    """Format INR integer cleanly without relying on OS locale settings."""
    rounded = int(round(value))
    neg = rounded < 0
    s = str(abs(rounded))
    if len(s) <= 3:
        grouped = s
    else:
        last3 = s[-3:]
        rest = s[:-3]
        chunks: list[str] = []
        while len(rest) > 2:
            chunks.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            chunks.append(rest)
        grouped = ",".join(reversed(chunks)) + "," + last3
    return f"-₹{grouped}" if neg else f"₹{grouped}"


def format_views_compact(value: float) -> str:
    """Format view count concisely (e.g. 1,294k or 60k)."""
    rounded = int(round(value))
    if abs(rounded) >= 1_000_000:
        return f"{rounded / 1_000_000:.2f}M"
    if abs(rounded) >= 1_000:
        return f"{rounded / 1_000:.0f}k"
    return str(rounded)
