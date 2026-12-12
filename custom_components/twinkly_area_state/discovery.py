"""Pure identity and discovery helpers; cached identity never authorizes I/O."""
from collections import Counter
import re
from uuid import UUID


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
           checked_at, storage_error=False, retryable=()):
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
                       placeholder=ip in placeholders, retryable=ip in retryable)
        if ip in identities:
            row["mac"] = identities[ip]["mac"]
        rows.append(row)
    return {"status": "complete", "checked_at": checked_at, "configured": len(devices),
            "managed": len(managed), "unavailable": len(devices) - len(managed),
            "identity_storage_error": storage_error, "controllers": rows}

def observed_group_uid(group):
    """Return a canonical UID only for a valid reported physical group role."""
    if not isinstance(group, dict) or group.get("mode") not in ("master", "slave"):
        return None
    try:
        return str(UUID(str(group.get("uid"))))
    except (ValueError, TypeError, AttributeError):
        return None


def group_record(name, members):
    """Record a previously verified physical group; never store playback data."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Invalid physical group name")
    return {"name": name.strip(),
            "members": {m["ip"]: m["mac"] for m in members}}


def read_group_cache(data):
    """Read bounded display identity records from the shared identity store."""
    if not isinstance(data, dict) or not isinstance(data.get("groups"), dict):
        return {}
    records = {}
    for uid, raw in data["groups"].items():
        if (not isinstance(uid, str) or
                observed_group_uid({"mode": "master", "uid": uid}) != uid or
                not isinstance(raw, dict)):
            continue
        name, members = raw.get("name"), raw.get("members")
        if (not isinstance(name, str) or not name.strip() or
                not isinstance(members, dict) or len(members) < 2 or
                any(not isinstance(ip, str) or not isinstance(mac, str) or
                    not re.fullmatch(r"[0-9a-f]{12}", mac)
                    for ip, mac in members.items()) or
                len(set(members.values())) != len(members)):
            continue
        records[uid] = {"name": name.strip(), "members": dict(members)}
    return records


def select_group_records(cached, verified, identities, observed, *, name_key=str.casefold):
    """Keep old aggregate identities only when current evidence agrees.

    An unavailable group is display metadata, not a Group object. A confirmed
    removal, replacement MAC, changed membership or ambiguous cached group
    invalidates the old record. No network action is authorized by this cache.
    """
    result = dict(verified)
    occupied = {ip for record in verified.values() for ip in record["members"]}
    live_names = {name_key(record["name"]) for record in verified.values()}
    candidates = {}
    for uid, record in cached.items():
        if uid in verified or name_key(record["name"]) in live_names:
            continue
        members = record["members"]
        if any(ip in occupied or identities.get(ip, {}).get("mac") != mac
               or (ip in observed and observed[ip] != uid)
               for ip, mac in members.items()):
            continue
        if any(value == uid and ip not in members for ip, value in observed.items()):
            continue
        candidates[uid] = record
    counts = Counter(ip for record in candidates.values() for ip in record["members"])
    names = Counter(name_key(record["name"]) for record in candidates.values())
    result.update({uid: record for uid, record in candidates.items()
                   if names[name_key(record["name"])] == 1
                   and all(counts[ip] == 1 for ip in record["members"])})
    return result


def group_report(records, verified, observed, devices, placeholders):
    """Summarize verified groups and unavailable aggregate placeholders."""
    names = {device["ip"]: device["name"] for device in devices}
    return [{"name": record["name"], "group_uid": uid,
             "status": "managed" if uid in verified else "unavailable",
             "member_count": len(record["members"]),
             "observed_members": sum(observed.get(ip) == uid for ip in record["members"]),
             "unverified_controllers": [names[ip] for ip in record["members"]
                                        if observed.get(ip) != uid],
             "reason": None if uid in verified else "Complete group validation not established",
             "placeholder": uid in placeholders}
            for uid, record in sorted(records.items())]

# The two named logical bushes have stable entity identities, independent
# of the physical groups to which their top and bottom controllers belong.
COMBINED_BUSHES = (
    ("Front Left Bush", "front_left_bush",
     ({"front left top"}, {"front left bottom"})),
    ("Back Right Bush", "back_right_bush",
     ({"back bush top", "backr bush top", "back right bush top"},
      {"back bush bottom", "backr bush bottom", "back right bush bottom"})),
)


def resolve_combined_bush(devices, identities, managed, aliases):
    """Resolve both halves from configured inventory, not just online members.

    Returns a diagnostic state and the ordered top/bottom devices. Only
    'managed' may construct a controllable entity. An 'unavailable' pair has
    verified hardware identities but lacks complete current group validation.
    """
    matches = [[device for device in devices
                if " ".join(device["name"].casefold().split()) in names]
               for names in aliases]
    if any(len(match) > 1 for match in matches):
        return "ambiguous", []
    if any(not match for match in matches):
        return "unconfigured", []
    parts = [match[0] for match in matches]
    ips = [part["ip"] for part in parts]
    records = [identities.get(ip) for ip in ips]
    if (len(set(ips)) != 2 or not all(records)
            or len({record["mac"] for record in records}) != 2):
        return "unverified", parts
    if any(ip in managed and managed[ip]["mac"] != record["mac"]
           for ip, record in zip(ips, records)):
        return "unverified", parts
    if all(ip in managed for ip in ips):
        return "managed", parts
    return "unavailable", parts
