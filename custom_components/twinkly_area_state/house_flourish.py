"""Pure occupancy and room cue policy for optional Front flourish participation."""
import math

HOUSEHOLD = ("person.bruce_hartley", "person.sarah_hartley",
             "person.sophie_hartley", "person.kate_hartley")
POLICIES = ("never", "away", "always")
ROOMS = ("house:office", "house:bar", "house:landing", "house:lounge",
         "house:master_bedroom", "house:hall", "house:kitchen_disco",
         "house:downstairs_loo")
WHITE = (255, 177, 110)

def permitted(policy, states, household=HOUSEHOLD):
    if policy == "never":
        return False
    if policy == "always":
        return True
    if policy != "away" or not household:
        return False
    zone = states.get("zone.home")
    try:
        if float(zone.state) != 0:
            return False
    except (AttributeError, TypeError, ValueError):
        return False
    for entity_id in household:
        state = states.get(entity_id)
        if state is None or state.state in ("home", "unknown", "unavailable", ""):
            return False
    return True

def room_cues(name, colors, elapsed, duration):
    """Complete discrete room states; no direct device calls or car actions."""
    if not colors or not math.isfinite(elapsed) or not math.isfinite(duration) or duration <= 0:
        raise ValueError("Invalid flourish timing or palette")
    if name not in ("Window pane chase", "Bush chase", "Grand illumination",
                    "Candy cane", "Christmas magic", "Countdown"):
        raise ValueError("Unknown flourish")
    lit = {}
    phase = max(0, min(0.999999, elapsed / duration))
    step = int(max(0, elapsed) / 2)
    if 0 <= elapsed < duration:
        if name == "Window pane chase":
            lit[ROOMS[step % len(ROOMS)]] = colors[step % len(colors)]
        elif name == "Grand illumination":
            lit.update((room, colors[i % len(colors)]) for i, room in
                       enumerate(ROOMS[:max(1, int(phase * len(ROOMS)) + 1)]))
        elif name in ("Christmas magic", "Candy cane"):
            lit.update((room, colors[(step+i) % len(colors)]) for i, room in enumerate(ROOMS))
            lit.pop("house:hall" if step % 2 else "house:kitchen_disco", None)
        elif name == "Countdown":
            if step % 2 == 0:
                lit["house:landing"] = WHITE
        # Bush chase deliberately remains exterior-only.
    return [{"targets": [room], **({"rgb": list(lit[room]), "brightness": 128}
             if room in lit else {"off": True})} for room in ROOMS]
