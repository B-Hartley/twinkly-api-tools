"""Immutable season bindings and deterministic score rendering (issue #80).

This module deliberately performs no HA or network calls.
"""
from dataclasses import dataclass
from types import MappingProxyType
import math
from .orchestra import Note, PRESETS, normalize, render, pack_rgb, frame_time, scale_rgb

_DIGITS = {
    1: ("010","110","010","010","111"),
    2: ("111","001","111","100","111"),
    3: ("111","001","111","001","111"),
    4: ("101","101","111","001","001"),
    5: ("111","100","111","001","111"),
}

def digit_frame(points, digit, brightness):
    """Project a 3x5 glyph into the audience-facing mapped XY plane."""
    xs, ys = zip(*points)
    dx,dy=max(xs)-min(xs),max(ys)-min(ys)
    if dx<=0 or dy<=0:
        raise ValueError("Countdown requires a nondegenerate XY map")
    scale=min(dx/3,dy/5)*1.001
    cx,cy=(max(xs)+min(xs))/2,(max(ys)+min(ys))/2
    result=bytearray()
    for x,y in points:
        u,v=(x-cx)/scale+1.5,(cy-y)/scale+2.5
        on=0<=v<5 and 0<=u<3 and _DIGITS[digit][int(v)][int(u)]=="1"
        result.extend((round(255*brightness),round(220*brightness),round(140*brightness)) if on else (0,0,0))
    return bytes(result)

@dataclass(frozen=True)
class Controller:
    count: int
    width: int

    def __post_init__(self):
        if type(self.count) is not int or self.count <= 0 or self.width not in (3, 4):
            raise ValueError("Invalid controller")

@dataclass(frozen=True)
class Fixture:
    key: str
    # Ordered (controller key, local wire index) pairs; points correspond exactly.
    pixels: tuple
    points: tuple
    geometry_revision: str
    reviewed: bool = False

    def __post_init__(self):
        object.__setattr__(self, "pixels", tuple(tuple(p) for p in self.pixels))
        object.__setattr__(self, "points", tuple(tuple(p) for p in self.points))
        if not self.key or not self.geometry_revision or len(self.pixels) != len(self.points):
            raise ValueError("Invalid fixture identity or geometry")
        normalize(self.points)
        if len(set(self.pixels)) != len(self.pixels):
            raise ValueError("Duplicate fixture pixels")

@dataclass(frozen=True)
class Season:
    revision: str
    controllers: object
    fixtures: object
    roles: object

    def __post_init__(self):
        for name in ("controllers", "fixtures", "roles"):
            object.__setattr__(self, name, MappingProxyType(dict(getattr(self, name))))
        if not self.revision:
            raise ValueError("Missing season revision")
        occupied = set()
        for key, fixture in self.fixtures.items():
            if key != fixture.key:
                raise ValueError("Fixture key mismatch")
            for controller, index in fixture.pixels:
                if controller not in self.controllers or type(index) is not int or not 0 <= index < self.controllers[controller].count:
                    raise ValueError("Pixel outside controller: " + key)
                if (controller, index) in occupied:
                    raise ValueError("Overlapping atomic fixtures: " + key)
                occupied.add((controller, index))
        if any(key not in self.fixtures for key in self.roles.values()):
            raise ValueError("Unknown role binding")

@dataclass(frozen=True)
class Track:
    role: str
    preset: str
    notes: tuple
    required: bool = True

    def __post_init__(self):
        object.__setattr__(self, "notes", tuple(self.notes))
        if not self.role or self.preset not in PRESETS or any(not isinstance(n, Note) for n in self.notes):
            raise ValueError("Invalid score track")

@dataclass(frozen=True)
class Score:
    duration_ms: int
    tracks: tuple
    blackouts: tuple = ()
    seed: int = 0
    countdown: tuple = ()

    def __post_init__(self):
        object.__setattr__(self, "tracks", tuple(self.tracks))
        object.__setattr__(self, "blackouts", tuple(tuple(b) for b in self.blackouts))
        if type(self.duration_ms) is not int or self.duration_ms <= 0:
            raise ValueError("Invalid score duration")
        object.__setattr__(self, "countdown", tuple(tuple(c) for c in self.countdown))
        if any(type(at) is not int or not 0 <= at <= self.duration_ms-1000 or digit not in _DIGITS for at,digit in self.countdown):
            raise ValueError("Invalid countdown")
        if any(b[0] < a[0]+1000 for a,b in zip(self.countdown,self.countdown[1:])):
            raise ValueError("Overlapping countdown")
        for track in self.tracks:
            if any(n.at_ms >= self.duration_ms for n in track.notes):
                raise ValueError("Note outside score")
        if any(not 0 <= a < b <= self.duration_ms for a,b in self.blackouts):
            raise ValueError("Invalid blackout")

class PreparedScore:
    def __init__(self, score, season):
        self.score, self.season = score, season
        bindings = []
        skipped = []
        for track in score.tracks:
            fixture = season.fixtures.get(season.roles.get(track.role))
            if fixture is None or not fixture.reviewed:
                if track.required:
                    raise ValueError("Missing or unreviewed role: " + track.role)
                skipped.append(track.role)
                continue
            bindings.append((track, fixture))
        self.bindings = tuple(bindings)
        self.skipped = tuple(skipped)
        self.countdown_fixture = season.fixtures.get(season.roles.get("countdown"))
        if self.countdown_fixture:
            if not self.countdown_fixture.reviewed:
                raise ValueError("Unreviewed countdown fixture")
            for _,digit in score.countdown:
                if not any(digit_frame(self.countdown_fixture.points,digit,1)):
                    raise ValueError("Countdown glyph has no mapped pixels")

    def render_at(self, time_ms, brightness=1.0):
        """Final per-controller wire bytes, also suitable for preview/export."""
        if type(time_ms) is not int or not 0 <= time_ms <= self.score.duration_ms:
            raise ValueError("Time outside score")
        if not math.isfinite(brightness) or not 0 <= brightness <= 1:
            raise ValueError("Invalid brightness")
        frames = {key: bytearray(c.count*3) for key,c in self.season.controllers.items()}
        if time_ms < self.score.duration_ms and not any(a <= time_ms < b for a,b in self.score.blackouts):
            for track, fixture in self.bindings:
                rgb = render(fixture.points, track.preset, track.notes, time_ms,
                             seed=self.score.seed)
                for i,(controller,index) in enumerate(fixture.pixels):
                    frame = frames[controller]
                    for channel in range(3):
                        offset = index*3+channel
                        frame[offset] = min(255, frame[offset]+rgb[i*3+channel])
        digit = next((d for at,d in self.score.countdown if at <= time_ms < at+1000),None)
        if digit is not None and self.countdown_fixture and not any(a <= time_ms < b for a,b in self.score.blackouts):
            fixture = self.countdown_fixture
            glyph = digit_frame(fixture.points,digit,1.0)
            frames = {key: bytearray(c.count*3) for key,c in self.season.controllers.items()}
            for i,(controller,index) in enumerate(fixture.pixels):
                frames[controller][index*3:index*3+3] = glyph[i*3:i*3+3]
        # Brightness is an output limit for the complete scene. Applying it to
        # each track before addition lets overlapping roles exceed that limit.
        # Scale once after mixing and countdown override, before wire packing.
        return {key: pack_rgb(scale_rgb(frame, brightness), self.season.controllers[key].width)
                for key,frame in frames.items()}

    def render_frame(self, index, fps=15, brightness=1.0):
        return self.render_at(frame_time(index, fps), brightness)
