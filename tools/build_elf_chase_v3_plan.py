#!/usr/bin/env python3
"""Build the separate V3 score without altering either existing programme.

The gold house lights are the elf. Ice-white frontage fairy lights follow the
same route with one or two stops of separation, including repeat hall visits.
The final hide and reveal keep the existing soundtrack timings.
This is an offline authoring tool and cannot contact lights, Sonos or the car.
"""
import argparse
import json
from pathlib import Path

from build_christmas_plan import (
    ALL, BUSH_ROUTE, BUSHES, FRONT, GOLD, GREEN, ICE, ICICLES,
    PREFIX, RED, TREE, WINDOWS, WINDOW_ROUTE,
)
from build_house_chase_plan import HOUSE_ROOMS, MOVIES, PURSUIT_WINDOWS

ROOT = Path(__file__).resolve().parents[1]
LANDING = PREFIX + "landing"
DURATION = 212
# The final spoken 'One' still gets its own visible beat; subsequent
# movies lead their reaction lines by a full second.
MOVIE_STARTS = (160.8, 166, 172, 178, 184, 190)
# V3-only individual approach lights; retain group aliases for blackout/car.
SPLIT_ROOMS = {
    "house:drive": ("house:drive_1", "house:drive_2"),
    "house:front_door": ("house:front_door_1", "house:front_door_2"),
}
V3_HOUSE_ROOMS = {
    **HOUSE_ROOMS,
    "house:garage": "light.garage_light",
    "house:drive_1": "light.drive_1",
    "house:drive_2": "light.drive_2",
    "house:front_door_1": "light.front_door_1",
    "house:front_door_2": "light.front_door_2",
}
HOUSE_ROUTE = list(HOUSE_ROOMS)
HOUSE_RESET = list(V3_HOUSE_ROOMS)
FAIRY_WINDOWS = dict(zip(HOUSE_ROUTE, PURSUIT_WINDOWS))
# The hall has no separate mapped exterior window: distinguish its proxy
# from the upstairs landing by using opposite panes of the existing pair.
FAIRY_WINDOWS["house:garage"] = FAIRY_WINDOWS["house:drive"][:1]
FAIRY_WINDOWS["house:hall"] = FAIRY_WINDOWS["house:hall"][:1]
FAIRY_WINDOWS["house:landing"] = FAIRY_WINDOWS["house:landing"][1:]
# Action cues lead the spoken reactions, not the reverse.
# Door, hall and loo are all visible before the 64s room-to-room line.
VISITS = [
    {"room": "house:drive", "elf_at": 55.5, "fairy_at": 57.5},
    {"room": "house:garage", "elf_at": 57.5, "fairy_at": 59.5},
    {"room": "house:front_door", "elf_at": 59.5, "fairy_at": 61.5},
    {"room": "house:hall", "elf_at": 61.5, "fairy_at": 63},
    {"room": "house:downstairs_loo", "elf_at": 63, "fairy_at": 65},
    {"room": "house:hall", "elf_at": 65, "fairy_at": 67},
    {"room": "house:lounge", "elf_at": 67, "fairy_at": 69},
    {"room": "house:hall", "elf_at": 69, "fairy_at": 72.5},
    {"room": "house:bar", "elf_at": 71, "fairy_at": 73},
    {"room": "house:hall", "elf_at": 73, "fairy_at": 75.5},
    {"room": "house:downstairs_loo", "elf_at": 75, "fairy_at": 77},
    {"room": "house:hall", "elf_at": 77, "fairy_at": 79},
    {"room": "house:lounge", "elf_at": 79, "fairy_at": 81},
    {"room": "house:hall", "elf_at": 81, "fairy_at": 83},
    {"room": "house:downstairs_loo", "elf_at": 83, "fairy_at": 85},
    {"room": "house:hall", "elf_at": 85, "fairy_at": 87},
    {"room": "house:bar", "elf_at": 87, "fairy_at": 89},
    {"room": "house:hall", "elf_at": 89, "fairy_at": 91},
    {"room": "house:landing", "elf_at": 91, "fairy_at": 93},
    {"room": "house:office", "elf_at": 92.5, "fairy_at": 94.5},
    {"room": "house:landing", "elf_at": 94.5, "fairy_at": 96.5},
    {"room": "house:master_bedroom", "elf_at": 96.5, "fairy_at": 99},
    {"room": "house:landing", "elf_at": 99, "fairy_at": 101},
    {"room": "house:office", "elf_at": 101, "fairy_at": 103},
    {"room": "house:landing", "elf_at": 103, "fairy_at": 105},
    {"room": "house:master_bedroom", "elf_at": 105, "fairy_at": 107},
    {"room": "house:landing", "elf_at": 107, "fairy_at": 109.5},
    {"room": "house:office", "elf_at": 109, "fairy_at": 111},
    {"room": "house:landing", "elf_at": 111, "fairy_at": 112.5},
    {"room": "house:master_bedroom", "elf_at": 112.5, "fairy_at": 115},
    {"room": "house:landing", "elf_at": 115, "fairy_at": 117.5},
    {"room": "house:office", "elf_at": 117, "fairy_at": 119},
    {"room": "house:landing", "elf_at": 119, "fairy_at": 122.5},
    {"room": "house:master_bedroom", "elf_at": 121, "fairy_at": 123},
    {"room": "house:landing", "elf_at": 123, "fairy_at": 125.5},
    {"room": "house:office", "elf_at": 125, "fairy_at": 127},
    {"room": "house:landing", "elf_at": 127, "fairy_at": 129},
    {"room": "house:master_bedroom", "elf_at": 129, "fairy_at": 131},
    {"room": "house:landing", "elf_at": 131, "fairy_at": 132.5},
    {"room": "house:master_bedroom", "elf_at": 132.5, "fairy_at": 141},
]


def build():
    narration = json.loads((ROOT / "tools/elf_chase_v3_narration.json").read_text())
    events = []

    def cue(at, targets, **data):
        events.append({"absolute": round(at, 6), "targets": list(targets), **data})

    def off(at):
        cue(at, [FRONT], off=True)

    def solid(at, targets, rgb=GOLD, brightness=190):
        cue(at, targets, rgb=rgb, brightness=brightness)

    def solo(at, target, rgb=GOLD, brightness=190):
        off(at)
        solid(at, [target], rgb, brightness)

    def elf(at, room):
        cue(at, HOUSE_RESET, off=True)
        if room in SPLIT_ROOMS:
            first, second = SPLIT_ROOMS[room]
            solid(at, [first], GOLD, 255)
            cue(at + 1, [first], off=True)
            solid(at + 1, [second], GOLD, 255)
        else:
            solid(at, [room], GOLD, 255)

    def fairies(at, room, visit_index):
        off(at)
        targets = FAIRY_WINDOWS[room]
        # Alternate moving blue spirals on mapped window panes. The driveway
        # and icicles stay solid; missing 3D maps safely fall back to ice blue.
        if all(target in WINDOWS for target in targets):
            effects = ("Double helix", "Rising spiral", "Falling spiral")
            effect = effects[visit_index % len(effects)]
            cue(at, targets, rgb=ICE, brightness=255, effect=effect, fallback_rgb=ICE)
        else:
            solid(at, targets, ICE, 255)

    off(0)
    cue(0, HOUSE_RESET, off=True)
    palette = [RED, GREEN, GOLD, ICE, GREEN, GOLD]
    for i, target in enumerate(BUSH_ROUTE):
        solo(9 + i * 1.25, target, palette[i], 150)
    for i, target in enumerate(reversed(BUSH_ROUTE)):
        solo(16.5 + i * .38, target, GOLD, 180)
    for i, target in enumerate(WINDOW_ROUTE):
        solo(19 + i * .92, target, palette[i % len(palette)], 170)
    # Santa's sparkle / magic introductions: mapped moving effects, with
    # bright colour pulses that still work on unmapped controllers.
    off(35.6)
    cue(35.6, [TREE], rgb=GOLD, brightness=255, effect="Rainbow spiral", fallback_rgb=GOLD)
    cue(37.5, [TREE], rgb=GOLD, brightness=255, effect="Double helix", fallback_rgb=GOLD)
    cue(38.6, [TREE], rgb=ICE, brightness=255, effect="Rising spiral", fallback_rgb=ICE)
    off(39.6)
    cue(39.6, [ICICLES], rgb=ICE, brightness=255, effect="Falling spiral", fallback_rgb=ICE)
    cue(41.5, [ICICLES], rgb=[255, 255, 255], brightness=255, effect="Falling spiral", fallback_rgb=[255, 255, 255])
    cue(42.5, [ICICLES], rgb=ICE, brightness=255, effect="Double helix", fallback_rgb=ICE)
    cue(43.6, [ICICLES], rgb=GOLD, brightness=255, effect="Falling spiral", fallback_rgb=GOLD)
    off(45)
    solid(45, BUSHES[::2], RED, 180)
    solid(45, BUSHES[1::2], GREEN, 180)
    solid(45, [TREE], GOLD, 210)
    solid(45, [ICICLES], ICE, 170)
    for wave in range(4):
        cue(45 + wave * 1.5, WINDOWS[wave::4], effect="Static rainbow", brightness=210)

    # Compensate for five seconds of physical headlight latency. Refresh 30s
    # and 5s before each flash command; leave the driveway before the commentary.
    cue(23, ["house:drive"], off=True, car_wake="v3_first")
    off(52)
    solid(52, [TREE], GOLD, 80)
    cue(48, ["house:drive"], off=True, car_wake="v3_first_extra")
    cue(53, ["house:drive"], off=True, car_flash="v3_first")
    # Each indexed visit is followed in order; no skipped rooms or three-stop gap.
    for index, visit in enumerate(VISITS):
        elf(visit["elf_at"], visit["room"])
        fairies(visit["fairy_at"], visit["room"], index)
    # A brief hiding glimpse, then the fairies catch him in the bedroom.
    cue(133.5, HOUSE_RESET, off=True)
    elf(141, "house:master_bedroom")
    solid(146, ALL, GOLD, 220)
    cue(150, HOUSE_RESET, off=True)
    solid(150, ALL, GOLD, 240)

    off(156)
    for i, digit in enumerate((5, 4, 3, 2, 1)):
        cue(156 + i, [LANDING], effect=f"Countdown {digit}", brightness=255)
    for at, name in zip(MOVIE_STARTS, MOVIES):
        cue(at, [FRONT], effect="Movie: " + name, brightness=255)
    # Refresh the car 30 seconds before Santa's farewell reminder. These
    # named drive-off cues leave the stored movie and other lights untouched.
    cue(169.4, ["house:drive"], off=True, car_wake="v3_farewell")
    cue(194.4, ["house:drive"], off=True, car_wake="v3_farewell_extra")
    cue(199.4, ["house:drive"], off=True, car_flash="v3_farewell")

    chapters = [
        ("welcome", "A little Christmas magic", 0),
        ("bushes", "Whole bushes, one by one", 9),
        ("windows", "Every individual window pane", 19),
        ("tree", "Christmas tree", 36),
        ("icicles", "Winter magic", 40),
        ("colours", "Christmas colours", 45),
        ("car", "The elf tries the car", 52),
        ("headlights", "The headlights spot him", 58),
        ("first_escape", "Two rooms ahead", 64),
        ("second_escape", "Through the hall, then upstairs", 90),
        ("double_back", "The elf doubles back", 114),
        ("hide_and_seek", "Where is he hiding?", 134),
        ("found", "The fairy lights find the elf", 142),
        ("finale_setup", "The big finale", 150),
        ("countdown", "Count us in", 156),
        *[(f"finale_{i + 1}", f"Finale surprise {i + 1}", 161 + i * 6)
          for i in range(len(MOVIES))],
        ("farewell", "A Christmas farewell", 197),
    ]
    sections = []
    for i, (ident, title, start) in enumerate(chapters):
        end = chapters[i + 1][2] if i + 1 < len(chapters) else DURATION
        cues = [{"at": round(event["absolute"] - start, 6),
                 **{key: value for key, value in event.items() if key != "absolute"}}
                for event in sorted(events, key=lambda event: event["absolute"])
                if start <= event["absolute"] < end]
        sections.append({"id": ident, "title": title, "start": start,
                         "duration": end - start, "cues": cues})
    return {
        "schema_version": 2,
        "name": "The Elf, the Car and the Fairy Lights",
        "variant": "elf_chase_v3",
        "speaker": "media_player.sonos_move",
        "soundtrack": {"file": "christmas_show_elf_chase_v3.mp3", "duration": DURATION,
                       "title": "The Elf, the Car and the Fairy Lights", "version": 3,
                       "available": True},
        "requires_stored_movies": True,
        "required_movies": MOVIES,
        "voice": narration["voice"],
        "targets": ALL + [FRONT, LANDING] + HOUSE_RESET,
        "house_rooms": V3_HOUSE_ROOMS,
        "zones": {"bushes": BUSH_ROUTE, "windows": WINDOW_ROUTE,
                  "tree": [TREE], "icicles": [ICICLES], "house": HOUSE_RESET},
        "routes": {"house_chase": [visit["room"] for visit in VISITS], "fairy_pursuit": FAIRY_WINDOWS},
        "chase": {"elf_colour": GOLD, "fairy_colour": ICE,
                  "visits": VISITS, "max_lag_stops": 2, "hide_at": 133.5, "find_at": 141},
        "car": {"wake": "during Prepare", "first_refresh_at": 23, "first_extra_wake_at": 48,
                "headlights_at": 53, "trigger": "explicit v3_first flash", "maximum_flashes": 2,
                "farewell": {"id": "v3_farewell", "wake_at": 169.4, "extra_wake_at": 194.4,
                             "headlights_at": 199.4, "requires_refresh_wake": True}},
        "countdown": {"start": 156, "digits": [5, 4, 3, 2, 1], "interval": 1,
                      "target": LANDING},
        "finale": {"start": MOVIE_STARTS[0], "movies": MOVIES, "seconds_per_movie": 6,
                   "keep_last_movie": True},
        "music": {"title": "We Wish you a Merry Christmas", "artist": "Kevin MacLeod",
                  "source": "https://incompetech.com/music/royalty-free/index.html?isrc=USUAN1100369",
                  "license": "CC BY 4.0", "license_url": "https://creativecommons.org/licenses/by/4.0/",
                  "adaptation": "Extended with an instrumental chase repeat and crossfades"},
        "narration": narration["narration"],
        "sections": sections,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path,
                        default=ROOT / "custom_components/twinkly_area_state/christmas_show_elf_chase_v3.json")
    args = parser.parse_args()
    plan = build()
    args.output.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(plan['sections'])} chapters / {DURATION} seconds to {args.output}")


if __name__ == "__main__":
    main()
