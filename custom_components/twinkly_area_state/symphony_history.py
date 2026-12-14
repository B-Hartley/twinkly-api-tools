"""Allowlisted historical browser renderers. Never load code from season storage."""
import base64
from functools import lru_cache
import hashlib
from pathlib import Path

from .symphony_revision import matches_manifest, revision_status

AUDIO_CHUNK_BYTES = 384 * 1024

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


@lru_cache(maxsize=1)
def _verified_v1_audio():
    """Hold one verified immutable copy for all chunks. Run in an executor."""
    path = Path(__file__).parent / "symphony_releases" / "v1_0_0" / "christmas_symphony.mp3"
    expected = _V1_MANIFEST["soundtrack"]
    try:
        with path.open("rb") as stream:
            audio = stream.read(expected["bytes"] + 1)
    except OSError as exc:
        raise ValueError("Bundled Symphony soundtrack is unavailable") from exc
    if len(audio) != expected["bytes"] or hashlib.sha256(audio).hexdigest() != expected["sha256"]:
        raise ValueError("Bundled Symphony soundtrack failed verification")
    return audio


def has_bundled_audio(profile):
    return matches_manifest(profile.get("show_revision"), _V1_MANIFEST)


def soundtrack_chunk(profile, offset):
    """Read only the exact release bundled for this saved simulation."""
    if not has_bundled_audio(profile):
        raise ValueError("No bundled soundtrack matches this show revision")
    expected = _V1_MANIFEST["soundtrack"]
    if (type(offset) is not int or not 0 <= offset < expected["bytes"]
            or offset % AUDIO_CHUNK_BYTES):
        raise ValueError("Invalid soundtrack chunk offset")
    audio = _verified_v1_audio()
    return {"offset": offset, "bytes": len(audio), "sha256": expected["sha256"],
            "data": base64.b64encode(audio[offset:offset + AUDIO_CHUNK_BYTES]).decode("ascii")}
