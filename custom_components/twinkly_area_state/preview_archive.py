"""Rebuild a show preview from saved maps, with no Home Assistant or LAN I/O."""
import base64
import math
import re

from .countdown import countdown_patterns
from .panes import DEFAULTS, pane_indices, pane_label
from .realtime import mapped_rainbow, pixel_width, spiral_geometry

GROUP_KEY = "light.twinkly_front"


def slug(name):
    return re.sub(r"[^a-z0-9]+", "_", name.casefold()).strip("_")


def controller_slug(name):
    value = slug(name)
    return {"front_right": "front_right_bush", "backr_bush_top": "back_right_top",
            "backr_bush_bottom": "back_right_bottom", "back_bush_top": "back_right_top",
            "back_bush_bottom": "back_right_bottom", "backl_bush": "back_left_bush"}.get(value, value)


def points(layout, count):
    try:
        coords = layout["coordinates"]
        if len(coords) != count:
            return None
        result = [[float(p["x"]), float(p["y"])] for p in coords]
        return result if all(math.isfinite(v) for p in result for v in p) else None
    except (KeyError, TypeError, ValueError):
        return None


def archived_catalogue(member):
    reply = member.get("movies") or {}
    if not reply.get("ok"):
        return {}
    result = {}
    for movie in (reply.get("data") or {}).get("movies", []):
        uid, ident = movie.get("unique_id"), movie.get("id")
        if isinstance(uid, str) and uid and type(ident) is int and ident >= 0:
            name = movie.get("name") or uid
            if name == "Christmas Spiri":
                name = "Christmas Spirit"
            if isinstance(name, str):
                result[uid] = name
    return result


def common_movies(members):
    catalogues = [archived_catalogue(m) for m in members]
    common = set.intersection(*(set(c) for c in catalogues))
    labels = {}
    for uid in sorted(common):
        names = {c[uid] for c in catalogues}
        if len(names) == 1:
            labels.setdefault("Movie: " + names.pop(), []).append(uid)
    return sorted(label if len(uids) == 1 else label + " (" + uid + ")"
                  for label, uids in labels.items() for uid in uids)


def archived_width(member, snapshots):
    """Use saved RGB(W) metadata, not a controller request.

    The old group archive did not record width directly; raw movie descriptors
    or a matching captured hardware identity provide it. If neither exists,
    RGB is sufficient for the visual preview; report that width is estimated.
    """
    candidates = set()
    explicit = member.get("width")
    if explicit in (3, 4):
        candidates.add(explicit)
    for movie in ((member.get("movies") or {}).get("data") or {}).get("movies", []):
        width = {"rgb_raw": 3, "rgbw_raw": 4}.get(movie.get("descriptor_type"))
        if width:
            candidates.add(width)
    for snapshot in snapshots.values():
        if not isinstance(snapshot, dict):
            continue
        for item in snapshot.get("devices", []):
            replies = item.get("responses", {})
            gestalt = replies.get("gestalt", {})
            hw = gestalt.get("data") or {}
            mac = str(hw.get("mac", "")).lower().replace(":", "").replace("-", "")
            if (gestalt.get("ok") and mac == member["mac"]
                    and hw.get("number_of_led") == member["led_count"]):
                try:
                    candidates.add(pixel_width(hw))
                except ValueError:
                    pass
    if len(candidates) == 1:
        return candidates.pop(), False
    return 3, True


def static_patterns(layout, count, width, landing=False):
    result = {}
    for label, axis, reverse in (("Static rainbow", "y", False),
                                 ("Static rainbow reversed", "y", True),
                                 ("Horizontal rainbow", "x", False)):
        try:
            result[label] = mapped_rainbow(layout, count, width, axis, reverse)
        except (ValueError, KeyError, TypeError):
            pass
    if landing:
        try:
            result.update(countdown_patterns(layout, count, width))
        except (ValueError, KeyError, TypeError):
            pass
    return result


def geometry(layout, count):
    try:
        return spiral_geometry(layout, count)
    except (ValueError, KeyError, TypeError):
        return None


def pack(patterns, width, indices=None):
    return {label: base64.b64encode(frame if indices is None else
                                    b"".join(frame[i*width:(i+1)*width] for i in indices)).decode("ascii")
            for label, frame in patterns.items()}


def build_group(record, archive):
    """Validate a complete archived group and build the existing preview schema."""
    members = record["members"]
    if not isinstance(members, list) or len(members) < 2:
        raise ValueError("Incomplete archived group")
    if sum(m["role"] == "master" for m in members) != 1:
        raise ValueError("Missing or duplicate master")
    if len({m["mac"] for m in members}) != len(members):
        raise ValueError("Duplicate archived controller")
    if len({controller_slug(m["name"]) for m in members}) != len(members):
        raise ValueError("Duplicate archived controller name")
    total = record["led_count"]
    if type(total) is not int or not 0 < total <= 100000:
        raise ValueError("Invalid archived LED count")
    end = 0
    for member in sorted(members, key=lambda m: m["offset"]):
        count = member["led_count"]
        if (type(count) is not int or count <= 0 or type(member["offset"]) is not int
                or member["offset"] != end or member["size"] != total
                or member["role"] not in ("master", "slave")
                or (member["role"] == "master" and end != 0)):
            raise ValueError("Archived controller offsets/roles are inconsistent")
        end += count
    if end != total:
        raise ValueError("Incomplete archived LED coverage")

    originals = archive.get("_area_manager", {}).get("maps_3d", {})
    maps, aliases = {}, {}
    estimated_widths = []
    for member in members:
        mac, name, count = member["mac"], member["name"], member["led_count"]
        stem = controller_slug(name)
        parent = "light.twinkly_" + stem
        layout = member["layout"]
        coords = points(layout, count)
        source = "2d"
        original = originals.get(mac, {})
        original_layout = original.get("layout", {}) if original.get("led_count") == count else {}
        if coords is None or layout.get("source") != "2d":
            coords = points(original_layout, count)
            source = "3d-projection"
        if coords is None:
            raise ValueError("Missing saved map")
        xs, ys = zip(*coords)
        dx, dy = max(xs)-min(xs), max(ys)-min(ys)
        if dx <= 0 or dy <= 0:
            raise ValueError("Degenerate saved map")
        xy = [[(x-min(xs))/dx, (max(ys)-y)/dy] for x,y in coords]
        width, estimated = archived_width(member, archive)
        if estimated:
            estimated_widths.append(parent)
        name_key = " ".join(name.casefold().split())
        parent_patterns = static_patterns(layout, count, width, name_key == "landing")
        partitions = pane_indices(name_key, count, archive.get("_virtual_panes", {}).get(mac, {}).get("reverse")) if name_key in DEFAULTS else None
        keys = []
        for index, indices in enumerate(partitions or [list(range(count))]):
            if partitions:
                pane_stem = "front_right" if stem == "front_right_bush" else stem
                key = "light.twinkly_" + pane_stem + "_" + slug(pane_label(name, index))
                pane_layout = dict(layout, coordinates=[layout["coordinates"][i] for i in indices])
                own = static_patterns(pane_layout, len(indices), width)
                try:
                    geo_layout = dict(original_layout, coordinates=[original_layout["coordinates"][i] for i in indices])
                except (KeyError, IndexError, TypeError):
                    geo_layout = {}
            else:
                key, own, geo_layout = parent, parent_patterns, original_layout
            maps[key] = {"points": [coords[i] for i in indices],
                         "controller_xy": [xy[i] for i in indices],
                         "geometry": geometry(geo_layout, len(indices)),
                         "source": source, "count": len(indices), "width": width,
                         "patterns": pack(own, width),
                         "parent_patterns": pack(parent_patterns, width, indices)}
            keys.append(key)
        aliases[parent] = keys
    # Same logical bush aliases as the live platform, preserving individual halves.
    for key, pairs in (
        ("light.twinkly_front_left_bush", ("front_left_top", "front_left_bottom")),
        ("light.twinkly_back_right_bush", ("back_right_top", "back_right_bottom")),
    ):
        parts = ["light.twinkly_" + p for p in pairs]
        if all(p in aliases for p in parts):
            aliases[key] = [leaf for p in parts for leaf in aliases[p]]
    aliases[GROUP_KEY] = list(maps)
    if sum(m["count"] for m in maps.values()) != total:
        raise ValueError("Archived preview partition count mismatch")
    return {"maps": maps, "aliases": aliases, "movies": {GROUP_KEY: common_movies(members)},
            "mapping_status": {"source": "archive", "mapped_leds": total,
                               "controllers": len(members), "estimated_widths": estimated_widths,
                               "movie_catalogue_source": "archived"}}


def archive_preview(archive, required_targets):
    """Use only an unambiguous complete archive covering the show targets.

    Never select by LED count alone; old Office-only archives cannot replace
    the full Front group. Never expose archive identities, network addresses,
    tokens, or original private storage records to the browser.
    """
    targets = {t for t in required_targets if t.startswith("light.twinkly_")}
    matches = []
    for record in archive.get("_area_manager", {}).get("groups", {}).values():
        try:
            data = build_group(record, archive)
            if all(t in data["maps"] or data["aliases"].get(t) for t in targets):
                matches.append(data)
        except (KeyError, TypeError, ValueError, IndexError, AttributeError):
            continue
    if len(matches) != 1:
        raise ValueError("No unambiguous complete saved group map covers the Christmas show")
    return matches[0]
