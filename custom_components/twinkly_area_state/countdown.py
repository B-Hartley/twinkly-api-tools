"""Pure seven-segment digit masks for the joined Landing window."""
import math

# Screen coordinates: x increases right, y increases downward.
SEGMENTS = {
    "a": (.20,.13,.80,.13), "b": (.82,.19,.82,.44),
    "c": (.82,.56,.82,.82), "d": (.20,.87,.80,.87),
    "e": (.18,.56,.18,.82), "f": (.18,.19,.18,.44),
    "g": (.20,.50,.80,.50),
}
DIGITS = {
    0: "abcdef", 1: "bc", 2: "abged", 3: "abgcd", 4: "fgbc",
    5: "afgcd", 6: "afgecd", 7: "abc", 8: "abcdefg", 9: "abcdfg",
}

def _distance(x,y,line):
    x1,y1,x2,y2=line
    dx,dy=x2-x1,y2-y1
    t=max(0,min(1,((x-x1)*dx+(y-y1)*dy)/(dx*dx+dy*dy)))
    return math.hypot(x-x1-t*dx,y-y1-t*dy)

def countdown_patterns(layout,count,width):
    """Build thirty fixed gold RGB(W) frames; preserve exact wire order."""
    if layout.get("source")!="2d" or count!=210 or width not in (3,4):
        raise ValueError("Countdown needs the captured 210-LED Landing 2D map")
    points=layout.get("coordinates",[])
    if len(points)!=count:
        raise ValueError("Incorrect Landing map length")
    xy=[(float(p["x"]),float(p["y"])) for p in points]
    if not all(math.isfinite(v) for p in xy for v in p):
        raise ValueError("Invalid Landing coordinates")
    left,right=min(p[0] for p in xy),max(p[0] for p in xy)
    bottom,top=min(p[1] for p in xy),max(p[1] for p in xy)
    if right-left<=1e-9 or top-bottom<=1e-9:
        raise ValueError("Degenerate Landing map")
    xy=[((x-left)/(right-left),(top-y)/(top-bottom)) for x,y in xy]
    gold=bytes((0,255,190,65) if width==4 else (255,190,65))
    black=bytes(width)
    # Two narrow digits, each centred in its own half of the window.
    # Keep the original full-window geometry for the final nine seconds.
    def masks(points, radius):
        return {
            segment: {i for i, x, y in points if _distance(x, y, line) <= radius}
            for segment, line in SEGMENTS.items()
        }

    full = masks([(i, x, y) for i, (x, y) in enumerate(xy)], .105)
    halves = []
    for side in (0, 1):
        pane = [(i, x, y) for i, (x, y) in enumerate(xy) if (x >= .5) == side]
        lo = min(x for _, x, _ in pane)
        span = max(x for _, x, _ in pane) - lo
        if not span:
            raise ValueError("Degenerate Landing pane")
        # Inset the outermost LED columns to meet the vertical strokes.
        halves.append(masks([(i, .10 + .80 * (x - lo) / span, y)
                             for i, x, y in pane], .115))

    def lit(mask, digit):
        return set().union(*(mask[seg] for seg in DIGITS[digit]))

    frames = {}
    for number in range(30, 0, -1):
        tens, units = divmod(number, 10)
        on = (lit(halves[0], tens) | lit(halves[1], units)
              if tens else lit(full, units))
        if not on or len(on) == count:
            raise ValueError("Degenerate countdown digit mask")
        frames[f"Countdown {number}"] = b"".join(
            gold if i in on else black for i in range(count)
        )
    if len(set(frames.values())) != len(frames):
        raise ValueError("Countdown digit masks are not distinct")
    return frames
