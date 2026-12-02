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

def render(points, preset, notes, time_ms, *, brightness=1.0, seed=0):
    """Return RGB bytes in input LED order, deterministically at absolute time."""
    if preset not in PRESETS or not math.isfinite(brightness) or not 0 <= brightness <= 1:
        raise ValueError("Invalid preset or brightness")
    if type(time_ms) is not int or time_ms < 0:
        raise ValueError("Invalid render time")
    xy = normalize(points)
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
        total = 0.0
        for note, age, hold in active:
            progress = min(1, age/decay)
            envelope = min(1, max(0, 1-max(0, age-hold)/decay))
            if preset in ("kick", "tom_high", "tom_low"):
                shape = _band(radius, progress*0.85, 0.24)
            elif preset == "snare":
                shape = _band(x, 0.18 if note.pitch%2 else -0.18, 0.45)
            elif preset in ("cymbal", "sleigh"):
                grain = _spark(seed, note.cue_id or note.at_ms, i)
                shape = max(0, 1-radius*progress) * (1 if grain > progress else 0.12)
                if preset == "sleigh":
                    shape *= grain
            elif preset in ("strings", "pluck"):
                shape = _band(y, 0.35*math.sin(age*math.pi*2), 0.28)
                envelope *= min(1, age/0.15+0.15)
            elif preset == "brass":
                shape = max(0, 1-abs(x)/(0.12+0.65*min(1, age/0.25))) * min(1, max(0,(age*4-y)/0.3))
            elif preset == "piano":
                shape = _band(x, (note.pitch%12)/11-0.5, 0.18)
            elif preset == "chime":
                shape = _band(radius, progress*0.6, 0.3)
            else:
                shape = _band(y, 0.5-progress, 0.18)
            total += note.velocity * envelope * shape
        level = min(1, total)*brightness
        out.extend(round(c*level) for c in color)
    return bytes(out)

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
