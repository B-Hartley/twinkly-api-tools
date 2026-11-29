"""Audience-level checks for the separate slower elf-and-fairy-lights score."""
import importlib.util
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ElfChaseV3PlanTests(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads((ROOT / "custom_components/twinkly_area_state/christmas_show_elf_chase_v3.json").read_text())
        self.events = [(section["start"] + cue["at"], cue)
                       for section in self.plan["sections"] for cue in section["cues"]]

    def test_every_bush_and_pane_still_has_its_own_introduction(self):
        for zone, start, end in [("bushes", 9, 19), ("windows", 19, 36)]:
            singles = {cue["targets"][0] for at, cue in self.events
                       if start <= at < end and not cue.get("off") and len(cue["targets"]) == 1
                       and cue["targets"][0] not in self.plan["zones"]["tree"] + self.plan["zones"]["icicles"]}
            self.assertEqual(singles, set(self.plan["zones"][zone]))
        self.assertEqual(len(self.plan["zones"]["windows"]), 17)

    def test_tree_and_icicles_have_animated_magic_with_fallback(self):
        for zone, start, end in (("tree", 35.6, 39.6), ("icicles", 39.6, 45)):
            cues = [cue for at, cue in self.events if start <= at < end
                    and cue["targets"] == self.plan["zones"][zone] and cue.get("effect")]
            self.assertGreaterEqual(len(cues), 3)
            self.assertGreaterEqual(len({cue["effect"] for cue in cues}), 2)
            self.assertTrue(all(cue["fallback_rgb"] == cue["rgb"] for cue in cues))

    def test_car_is_before_front_door_and_only_one_drive_flash_trigger(self):
        approach = [(at, cue["targets"][0]) for at, cue in self.events
                    if not cue.get("off") and len(cue["targets"]) == 1
                    and cue["targets"][0] in ("house:drive_1", "house:drive_2",
                                            "house:front_door_1", "house:front_door_2")]
        self.assertEqual(approach, [(55.5, "house:drive_1"), (56.5, "house:drive_2"),
                                    (59.5, "house:front_door_1"), (60.5, "house:front_door_2")])
        self.assertEqual(self.plan["house_rooms"]["house:drive_1"], "light.drive_1")
        self.assertEqual(self.plan["house_rooms"]["house:front_door_2"], "light.front_door_2")

    def test_farewell_flash_has_one_explicit_refresh_wake_thirty_seconds_before(self):
        explicit = [(round(at, 6), cue) for at, cue in self.events
                    if "car_wake" in cue or "car_flash" in cue]
        self.assertEqual(explicit, [
            (23, {"at": 4, "targets": ["house:drive"], "off": True,
                     "car_wake": "v3_first"}),
            (48, {"at": 3, "targets": ["house:drive"], "off": True,
                     "car_wake": "v3_first_extra"}),
            (53, {"at": 1, "targets": ["house:drive"], "off": True,
                     "car_flash": "v3_first"}),
            (169.4, {"at": 2.4, "targets": ["house:drive"], "off": True,
                     "car_wake": "v3_farewell"}),
            (194.4, {"at": 3.4, "targets": ["house:drive"], "off": True,
                     "car_wake": "v3_farewell_extra"}),
            (199.4, {"at": 2.4, "targets": ["house:drive"], "off": True,
                     "car_flash": "v3_farewell"}),
        ])
        for first, second, flash, spoken in ((0, 1, 2, 58), (3, 4, 5, 204.4)):
            self.assertAlmostEqual(explicit[flash][0] - explicit[first][0], 30)
            self.assertAlmostEqual(explicit[flash][0] - explicit[second][0], 5)
            self.assertAlmostEqual(spoken - explicit[flash][0], 5)
        self.assertEqual(self.plan["car"]["maximum_flashes"], 2)
        self.assertTrue(self.plan["car"]["farewell"]["requires_refresh_wake"])

    def test_gold_elf_route_and_fairies_stay_one_or_two_stops_behind(self):
        gold = self.plan["chase"]["elf_colour"]
        ice = self.plan["chase"]["fairy_colour"]
        visits = self.plan["chase"]["visits"]
        self.assertNotEqual(gold, ice)
        # The route is a real house graph: no jumping between rooms or floors.
        edges = {
            "drive": {"garage"}, "garage": {"drive", "front_door"},
            "front_door": {"garage", "hall"},
            "hall": {"front_door", "downstairs_loo", "lounge", "bar", "landing"},
            "downstairs_loo": {"hall"}, "lounge": {"hall"}, "bar": {"hall"},
            "landing": {"hall", "office", "master_bedroom"},
            "office": {"landing"}, "master_bedroom": {"landing"},
        }
        rooms = [v["room"].split(":")[1] for v in visits]
        self.assertGreaterEqual(len(rooms), 35)
        for a, b in zip(rooms, rooms[1:]):
            self.assertIn(b, edges[a], (a, b))
        for a, b in zip(visits[2:], visits[3:]):
            self.assertLessEqual(b["elf_at"] - a["elf_at"], 3)
        self.assertEqual(self.plan["routes"]["house_chase"], [v["room"] for v in visits])
        for v in visits:
            self.assertTrue(any(at == v["elf_at"] and cue["targets"] == [v["room"] + "_1" if v["room"] in ("house:drive", "house:front_door") else v["room"]]
                                and cue.get("rgb") == gold and cue.get("brightness") == 255
                                for at, cue in self.events))
            self.assertTrue(any(at == v["fairy_at"] and cue.get("rgb") == ice
                                and cue["targets"] == self.plan["routes"]["fairy_pursuit"][v["room"]]
                                for at, cue in self.events))
        for key in ("elf_at", "fairy_at"):
            times = [v[key] for v in visits]
            self.assertEqual(times, sorted(set(times)))
        gaps = set()
        for at in sorted({v[k] for v in visits for k in ("elf_at", "fairy_at")}):
            if not visits[1]["elf_at"] <= at < self.plan["chase"]["find_at"]:
                continue
            elf = max(i for i, v in enumerate(visits) if v["elf_at"] <= at)
            fairy = max(i for i, v in enumerate(visits) if v["fairy_at"] <= at)
            gaps.add(elf - fairy)
            self.assertIn(elf - fairy, (1, 2), at)
            self.assertNotEqual(visits[elf]["room"], visits[fairy]["room"], at)
        self.assertEqual(gaps, {1, 2})
        self.assertEqual(visits[-1]["fairy_at"], 141)

    def test_chase_actions_lead_spoken_reactions(self):
        visits = self.plan["chase"]["visits"]
        spoken = {line["id"]: line["at"] for line in self.plan["narration"]}
        def seen(room, start, end, key="elf_at"):
            return any(v["room"] == "house:" + room and start <= v[key] < end for v in visits)
        self.assertTrue(seen("downstairs_loo", 61, spoken["09_escape"]))
        self.assertTrue(seen("lounge", 64, spoken["10_fairy_lights"]))
        self.assertTrue(seen("hall", 79, spoken["11_search"]))
        self.assertTrue(seen("bar", 84, spoken["12_elf_again"]))
        self.assertTrue(seen("office", 90, 94))
        self.assertTrue(seen("landing", 93, 96))
        self.assertTrue(seen("master_bedroom", 98, spoken["13_follow_again"], "fairy_at"))
        self.assertTrue(seen("master_bedroom", 110, spoken["14_sneak"]))
        self.assertTrue(seen("landing", 114, 116))
        self.assertTrue(seen("office", 116, 118))
        self.assertLess(self.plan["chase"]["hide_at"], spoken["16_hide"])
        self.assertLess(self.plan["chase"]["find_at"], spoken["18_caught"])

    def test_pursuit_windows_use_moving_effects_with_ice_blue_fallback(self):
        ice = self.plan["chase"]["fairy_colour"]
        effects = ("Double helix", "Rising spiral", "Falling spiral")
        used = set()
        for index, visit in enumerate(self.plan["chase"]["visits"]):
            targets = self.plan["routes"]["fairy_pursuit"][visit["room"]]
            cue = next(cue for at, cue in self.events if at == visit["fairy_at"]
                       and cue["targets"] == targets and cue.get("rgb") == ice)
            if all(target in self.plan["zones"]["windows"] for target in targets):
                self.assertEqual(cue["effect"], effects[index % len(effects)])
                self.assertEqual(cue["fallback_rgb"], ice)
                used.add(cue["effect"])
            else:
                self.assertNotIn("effect", cue)
        self.assertEqual(used, set(effects))

    def test_all_house_rooms_are_used_and_the_find_has_both_characters(self):
        lit_rooms = {target for _, cue in self.events if not cue.get("off")
                     for target in cue["targets"] if target.startswith("house:")}
        self.assertEqual(lit_rooms, set(self.plan["house_rooms"]) - {"house:drive", "house:front_door"})
        find = [(at, cue) for at, cue in self.events if at == self.plan["chase"]["find_at"]]
        self.assertTrue(any(cue.get("rgb") == self.plan["chase"]["elf_colour"] for _, cue in find))
        self.assertTrue(any(cue.get("rgb") == self.plan["chase"]["fairy_colour"] for _, cue in find))

    def test_spoken_words_use_fairy_lights_and_finale_reactions(self):
        text = " ".join(line["text"] for line in self.plan["narration"]).lower()
        self.assertIn("fairy lights", text)
        self.assertIn("headlights", text)
        self.assertIn("big finale", text)
        self.assertNotIn("twinkly", text)
        for name in self.plan["required_movies"]:
            self.assertNotIn(name.lower(), text)

    def test_countdown_matches_voice_and_six_movies_have_more_viewing_time(self):
        counts = [(at, cue["effect"]) for at, cue in self.events if cue.get("effect", "").startswith("Countdown ")]
        self.assertEqual(counts, [(156 + i, f"Countdown {5 - i}") for i in range(5)])
        spoken = {line["at"]: line["text"].strip(".!") for line in self.plan["narration"]}
        self.assertEqual([spoken[at] for at, _ in counts], ["Five", "Four", "Three", "Two", "One"])
        movies = [(at, cue["effect"]) for at, cue in self.events if cue.get("effect", "").startswith("Movie: ")]
        self.assertEqual(movies, [(at, "Movie: " + name) for at, name in zip((160.8, 166, 172, 178, 184, 190), self.plan["required_movies"])])
        self.assertGreater(movies[0][0], counts[-1][0])
        self.assertTrue(all(at < line for (at, _), line in zip(movies, (161, 167, 173, 179, 185, 191))))
        self.assertTrue(self.plan["finale"]["keep_last_movie"])
        self.assertFalse(any(at >= 161 and not cue.get("effect", "").startswith("Movie: ")
                             for at, cue in self.events
                             if any(not target.startswith("house:") for target in cue["targets"])))

    def test_timing_is_complete_and_narration_slots_do_not_overlap(self):
        self.assertEqual(sum(section["duration"] for section in self.plan["sections"]), 212)
        self.assertEqual(self.plan["soundtrack"]["duration"], 212)
        end = 0
        for line in self.plan["narration"]:
            self.assertGreaterEqual(line["at"], end)
            self.assertLess(line["at"], line["until"])
            self.assertLess(line["until"], 212)
            end = line["until"]
        for at, cue in self.events:
            self.assertTrue(0 <= at < 212)
            self.assertLessEqual(set(cue["targets"]), set(self.plan["targets"]))

    def test_checked_in_score_matches_authoring_source(self):
        sys.path.insert(0, str(ROOT / "tools"))
        try:
            spec = importlib.util.spec_from_file_location("v3_plan_authoring", ROOT / "tools/build_elf_chase_v3_plan.py")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            self.assertEqual(module.build(), self.plan)
        finally:
            sys.path.pop(0)


if __name__ == "__main__":
    unittest.main()
