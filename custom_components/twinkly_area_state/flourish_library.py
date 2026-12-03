"""Pure, deterministic mapped flourish rendering; no controller I/O."""
import random
import math

PALETTES = {
    "Traditional": ((230, 20, 40), (20, 200, 65), (255, 220, 135)),
    "Winter": ((35, 100, 255), (130, 220, 255), (255, 255, 255)),
    "Royal": ((155, 40, 240), (255, 190, 40), (255, 240, 190)),
    "Candy cane": ((255, 20, 40), (255, 255, 255)),
    "Northern lights": ((30, 230, 150), (120, 75, 230), (50, 150, 255)),
    "Rainbow": ((255, 30, 30), (255, 160, 30), (255, 240, 30),
                (40, 220, 70), (40, 120, 255), (160, 50, 255)),
}
DURATIONS = {"Window pane chase": 20, "Bush chase": 15,
             "Grand illumination": 30, "Candy cane": 20, "Christmas magic": 25, "Countdown": 15}


def choose(options, previous=None, rng=random):
    choices = list(dict.fromkeys(options))
    return rng.choice([x for x in choices if x != previous] or choices) if choices else None


def zones_for(group, name):
    windows = [((mac, tuple(indices)),) for mac, indices in group.chase_zones]
    whole = [((m["mac"], tuple(range(m["led_count"]))),) for m in group.members]
    bush = [z for m, z in zip(group.members, whole) if "bush" in m["name"].lower()]
    if name == "Countdown":
        landing = next((m for m in group.members if m["name"].strip().lower() == "landing"), None)
        if landing is None:
            return []
        patterns = group.patterns.get(landing["mac"], {})
        if not all("Countdown "+str(n) in patterns for n in range(1,6)):
            return []
        return [((landing["mac"], tuple(range(landing["led_count"]))),)]
    if name == "Window pane chase":
        return windows
    if name == "Bush chase":
        return bush
    return list(group.house_zones or whole)


def frame(member, zones, name, palette, elapsed, duration, brightness):
    """Bounded, per-member RGB/RGBW frame; deterministic at any timeline position."""
    out = bytearray(member["led_count"] * member["width"])
    if not zones or duration <= 0:
        return bytes(out)
    t = max(0., min(1., elapsed / duration))
    n = len(zones)
    for j, zone in enumerate(zones):
        if name in ("Window pane chase", "Bush chase"):
            route = max(1, 2 * n - 2)
            k = int(t * route * 2) % route
            k = min(k, route - k)
            gain = 1. if j == k or t > .90 else 0.
        elif name == "Grand illumination":
            gain = min(1., max(0., (t / .65 * n - j)))
            if t > .85:
                gain *= max(0., (1-t)/.15)
        elif name == "Candy cane":
            gain = .85
        else:
            gain = .15 + .85 * max(0., math.sin(elapsed * 3 + j * 2.399))
        colour = palette[(j + (int(elapsed * 2) if name == "Candy cane" else 0)) % len(palette)]
        for mac, indices in zone:
            if mac != member["mac"]:
                continue
            for i in indices:
                if not 0 <= i < member["led_count"]:
                    continue
                sparkle = (.25 + .75 * max(0., math.sin(elapsed * 5 + i * 1.618))) if name == "Christmas magic" else 1.
                rgb = tuple(round(c * brightness / 255 * gain * sparkle) for c in colour)
                pixel = bytes((0, *rgb) if member["width"] == 4 else rgb)
                start = i * member["width"]
                out[start:start + member["width"]] = pixel
    return bytes(out)


def member_frame(group, member, zones, name, palette, elapsed, duration, brightness):
    """The exact live/preview rendering path, including mapped countdown masks."""
    elapsed = max(0, elapsed)
    if name == "Countdown":
        if elapsed < 5:
            digit = max(1, 5-int(elapsed))
            mask = group.patterns[member["mac"]].get("Countdown "+str(digit))
            return (bytes(round(c*brightness/255) for c in mask) if mask
                    else bytes(member["led_count"]*member["width"]))
        return frame(member, zones_for(group, "Grand illumination"), "Grand illumination",
                     palette, elapsed-5, max(1,duration-5), brightness)
    return frame(member, zones, name, palette, elapsed, duration, brightness)
