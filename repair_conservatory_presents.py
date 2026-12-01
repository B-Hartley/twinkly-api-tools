#!/usr/bin/env python3
"""Read-only preview or explicitly confirmed, single-device Conservatory repair.

Experimental mixed RGB/RGBW join. Never writes cloud or other controllers.
Run with HA maintenance enabled, Twinkly app closed and Presents off.
"""
import argparse
import datetime as dt
import json
import math
from pathlib import Path

from cloud_audit import cloud_get, objects_from
from cloud_group_live import get_cloud_token, read_local
from cloud_group_preflight import coordinates, compare_points
from archive_3d_maps import archive
from twinkly_inspector import authenticate, request, save_json

UID = "b547e5a6-2dc4-41d5-9732-58001cc714c6"
AREA_ID = 11201582
MEMBERS = (
    dict(name="Conservatory Icicles", ip="192.168.21.96", mac="98f4ab372bf1", leds=190, profile="RGBW", offset=0),
    dict(name="Conservatory Tree", ip="192.168.21.95", mac="e8db840d98e9", leds=400, profile="RGBW", offset=190),
    dict(name="Presents", ip="192.168.21.97", mac="246f28188b2d", leds=150, profile="RGB", offset=590),
)
TOTAL = 740
TARGET = MEMBERS[-1]

def norm(value):
    return str(value or "").lower().replace(":", "").replace("-", "")

def require(condition, message):
    if not condition:
        raise RuntimeError(message)

def fresh_cloud():
    token = get_cloud_token(timeout=15)
    response = cloud_get("/v3/objects?mine=true&fields=layout,devices,capabilities",
                         token, timeout=15)
    matches = [o for o in objects_from(response) if str(o.get("id")) == str(AREA_ID)]
    require(len(matches) == 1, "Expected exactly one Conservatory cloud object")
    obj = matches[0]
    require(obj.get("name") == "Conservatory" and norm(obj.get("uuid")) == norm(UID),
            "Cloud Area identity changed")
    items = sorted(obj["devices"], key=lambda d: d["part"])
    require(len(items) == 3, "Cloud membership changed")
    for i, (item, m) in enumerate(zip(items, MEMBERS)):
        d = item["device"]
        require(item["part"] == i and norm(d["mac"]) == m["mac"] and
                d["ledCount"] == m["leds"] and d["ledProfile"] == m["profile"] and
                d["ip"] == m["ip"], "Cloud member identity/order changed")
    layout = obj["layout"]
    require(layout.get("source") == "2d" and layout.get("synthesized") is False,
            "Cloud layout is not genuine 2D")
    points = coordinates(layout)
    require(len(points) == TOTAL and all(
        math.isfinite(float(p[a])) for p in points for a in ("x", "y", "z")),
        "Invalid cloud coordinates")
    return obj, points

def check_local(points, repaired=False):
    snapshots = []
    for i, m in enumerate(MEMBERS):
        s = read_local(m, timeout=10)
        require(norm(s["gestalt"].get("mac")) == m["mac"] and
                s["gestalt"].get("led_profile") == m["profile"],
                m["name"] + ": hardware identity/profile mismatch")
        group = s["group"]["group"]
        layout = s["layout"]
        require(len(layout["coordinates"]) == m["leds"], "Local coordinate count differs")
        expected = points[m["offset"]:m["offset"] + m["leds"]]
        comparison = compare_points(expected, layout["coordinates"])
        print(m["name"], group.get("mode"), layout.get("source"), comparison)
        if i == 2 and not repaired:
            require(group.get("mode") == "none" and layout.get("source") == "3d" and
                    layout.get("synthesized") is False, "Presents no longer in expected standalone state")
        else:
            require(group.get("mode") == ("master" if i == 0 else "slave") and
                    norm(group.get("uid")) == norm(UID) and group.get("size") == TOTAL and
                    group.get("offset", 0 if i == 0 else None) == m["offset"] and
                    layout.get("source") == "2d" and layout.get("synthesized") is False,
                    m["name"] + ": unexpected local role or mapping")
            if i == 1:
                require(comparison["matching"] or
                        (comparison["mismatched_leds"] == 1 and comparison["max_delta"] is not None and
                         comparison["max_delta"] <= 0.007),
                        "Tree discrepancy exceeds previously observed single LED")
            else:
                require(comparison["matching"], m["name"] + ": cloud/local geometry mismatch")
            require(group.get("compat_mode") == 0, "Unexpected compatibility mode; stop")
        snapshots.append(s)
    return snapshots

def target_get(path):
    token, _ = authenticate(TARGET["ip"], 10)
    require(bool(token), "Presents authentication failed")
    reply = request(TARGET["ip"], path, token=token, timeout=10)
    require(reply.get("ok") and isinstance(reply.get("data"), dict), "Presents read failed: " + path)
    return reply["data"]

def target_write(path, payload):
    token, _ = authenticate(TARGET["ip"], 10)
    require(bool(token), "Presents authentication failed")
    reply = request(TARGET["ip"], path, method="POST", token=token, payload=payload, timeout=10)
    require(reply.get("ok") and isinstance(reply.get("data"), dict) and
            reply["data"].get("code") == 1000,
            "Ambiguous/failed Presents POST " + path + "; STOP, do not retry")
    print("Accepted:", path)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--execute", action="store_true")
    p.add_argument("--acknowledge-mixed-rgb-risk", action="store_true")
    args = p.parse_args()
    obj, points = fresh_cloud()
    before = check_local(points)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    dest = Path("cloud-preflight-backups") / ("conservatory-repair-" + stamp)
    dest.mkdir(parents=True, exist_ok=False)
    save_json(dest / "cloud-area-PRIVATE.json", obj)
    save_json(dest / "local-before-PRIVATE.json", before)
    movies = target_get("/xled/v1/movies")
    save_json(dest / "presents-movies-before.json", movies)
    layout = dict(source="2d", synthesized=False, coordinates=points[590:740])
    group = {"group": dict(mode="slave", uid=UID, offset=590, size=TOTAL, compat_mode=0)}
    save_json(dest / "proposed-layout.json", layout)
    save_json(dest / "proposed-group.json", group)
    print("Private backup:", dest)
    print("Proposed Presents-only layout: 150 coordinates, cloud indices 590-739")
    print("Proposed group:", group)
    if not args.execute:
        print("DRY RUN: no controller configuration writes. Mixed-group compat_mode=0 is experimental.")
        return
    require(args.acknowledge_mixed_rgb_risk, "Explicit mixed RGB risk acknowledgement required")
    require(target_get("/xled/v1/led/mode").get("mode") == "off",
            "Turn Presents off first; stop HA realtime and close Twinkly app")
    require(input("Confirm HA maintenance ON, app closed and repair Presents only. Type REPAIR PRESENTS: ").strip()
            == "REPAIR PRESENTS", "Cancelled")
    # Recheck fresh cloud/local state after operator confirmation.
    fresh, fresh_points = fresh_cloud()
    require(fresh_points == points, "Cloud coordinates changed during confirmation")
    again = check_local(points)
    require(again[2]["layout"] == before[2]["layout"] and
            again[2]["group"] == before[2]["group"], "Presents state changed")
    require(target_get("/xled/v1/led/mode").get("mode") == "off", "Presents no longer off")
    archive("3d-map-archive", TARGET["mac"], 150, again[2]["layout"],
            TARGET["name"], "pre-Conservatory repair local capture")
    target_write("/xled/v1/led/layout/full", layout)
    observed = read_local(TARGET, timeout=10)
    require(observed["layout"].get("source") == "2d" and
            compare_points(layout["coordinates"], observed["layout"]["coordinates"])["matching"],
            "Layout readback failed; partial repair, STOP")
    require(observed["group"]["group"].get("mode") == "none", "Unexpected role change; STOP")
    target_write("/xled/v1/application/group", group)
    after = check_local(points, repaired=True)
    save_json(dest / "local-after-PRIVATE.json", after)
    after_movies = target_get("/xled/v1/movies")
    save_json(dest / "presents-movies-after.json", after_movies)
    before_ids = {(m.get("unique_id"), m.get("name")) for m in movies.get("movies", [])}
    after_ids = {(m.get("unique_id"), m.get("name")) for m in after_movies.get("movies", [])}
    print("Movie catalogue UUID/name sets unchanged:", before_ids == after_ids)
    print("LOCAL REPAIR VERIFIED; tree's known single-coordinate discrepancy allowed.")
    print("Backup contains complete local 2D maps; not a standard cloud-verified immutable group archive.")
    print("No cloud writes or other controller configuration writes performed.")

if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError, KeyError, OSError, TypeError) as exc:
        raise SystemExit("STOP: " + str(exc) + ". Inspect live state before retrying.")
