"""Preview data from the same pure renderer used by the score compiler."""
import base64
from math import isfinite
from dataclasses import asdict
from .orchestra import PRESETS, Note, render, frame_time
from .orchestra_instruments import INSTRUMENTS, LIBRARY_VERSION


def instrument_fixtures(data):
    """Resolve complete, bounded 2D fixtures; never expose private metadata."""
    maps, aliases = data["maps"], data["aliases"]
    fixtures = {}
    for key in set(maps) | set(aliases):
        leaves = [key] if key in maps else aliases[key]
        if not leaves or len(leaves) != len(set(leaves)):
            continue
        selected = [maps.get(leaf, {}) for leaf in leaves]
        if any(m.get("source") != "2d" or not m.get("points")
               or len(m["points"]) != m.get("count") for m in selected):
            continue
        count = sum(len(m["points"]) for m in selected)
        if not 2 <= count <= 6000:
            continue
        coords = [p for m in selected for p in m["points"]]
        if any(not isinstance(p, (list, tuple)) or len(p) != 2
               or any(type(v) not in (int, float) or not isfinite(v) for v in p)
               for p in coords):
            continue
        if len({tuple(p) for p in coords}) < 2:
            continue
        fixtures[key] = {"leaves": list(leaves), "points": coords}
    return fixtures


def audition_notes(preset, bpm=120):
    """The instrument's eight-beat phrase, shared by MIDI and light auditions."""
    if type(bpm) is not int or not 40 <= bpm <= 200:
        raise ValueError("Tempo must be 40–200 BPM")
    if preset not in INSTRUMENTS:
        raise ValueError("Unknown instrument")
    beat = 60000 / bpm
    return tuple(Note(round(event.beat*beat), event.velocity, event.pitch,
                      round(event.beats*beat), f"{preset}-audition-{i}")
                 for i, event in enumerate(INSTRUMENTS[preset].phrase))


def audition_duration_ms(bpm=120):
    if type(bpm) is not int or not 40 <= bpm <= 200:
        raise ValueError("Tempo must be 40–200 BPM")
    return round(8*60000/bpm+2000)

def audition(points, preset, *, bpm=120, brightness=0.5, start_frame=0, count=30):
    if type(bpm) is not int or not 40 <= bpm <= 200:
        raise ValueError("Tempo must be 40–200 BPM")
    if type(start_frame) is not int or type(count) is not int or not 0 <= start_frame < 600 or not 1 <= count <= 30:
        raise ValueError("Invalid frame chunk")
    if not 2 <= len(points) <= 6000 or start_frame+count > 600:
        raise ValueError("Preview exceeds bounds")
    if preset not in PRESETS:
        raise ValueError("Unknown instrument")
    notes = audition_notes(preset, bpm)
    duration = audition_duration_ms(bpm)
    frames = []
    for i in range(start_frame,start_frame+count):
        t = frame_time(i)
        rgb = render(points,preset,notes,t,brightness=brightness) if t<duration else bytes(len(points)*3)
        frames.append(base64.b64encode(rgb).decode("ascii"))
    return {"fps":15,"start_frame":start_frame,"duration_ms":duration,
            "count":len(points),"format":"RGB","frames":frames,
            "fidelity":"mapped 2D intended output","preset":preset,
            "library_version":LIBRARY_VERSION,
            "instrument":asdict(INSTRUMENTS[preset])}

