"""Preview data from the same pure renderer used by the score compiler."""
import base64
from .orchestra import PRESETS, Note, render, frame_time

def audition(points, preset, *, bpm=120, brightness=0.5, start_frame=0, count=30):
    if type(bpm) is not int or not 40 <= bpm <= 200:
        raise ValueError("Tempo must be 40–200 BPM")
    if type(start_frame) is not int or type(count) is not int or not 0 <= start_frame < 600 or not 1 <= count <= 30:
        raise ValueError("Invalid frame chunk")
    if not 2 <= len(points) <= 6000 or start_frame+count > 600:
        raise ValueError("Preview exceeds bounds")
    if preset not in PRESETS:
        raise ValueError("Unknown instrument")
    beat = 60000 / bpm
    notes = tuple(Note(round(i*beat), 0.8 if i%4 else 1.0,
                       (60,64,67,72)[i%4],
                       round(beat*0.7) if preset in ("strings","brass") else 0,
                       str(i)) for i in range(8))
    duration = round(8*beat+2000)
    frames = []
    for i in range(start_frame,start_frame+count):
        t = frame_time(i)
        rgb = render(points,preset,notes,t,brightness=brightness) if t<duration else bytes(len(points)*3)
        frames.append(base64.b64encode(rgb).decode("ascii"))
    return {"fps":15,"start_frame":start_frame,"duration_ms":duration,
            "count":len(points),"format":"RGB","frames":frames,
            "fidelity":"mapped 2D intended output","preset":preset}
