"""Offline standard MIDI export of the original orchestral event score.

No audio device, network or Home Assistant service is used. The MIDI is a
production draft, not a finished or released soundtrack.
"""
import struct
from .symphony import draft_score, ACTS, COUNTDOWN

# General MIDI zero-based programs and percussion notes.
PROGRAMS={"strings":48,"pluck":45,"brass":61,"piano":0,"chime":14,"baton":9}
DRUMS={"kick":36,"snare":38,"tom_high":50,"tom_low":45,"cymbal":49,"sleigh":83}
DIVISION=500  # 120 BPM => one tick per millisecond

def _vlq(value):
    if not 0<=value<=0x0fffffff:
        raise ValueError("Invalid MIDI delta")
    result=[value&127]
    value >>= 7
    while value:
        result.insert(0,(value&127)|128)
        value >>= 7
    return bytes(result)

def _meta(kind,data):
    return bytes((255,kind))+_vlq(len(data))+data

def _track(events,duration):
    out=bytearray()
    previous=0
    for at,priority,data in sorted(events,key=lambda event:(event[0],event[1])):
        if not previous<=at<=duration:
            raise ValueError("MIDI event outside score")
        out.extend(_vlq(at-previous))
        out.extend(data)
        previous=at
    out.extend(_vlq(duration-previous))
    out.extend(b"\xff\x2f\x00")
    return b"MTrk"+struct.pack(">I",len(out))+out

def export_midi(score=None):
    score=draft_score() if score is None else score
    duration=score.duration_ms
    events=[(0,0,_meta(3,b"The Great Christmas Symphony")),
            (0,1,_meta(81,b"\x07\xa1\x20")),
            (0,2,_meta(88,b"\x04\x02\x18\x08"))]
    for at,label in ACTS:
        if at<duration:
            events.append((at,3,_meta(6,label.encode("ascii"))))
    for at,digit in score.countdown:
        events.append((at,3,_meta(6,("Countdown "+str(digit)).encode("ascii"))))
    tracks=[_track(events,duration)]
    for channel,(role,program) in enumerate(PROGRAMS.items()):
        notes=[n for t in score.tracks if t.role==role for n in t.notes]
        events=[(0,0,_meta(3,role.encode("ascii"))),(0,1,bytes((0xc0|channel,program)))]
        _notes(events,notes,channel,duration)
        tracks.append(_track(events,duration))
    events=[(0,0,_meta(3,b"Percussion"))]
    for role,pitch in DRUMS.items():
        notes=[n for t in score.tracks if t.role==role for n in t.notes]
        _notes(events,notes,9,duration,pitch)
    tracks.append(_track(events,duration))
    return b"MThd"+struct.pack(">IHHH",6,1,len(tracks),DIVISION)+b"".join(tracks)

def _notes(events,notes,channel,duration,drum=None):
    # Merge overlapping repetitions of a pitch by ending the earlier note
    # before its successor. Note-off sorts before note-on at the same tick.
    by_pitch={}
    for note in notes:
        if note.velocity>0:
            by_pitch.setdefault(drum if drum is not None else note.pitch,[]).append(note)
    for pitch,sequence in by_pitch.items():
        sequence.sort(key=lambda n:n.at_ms)
        for i,note in enumerate(sequence):
            end=min(duration,note.at_ms+(note.duration_ms or (100 if drum is not None else 300)))
            if i+1<len(sequence):
                end=min(end,sequence[i+1].at_ms)
            if end<=note.at_ms:
                continue
            velocity=max(1,min(127,round(note.velocity*127)))
            events.append((note.at_ms,2,bytes((0x90|channel,pitch,velocity))))
            events.append((end,1,bytes((0x80|channel,pitch,0))))

if __name__=="__main__":
    import argparse
    from pathlib import Path
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    args.output.write_bytes(export_midi())
