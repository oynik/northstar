"""Test fixture data for Phase 1 walking skeleton and Phase 5 optimiser tests.

WARNING: Every figure below is a made-up teaching number from Chapter 15 (p. 35)
of the Spend It Right textbook. Prices are SIMULATED. Never present these figures
as measured model results or real creator statistics.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class FixtureCreator:
    """Anonymised teaching-fixture creator record."""

    code: str
    followers: int
    price_inr: int
    recent_median_views: int
    engagement_rate: float
    price_label: str = "SIMULATED"
    views_label: str = "DATA"
    is_test_fixture: bool = True


TEXTBOOK_FIXTURE_VERSION = "textbook-ch15-fixture-v1"

# Source: NorthStar Textbook.pdf, Chapter 15 ("Seven creators, ₹10,00,000", p. 35).
# All figures are teaching fixtures; no real channel names or IDs exist here.
TEXTBOOK_CREATORS: tuple[FixtureCreator, ...] = (
    FixtureCreator(
        code="C-01",
        followers=2_100_000,
        price_inr=600_000,
        recent_median_views=520_000,
        engagement_rate=0.030,
    ),
    FixtureCreator(
        code="C-02",
        followers=900_000,
        price_inr=300_000,
        recent_median_views=340_000,
        engagement_rate=0.035,
    ),
    FixtureCreator(
        code="C-03",
        followers=240_000,
        price_inr=150_000,
        recent_median_views=230_000,
        engagement_rate=0.050,
    ),
    FixtureCreator(
        code="C-04",
        followers=80_000,
        price_inr=80_000,
        recent_median_views=110_000,
        engagement_rate=0.090,
    ),
    FixtureCreator(
        code="C-05",
        followers=150_000,
        price_inr=120_000,
        recent_median_views=190_000,
        engagement_rate=0.040,
    ),
    FixtureCreator(
        code="C-06",
        followers=45_000,
        price_inr=50_000,
        recent_median_views=60_000,
        engagement_rate=0.095,
    ),
    FixtureCreator(
        code="C-07",
        followers=400_000,
        price_inr=200_000,
        recent_median_views=210_000,
        engagement_rate=0.045,
    ),
)
