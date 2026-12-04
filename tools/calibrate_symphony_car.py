"""Analyse manually observed video timestamps; never connects to a vehicle.

CSV columns: trial,marker_seconds,command_delay_seconds,flash_seconds.
All video timestamps must use the same clip timebase. command_delay_seconds
is measured from the visible marker, not simply the requested sleep.
"""
import argparse
import csv
import json
import math
import statistics


def calibrate(rows):
    offsets = []
    trials = set()
    for row in rows:
        trial = row["trial"].strip()
        if not trial or trial in trials:
            raise ValueError("Each trial must have a unique identifier")
        trials.add(trial)
        marker, delay, flash = (float(row[k]) for k in
            ("marker_seconds", "command_delay_seconds", "flash_seconds"))
        if not all(math.isfinite(v) and v >= 0 for v in (marker, delay, flash)):
            raise ValueError("Expected finite nonnegative times")
        latency = flash - marker - delay
        if not 0 <= latency <= 10:
            raise ValueError("Invalid flash latency; check timestamp alignment")
        offsets.append(latency)
    if len(offsets) < 5:
        raise ValueError("At least five successful trials required")
    median = statistics.median(offsets)
    spread = max(offsets) - min(offsets)
    worst = max(abs(v - median) for v in offsets)
    # Conservative gate: this is only a candidate, not authorization to flash.
    return {"samples": len(offsets), "median_latency_ms": round(median * 1000),
            "spread_ms": round(spread * 1000),
            "worst_residual_ms": round(worst * 1000),
            "candidate_advance_ms": round(median * 1000),
            "consistent": median <= 3 and worst <= .5,
            "physical_release_authorized": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_file")
    args = parser.parse_args()
    with open(args.csv_file, newline="", encoding="utf-8-sig") as source:
        print(json.dumps(calibrate(csv.DictReader(source)), indent=2))


if __name__ == "__main__":
    main()
