"""Draft score for visual rehearsal; not an audio-locked production."""
from .orchestra import Note, PRESETS
from .orchestra_score import Score, Track

DURATION = 240000
ACTS = ((0,"Welcome"),(10000,"Percussion"),(30000,"Strings"),
        (46000,"Brass and piano"),(62000,"Uninvited solo"),
        (74000,"Chaos"),(106000,"Silence"),(112000,"Quiet piano"),
        (142000,"Ensemble"),(166000,"Audience"),(180000,"Countdown"),
        (190000,"Finale"),(222000,"Bows"),(232000,"Farewell"))
COUNTDOWN = tuple((185000+i*1000,5-i) for i in range(5))
# Original draft motif; pitch and onset data can later drive music production.
MELODY = (60,64,67,69,67,64,62,65,69,67,65,62,60,64,67,72)

def draft_score():
    notes = {key: [] for key in PRESETS}
    def add(key, at, velocity=0.8, pitch=60, duration=0):
        notes[key].append(Note(at,velocity,pitch,duration,
                              f"{key}-{len(notes[key])}"))
    add("baton", 5000)
    for i,key in enumerate(("kick","snare","tom_high","tom_low","cymbal","sleigh")):
        for j in range(3):
            add(key,10000+i*3000+j*650,pitch=60+j)
    for at in range(28000,30000,250):
        add(("kick","snare","tom_high","tom_low")[(at//250)%4],at)
    for i in range(8):
        add("strings",30000+i*1800,0.65,MELODY[i],1100)
        add("pluck",31000+i*1800,0.45,MELODY[i])
    for i in range(8):
        add("brass",46000+i*1000,0.85,MELODY[i],500)
        add("piano",54000+i*750,0.65,MELODY[i])
    add("chime",61000)
    add("baton",65000,1)
    for at in range(74000,105500,500):
        i=(at-74000)//500
        add(("kick","snare","tom_high","tom_low")[i%4],at,0.85)
        if i%3==0: add("brass",at,0.8,MELODY[i%16],600)
        if i%4==0: add("strings",at,0.7,MELODY[i%16],1000)
        if i%5==0: add("cymbal",at,0.7)
        add("piano",at,0.65,MELODY[i%16])
    for at in range(112000,180000,1000):
        i=(at-112000)//1000
        pitch=MELODY[i%16]
        add("piano",at,0.45 if at<142000 else 0.7,pitch)
        if at>=142000:
            add("strings",at,0.5,pitch,700)
            if i%2==0: add("kick",at,0.4)
            if i%4==0: add("chime",at,0.5)
        if at>=156000 and i%4==0: add("brass",at,0.55,pitch,1200)
    for at in range(180000,190000,1000):
        add("baton",at,0.5)
    for at in range(190000,222000,500):
        i=(at-190000)//500
        pitch=MELODY[i%16]
        add("kick" if i%2==0 else "snare",at,0.9)
        add("piano",at,0.8,pitch)
        if i%2==0: add("strings",at,0.85,pitch,750)
        if i%4==0:
            add("brass",at,0.9,pitch,1200)
            add("cymbal",at,0.85)
            add("chime",at,0.8)
        if i%4==3: add("tom_high",at,0.7); add("tom_low",at+250,0.7)
        add("sleigh",at,0.55)
        add("baton",at,0.6)
    for i,key in enumerate(PRESETS):
        add(key,222000+i*700,0.45,60,200)
    add("baton",233000,0.9)
    for key in ("piano","strings","brass","chime"):
        add(key,237000,0.75,60,1500)
    return Score(DURATION,tuple(Track(key,key,tuple(events),
                 key not in ("pluck","baton","sleigh")) for key,events in notes.items()),
                 ((106000,112000),),seed=2027,countdown=COUNTDOWN)
