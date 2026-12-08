"""Pure, time-indexed orchestral lighting effects; no Home Assistant I/O."""
from dataclasses import dataclass
import math
import hashlib

PRESETS = {
    "kick": ((255, 145, 35), 0.55),
    "snare": ((255, 225, 185), 0.28),
    "tom_high": ((65, 150, 255), 0.4),
    "tom_low": ((165, 65, 255), 0.65),
    "cymbal": ((255, 200, 65), 1.4),
    "sleigh": ((190, 220, 255), 0.65),
    "strings": ((125, 190, 255), 1.5),
    "pluck": ((160, 205, 255), 0.5),
    "brass": ((255, 180, 40), 1.0),
    "piano": ((255, 210, 140), 0.8),
    "chime": ((255, 245, 200), 1.5),
    "baton": ((255, 195, 45), 0.5),
}
# This legacy public dictionary stays self-contained so existing standalone
# consumers can load this renderer without importing Home Assistant. The
# versioned instrument catalog and regression tests pin the same defaults.

@dataclass(frozen=True)
class Note:
    at_ms: int
    velocity: float = 1.0
    pitch: int = 60
    duration_ms: int = 0
    cue_id: str = ""

    def __post_init__(self):
        if (type(self.at_ms) is not int or self.at_ms < 0
                or type(self.duration_ms) is not int or not 0 <= self.duration_ms <= 60000
                or type(self.pitch) is not int or not 0 <= self.pitch <= 127
                or not math.isfinite(self.velocity) or not 0 <= self.velocity <= 1):
            raise ValueError("Invalid note")

def normalize(points):
    """Aspect-preserving audience-facing XY coordinates, centred at zero."""
    pts = tuple(tuple(float(v) for v in p) for p in points)
    if not pts or any(len(p) != 2 or not all(map(math.isfinite, p)) for p in pts):
        raise ValueError("Expected finite XY coordinates")
    xs, ys = zip(*pts)
    dx, dy = max(xs)-min(xs), max(ys)-min(ys)
    scale = max(dx, dy)
    if scale <= 0:
        raise ValueError("Degenerate fixture")
    cx, cy = (max(xs)+min(xs))/2, (max(ys)+min(ys))/2
    return tuple(((x-cx)/scale, (y-cy)/scale) for x,y in pts)

def _spark(seed, cue, index):
    key = f"{seed}:{cue}:{index}".encode()
    return int.from_bytes(hashlib.sha256(key).digest()[:4], "big") / 2**32

def _band(value, centre, width):
    return max(0.0, 1.0-abs(value-centre)/width)

def scale_rgb(rgb, brightness):
    """Apply one output level to quantized RGB bytes for solos and mixed scenes."""
    if not math.isfinite(brightness) or not 0 <= brightness <= 1:
        raise ValueError("Invalid brightness")
    if brightness == 1:
        return bytes(rgb)
    table = bytes(round(value * brightness) for value in range(256))
    return bytes(rgb).translate(table)

def render(points, preset, notes, time_ms, *, brightness=1.0, seed=0):
    """Return RGB bytes in input LED order, deterministically at absolute time."""
    if preset not in PRESETS or not math.isfinite(brightness) or not 0 <= brightness <= 1:
        raise ValueError("Invalid preset or brightness")
    if type(time_ms) is not int or time_ms < 0:
        raise ValueError("Invalid render time")
    xy = normalize(points)
    xs, ys = zip(*xy)
    span_x, span_y = max(xs)-min(xs), max(ys)-min(ys)
    color, decay = PRESETS[preset]
    active = []
    for note in notes:
        age = (time_ms-note.at_ms)/1000
        hold = note.duration_ms/1000
        if 0 <= age < hold+decay:
            active.append((note, age, hold))
    out = bytearray()
    for i, (x,y) in enumerate(xy):
        radius = math.hypot(x,y)
        # Key and bow positions use the available fixture extent. A narrow
        # window or a one-dimensional string must not lose half its notes.
        key_axis = x/span_x if span_x > 1e-9 else y/span_y
        bow_axis = y/span_y if span_y > 1e-9 else x/span_x
        total = 0.0
        for note, age, hold in active:
            progress = min(1, age/decay)
            envelope = min(1, max(0, 1-max(0, age-hold)/decay))
            if preset == "kick":
                shape = _band(radius, progress*0.85, 0.24)
            elif preset in ("tom_high", "tom_low"):
                side = -1 if preset == "tom_high" else 1
                tom_radius = math.hypot(x-side*0.16, y+side*0.12)
                shape = _band(tom_radius, progress*0.8, 0.2)
            elif preset == "snare":
                shape = _band(x, 0.18 if note.pitch%2 else -0.18, 0.45)
            elif preset in ("cymbal", "sleigh"):
                # Key the grain to geometry rather than wire order, so a
                # reordered map preserves the spatial personality.
                grain = _spark(seed, note.cue_id or note.at_ms,
                               (round(x, 7), round(y, 7)))
                shape = max(0, 1-radius*progress) * (1 if grain > progress else 0.12)
                if preset == "sleigh":
                    shape *= grain
            elif preset == "strings":
                shape = _band(bow_axis, 0.35*math.sin(age*math.pi*2), 0.28)
                envelope *= min(1, age/0.15+0.15)
            elif preset == "pluck":
                position = max(-0.45, min(0.45, (note.pitch-66)/40))
                shape = _band(key_axis, position, 0.12)
                envelope *= math.exp(-age/0.23)
            elif preset == "brass":
                shape = max(0, 1-abs(x)/(0.12+0.65*min(1, age/0.25))) * min(1, max(0,(age*4-y)/0.3))
            elif preset == "piano":
                # Five octaves (C2-C7) cover the score's bass and treble.
                position = max(-0.45, min(0.45, (note.pitch-66)*0.9/60))
                shape = _band(key_axis, position, 0.12)
            elif preset == "chime":
                shape = _band(radius, progress*0.6, 0.3)
            else:
                shape = _band(y, 0.5-progress, 0.18)
            total += note.velocity * envelope * shape
        level = min(1, total)
        out.extend(round(c*level) for c in color)
    return scale_rgb(bytes(out), brightness)

def frame_index(time_ms, fps=15):
    if type(time_ms) is not int or time_ms < 0 or type(fps) is not int or not 1 <= fps <= 60:
        raise ValueError("Invalid clock")
    return time_ms*fps//1000

def frame_time(index, fps=15):
    if type(index) is not int or index < 0 or type(fps) is not int or not 1 <= fps <= 60:
        raise ValueError("Invalid frame index")
    return (index*1000+fps-1)//fps

def pack_rgb(rgb, width):
    if width not in (3,4) or len(rgb)%3:
        raise ValueError("Invalid pixel format")
    return rgb if width == 3 else bytes(v for i in range(0,len(rgb),3) for v in (0,*rgb[i:i+3]))

