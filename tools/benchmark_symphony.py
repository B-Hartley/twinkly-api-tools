"""Time a synthetic 6,000-LED Symphony without starting HA or sending frames."""
import argparse
import base64
import hashlib
import importlib
import json
import statistics
import time

from build_symphony import PACKAGE, modules


def benchmark(verify_preview=False):
    score = modules()["symphony"].draft_score()
    preview = importlib.import_module(PACKAGE + ".symphony_preview")
    roles = {track.role: track.role for track in score.tracks}
    if len(roles) != 12:
        raise ValueError("This benchmark requires twelve independent instrument tracks")
    # Each fixture has its own 20 by 25 grid. Share the piano with the countdown.
    maps = {key: {"source": "2d", "count": 500,
                  "points": [[i % 20 + j * 21, i // 20] for i in range(500)]}
            for j, key in enumerate(roles)}
    roles["countdown"] = roles["piano"]
    geometry = {"maps": maps, "aliases": {}}
    prepared, _ = preview.compile_preview(geometry, roles)
    fps, brightness = 15, 0.1
    times = []
    digest = hashlib.sha256()
    order = sorted(maps)
    # Time only canonical RGB rendering. Compare the browser payload separately.
    for start in range(0, score.duration_ms * fps // 1000, fps):
        if verify_preview:
            chunk = preview.preview_chunk(geometry, roles, start, fps, brightness)
            if [leaf["key"] for leaf in chunk["leaves"]] != order:
                raise ValueError("Preview fixture order differs")
        for offset in range(fps):
            index = start + offset
            before = time.perf_counter()
            frames = prepared.render_frame(index, fps, brightness)
            times.append((time.perf_counter() - before) * 1000)
            rgb = b"".join(frames[key] for key in order)
            if len(rgb) != 18000:
                raise ValueError(f"Unexpected RGB length at frame {index}")
            if verify_preview and rgb != base64.b64decode(chunk["frames"][offset], validate=True):
                raise ValueError(f"Preview differs at frame {index}")
            digest.update(rgb)
    percentiles = statistics.quantiles(times, n=100)
    return {
        "scope": "Synthetic RGB rendering only, no transport, speakers or devices",
        "leds": 6000, "frames": len(times), "fps": fps, "brightness": brightness,
        "render_ms": {"median": round(statistics.median(times), 2),
                      "p95": round(percentiles[94], 2), "p99": round(percentiles[98], 2),
                      "max": round(max(times), 2)},
        "over_frame_budget": sum(ms > 1000 / fps for ms in times),
        "rgb_sha256": digest.hexdigest(), "preview_verified": verify_preview,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-preview", action="store_true",
                        help="Compare every frame with decoded browser preview chunks")
    print(json.dumps(benchmark(parser.parse_args().verify_preview), indent=2))
