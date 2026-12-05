"""Raw score -> estimated IELTS band for Listening and Reading.

Prepband runs the General Training test only (product decision,
2026-11-26), so Reading uses the General Training table.

Provenance: the 40-question raw-score bands that IELTS partners publish
as guidance for Listening and General Training Reading (British Council /
IDP "how IELTS is marked" guides). The official tables shift slightly
from one test version to the next, so these are approximations, and every
caller presents the result as an estimate, never an official score.
Below the lowest published row the bands are extended in even steps.
Revision date: 2026-11-26.

Tests with a different number of marks are scaled to 40 first (e.g.
10/13 counts as about 31/40) and then looked up. That keeps short sets
usable, but the estimate is rougher than for a full 40-question test.
"""

# (lowest raw score out of 40, band), highest first.
LISTENING_BANDS: tuple[tuple[int, float], ...] = (
    (39, 9.0),
    (37, 8.5),
    (35, 8.0),
    (32, 7.5),
    (30, 7.0),
    (26, 6.5),
    (23, 6.0),
    (18, 5.5),
    (16, 5.0),
    (13, 4.5),
    (10, 4.0),
    (8, 3.5),
    (6, 3.0),
    (4, 2.5),
    (2, 2.0),
    (1, 1.0),
    (0, 0.0),
)

GENERAL_READING_BANDS: tuple[tuple[int, float], ...] = (
    (40, 9.0),
    (39, 8.5),
    (37, 8.0),
    (36, 7.5),
    (34, 7.0),
    (32, 6.5),
    (30, 6.0),
    (27, 5.5),
    (23, 5.0),
    (19, 4.5),
    (15, 4.0),
    (12, 3.5),
    (9, 3.0),
    (6, 2.5),
    (4, 2.0),
    (2, 1.5),
    (1, 1.0),
    (0, 0.0),
)

TABLES = {"listening": LISTENING_BANDS, "reading": GENERAL_READING_BANDS}


def scaled_to_40(raw_score: float, max_score: float) -> int:
    share = max(0.0, min(1.0, raw_score / max_score))
    # Round half up so 30.5/40-equivalents aren't marked down.
    return int(share * 40 + 0.5)


def estimate_band(raw_score: float, max_score: float, module: str = "reading") -> float | None:
    """The estimated band for a Listening or Reading score, or None when
    there is nothing to convert (no marks, or a module without a table)."""

    table = TABLES.get(module)
    if table is None or max_score <= 0:
        return None
    score = scaled_to_40(raw_score, max_score)
    return next(band for lowest, band in table if score >= lowest)
