"""Read-only mapped preview using exactly the same frame renderer as live playback."""
import base64
import math

from .flourish_library import DURATIONS, PALETTES, zones_for, member_frame

FPS = 10
MAX_LEDS = 6000


def preview_chunk(group, archive, name, palette, brightness, start, count):
    if name not in DURATIONS or palette not in PALETTES:
        raise ValueError("Unknown flourish or palette")
    duration = DURATIONS[name]
    if (type(start) is not int or type(count) is not int
            or not 0 <= start < duration*FPS or not 1 <= count <= FPS
            or start+count > duration*FPS or type(brightness) is not int
            or not 1 <= brightness <= 100):
        raise ValueError("Invalid preview range or brightness")
    zones = zones_for(group, name)
    if not zones:
        raise ValueError("This flourish requires a compatible mapped display")
    records = archive.get("_area_manager", {}).get("groups", {})
    points = []
    members = list(group.members)
    if not members or sum(m["led_count"] for m in members) > MAX_LEDS:
        raise ValueError("Invalid preview footprint")
    for m in members:
        saved = next((r for r in records.get(m["uid"], {}).get("members", [])
                      if r.get("mac") == m["mac"] and r.get("led_count") == m["led_count"]
                      and r.get("offset") == m["offset"] and r.get("size") == m["size"]
                      and r.get("role") == m["role"]), {})
        layout = saved.get("layout", {})
        coords = layout.get("coordinates", [])
        if layout.get("source") != "2d" or len(coords) != m["led_count"]:
            raise ValueError("A complete saved group 2D map is required")
        xy = [[float(p["x"]), float(p["y"])] for p in coords]
        if not all(math.isfinite(v) for p in xy for v in p):
            raise ValueError("Invalid saved map")
        points.extend(xy)
    frames = []
    for index in range(start, start+count):
        rgb = bytearray()
        for m in members:
            wire = member_frame(group, m, zones, name, PALETTES[palette],
                                index/FPS, duration, round(brightness*255/100))
            if m["width"] == 4:
                for i in range(0,len(wire),4):
                    rgb.extend(wire[i+1:i+4])
            elif m["width"] == 3:
                rgb.extend(wire)
            else:
                raise ValueError("Unsupported controller format")
        if len(rgb) != len(points)*3:
            raise ValueError("Invalid frame length")
        frames.append(base64.b64encode(rgb).decode("ascii"))
    return {"fps":FPS, "duration":duration, "start":start, "points":points,
            "frames":frames, "format":"RGB", "name":name, "palette":palette}


def preview_house_frames(name, palette, start, count, duration, enabled):
    """Use the same room cue planner as physical playback, without HA writes."""
    from .house_flourish import room_cues
    if not enabled or name == "Bush chase":
        return []
    return [room_cues(name, PALETTES[palette], index / FPS, duration)
            for index in range(start, start + count)]
