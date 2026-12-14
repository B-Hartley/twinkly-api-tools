"""Content identity of the current Symphony; no runtime file or network I/O.

Git blob identifiers are revision labels, not authentication checks.
CI checks these against the exact shipped rendering sources. A changed
implementation requires an explicit manifest update and season review.
"""
from .symphony import SCORE_VERSION
from .orchestra_instruments import LIBRARY_VERSION
from .symphony_audio_release import FILENAME, SHA256, BYTES

RENDER_SOURCES = {
    "orchestra.py": "2e0a198901a3c1f3645cd9346ed0360d94f64d3f",
    "orchestra_score.py": "874ed557c6fa2e32f15e2068fccb435289e4c43b",
    "orchestra_instruments.py": "6d3020200bcab936d436c7c10dbfc3ec6b43e94c",
    "symphony.py": "d8bf373cab9d78ff328d141167377beabfbcf2e6",
    "symphony_house_cues.json": "160b6daa421f62f6b3c78a507d4d43a072341a95",
    "symphony_preview.py": "346f9006c119139a4dd1a356c8cd5f8fd8b771c7",
}


def current_revision():
    """Return a fresh JSON-compatible release identity, independent of maps."""
    return {
        "schema": 1,
        "score_version": SCORE_VERSION,
        "instrument_library_version": LIBRARY_VERSION,
        "render_sources": dict(RENDER_SOURCES),
        "soundtrack": {"filename": FILENAME, "sha256": SHA256, "bytes": BYTES},
        "output": {"fps": 15, "duration_ms": 240000,
                   "colour": "RGB8; RGBW white zero; clipped additive mix then cap"},
    }


def matches_manifest(actual, expected):
    """Match exact JSON field types, including the schema (True == 1 in Python)."""
    if type(actual) is not type(expected):
        return False
    if isinstance(expected, dict):
        return actual.keys() == expected.keys() and all(
            matches_manifest(actual[key], value) for key, value in expected.items()
        )
    return actual == expected


def revision_status(profile):
    if "show_revision" not in profile:
        return "unpinned"
    return "current" if matches_manifest(profile["show_revision"], current_revision()) else "changed"


def require_current_revision(profile):
    status = revision_status(profile)
    if status == "unpinned":
        raise ValueError("Season show revision is unpinned; save and review a new draft")
    if status != "current":
        raise ValueError("Symphony show revision changed; use matching software or save and review a new draft")
