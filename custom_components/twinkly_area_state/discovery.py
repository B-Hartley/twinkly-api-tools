"""Pure identity and discovery helpers; cached identity never authorizes I/O."""
from collections import Counter
import re


def identity_record(member):
    """Persist only verified hardware metadata, not grouping or credentials."""
    mac = member.get("mac")
    width = member.get("width")
    name = member.get("name")
    if (not isinstance(mac, str) or not re.fullmatch(r"[0-9a-f]{12}", mac)
            or type(width) is not int or width not in (3, 4)
            or not isinstance(name, str) or not name.strip()):
        raise ValueError("Invalid controller identity")
    return {"name": name.strip(), "mac": mac, "width": width}


def read_identity_cache(data, devices):
    """Reject malformed or renamed records, and prune removed inventory."""
    if not isinstance(data, dict) or not isinstance(data.get("identities"), dict):
        return {}
    result = {}
    for device in devices:
        ip = device["ip"]
        raw = data["identities"].get(ip)
        if not isinstance(raw, dict):
            continue
        try:
            record = identity_record(raw)
        except ValueError:
            continue
        if record["name"].casefold() == device["name"].strip().casefold():
            result[ip] = record
    return result


def duplicate_live_ips(live):
    counts = Counter(record["mac"] for record in live.values())
    return {ip for ip, record in live.items() if counts[record["mac"]] > 1}


def select_identities(devices, cached, live):
    """Prefer observed MACs and reject ambiguous aliases, even offline ones."""
    duplicates = duplicate_live_ips(live)
    observed_macs = {record["mac"] for record in live.values()}
    result = {}
    offline = {}
    for device in devices:
        ip = device["ip"]
        if ip in live:
            if ip not in duplicates:
                result[ip] = identity_record(live[ip])
        elif ip in cached and cached[ip]["mac"] not in observed_macs:
            offline[ip] = cached[ip]
    counts = Counter(record["mac"] for record in offline.values())
    result.update({ip: identity_record(record) for ip, record in offline.items()
                   if counts[record["mac"]] == 1})
    return result


def report(devices, managed, problems, identities, live, placeholders, *,
           checked_at, storage_error=False):
    """Detached snapshot of the most recent discovery, not a heartbeat."""
    rows = []
    for device in devices:
        ip = device["ip"]
        row = {"name": device["name"], "ip": ip}
        if ip in managed:
            member = managed[ip]
            row.update(status="managed", role=member["role"], group_uid=member["uid"],
                       stage="verified_group", identity_source="live", placeholder=False)
        else:
            stage, reason = problems.get(ip, ("group", "Controller group incomplete or unavailable"))
            row.update(status="unavailable", stage=stage, reason=reason,
                       identity_source=("live" if ip in live and ip in identities else
                                        "cached" if ip in identities else "unknown"),
                       placeholder=ip in placeholders)
        if ip in identities:
            row["mac"] = identities[ip]["mac"]
        rows.append(row)
    return {"status": "complete", "checked_at": checked_at, "configured": len(devices),
            "managed": len(managed), "unavailable": len(devices) - len(managed),
            "identity_storage_error": storage_error, "controllers": rows}
