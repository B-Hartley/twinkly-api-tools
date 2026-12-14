"""Allowlisted historical browser renderers. Never load code from season storage."""
from .symphony_revision import matches_manifest, revision_status

_V1_MANIFEST = {
    "schema": 1,
    "score_version": "christmas-symphony/1.0.0",
    "instrument_library_version": "1.0.0",
    "render_sources": {
        "orchestra.py": "2e0a198901a3c1f3645cd9346ed0360d94f64d3f",
        "orchestra_score.py": "874ed557c6fa2e32f15e2068fccb435289e4c43b",
        "orchestra_instruments.py": "6d3020200bcab936d436c7c10dbfc3ec6b43e94c",
        "symphony.py": "d8bf373cab9d78ff328d141167377beabfbcf2e6",
        "symphony_house_cues.json": "160b6daa421f62f6b3c78a507d4d43a072341a95",
        "symphony_preview.py": "346f9006c119139a4dd1a356c8cd5f8fd8b771c7"
    },
    "soundtrack": {
        "filename": "christmas_symphony.mp3",
        "sha256": "2387295d0610ce82c64a70bdb3d6a60a4062e239cbf26ee75ac019b03189e6ca",
        "bytes": 5761310,
    },
    "output": {"fps": 15, "duration_ms": 240000,
               "colour": "RGB8; RGBW white zero; clipped additive mix then cap"},
}


def archived_renderer_status(profile):
    """Report browser compatibility separately from current live eligibility."""
    status = revision_status(profile)
    if status != "changed":
        return status
    if matches_manifest(profile.get("show_revision"), _V1_MANIFEST):
        return "historical"
    return "unavailable"


def historical_renderer(profile):
    """Resolve an exact known historical manifest to a trusted shipped module."""
    if not matches_manifest(profile.get("show_revision"), _V1_MANIFEST):
        raise ValueError("No bundled historical renderer matches this show revision")
    from .symphony_releases.v1_0_0 import symphony_preview
    return symphony_preview
