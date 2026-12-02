"""Read-only full-score preview using existing archived group coordinates."""
import base64
from .orchestra_score import Controller, Fixture, Season, PreparedScore
from .symphony import draft_score, ACTS, COUNTDOWN
from .orchestra import frame_time


def compile_preview(data, roles):
    if not isinstance(roles, dict) or len(roles)>13:
        raise ValueError("Invalid role assignments")
    score = draft_score()
    if set(roles)-({t.role for t in score.tracks}|{"countdown"}):
        raise ValueError("Unknown instrument role")
    maps = data["maps"]
    aliases = data["aliases"]
    selected = {}
    controllers = {}
    points = {}
    fixtures = {}
    occupied = {}
    for role,key in roles.items():
        if not isinstance(key,str):
            raise ValueError("Invalid fixture selection")
        leaves = (key,) if key in maps else tuple(aliases.get(key,()))
        if not leaves or len(set(leaves)) != len(leaves):
            raise ValueError("Unknown or ambiguous fixture: "+key)
        if key not in fixtures:
            pixels, geometry = [], []
            for leaf in leaves:
                if leaf in occupied:
                    raise ValueError("Overlapping fixture selections: "+leaf)
                m = maps[leaf]
                p = m.get("points")
                if m.get("source") != "2d" or not p or len(p)!=m["count"]:
                    raise ValueError("Missing group 2D map: "+leaf)
                occupied[leaf]=key
                controllers[leaf]=Controller(len(p),3)
                points[leaf]=p
                pixels.extend((leaf,i) for i in range(len(p)))
                geometry.extend(p)
            fixtures[key]=Fixture(key,tuple(pixels),tuple(geometry),"preview-only",True)
        selected[role]=key
    if sum(c.count for c in controllers.values())>6000:
        raise ValueError("Preview exceeds 6000 LEDs")
    season=Season("archive-preview",controllers,fixtures,selected)
    return PreparedScore(score,season),points

def preview_chunk(data, roles, start_frame, count, brightness):
    if (type(start_frame) is not int or type(count) is not int
            or not 0<=start_frame<3600 or not 1<=count<=15
            or start_frame+count>3600):
        raise ValueError("Invalid frame chunk")
    prepared,points=compile_preview(data,roles)
    keys=sorted(points)
    frames=[]
    for index in range(start_frame,start_frame+count):
        t=frame_time(index)
        rendered=prepared.render_at(t,brightness)
        frames.append(base64.b64encode(b"".join(rendered[k] for k in keys)).decode("ascii"))
    return {"fps":15,"start_frame":start_frame,"duration_ms":240000,
            "frames":frames,"points":[p for k in keys for p in points[k]],
            "leaves":[{"key":k,"count":len(points[k])} for k in keys],
            "acts":ACTS,"countdown_markers":COUNTDOWN,"optional_skipped":prepared.skipped,
            "format":"RGB","fidelity":"draft 2D score; mapped countdown when assigned; no soundtrack"}
