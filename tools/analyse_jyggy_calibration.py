"""Analyse warm-car headlight response from matched timestamps in seconds.

CSV columns: command_seconds,flash_seconds. Both must refer to the same
synchronized timebase. Leave flash_seconds blank for missed trials.
Do not use HA button completion as a measurement of headlight onset.
"""
import argparse
import csv
import json
import math
import statistics


def analyse(rows):
    latencies = []
    missed = 0
    for row in rows:
        command = float(row["command_seconds"])
        if not math.isfinite(command):
            raise ValueError("Non-finite command timestamp")
        if not row["flash_seconds"].strip():
            missed += 1
            continue
        latency = float(row["flash_seconds"]) - command
        if not math.isfinite(latency) or not 0 <= latency <= 10:
            raise ValueError("Flash must follow command by 0–10 seconds")
        latencies.append(latency)
    median = statistics.median(latencies) if latencies else None
    spread = max(latencies) - min(latencies) if latencies else None
    worst = max(abs(v - median) for v in latencies) if latencies else None
    consistent = median is not None and median <= 3 and worst <= .5
    eligible = len(latencies) >= 5 and not missed and consistent
    return {
        "successful_trials": len(latencies),
        "missed_trials": missed,
        "median_ms": round(median * 1000) if median is not None else None,
        "min_ms": round(min(latencies) * 1000) if latencies else None,
        "max_ms": round(max(latencies) * 1000) if latencies else None,
        "spread_ms": round(spread * 1000) if spread is not None else None,
        "worst_residual_ms": round(worst * 1000) if worst is not None else None,
        "consistent": consistent,
        "suggested_advance_ms": round(median * 1000) if eligible else None,
        "physical_release_authorized": False,
        "review_required": True,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_file")
    args = parser.parse_args()
    with open(args.csv_file, newline="", encoding="utf-8-sig") as handle:
        print(json.dumps(analyse(csv.DictReader(handle)), indent=2))
