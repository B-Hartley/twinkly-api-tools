"""Offline show preview regression: real group topology, synthetic private-free maps."""
import base64
import importlib
import json
from pathlib import Path
import sys
import types
import unittest

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "twinkly_area_state"
PACKAGE = "_offline_preview_tests"
package = types.ModuleType(PACKAGE)
package.__path__ = [str(ROOT)]
sys.modules[PACKAGE] = package
mod = importlib.import_module(PACKAGE + ".preview_archive")

# Match the supported Christmas show controller roles/strand counts, but use
# synthetic MACs and irregular coordinates; never commit someone's archive.
MEMBERS = [("BackR Bush Bottom", 400), ("BackR Bush Top", 400),
           ("BackL Bush", 400), ("Bar", 210), ("Front Left Bottom", 400),
           ("Front Left Top", 400), ("Front Right", 600), ("Icicles", 190),
           ("Landing", 210), ("Light Tree", 450), ("Lounge", 210),
           ("Master Bedroom", 210), ("Mid Right", 400), ("Office Left", 210),
           ("Office Right", 210)]


def fixture():
    total = sum(c for _, c in MEMBERS)
    offset = 0
    members, originals = [], {}
    for i, (name, count) in enumerate(MEMBERS):
        mac = f"00abcdef{i:04x}"
        # Irregular but nondegenerate points, with an absolute group offset.
        xy = [{"x": i*100 + j%10 + (j%3)*.11, "y": j//10 + (j%7)*.03, "z": 0}
              for j in range(count)]
        xyz = [dict(p, z=(j%13)*.2) for j, p in enumerate(xy)]
        movies = {"ok": True, "data": {"movies": [
            {"unique_id": "common-eclipse", "id": i, "name": "Eclipse", "descriptor_type": "rgbw_raw"},
            {"unique_id": "common-spirit", "id": i+16, "name": "Christmas Spiri", "descriptor_type": "rgbw_raw"},
            {"unique_id": f"local-{i}", "id": i+32, "name": "Local only", "descriptor_type": "rgbw_raw"}]}}
        members.append({"name": name, "mac": mac, "ip": f"192.0.2.{i+1}", "offset": offset,
                        "size": total, "role": "master" if i == 0 else "slave",
                        "led_count": count, "layout": {"source": "2d", "coordinates": xy},
                        "movies": movies})
        originals[mac] = {"led_count": count, "layout": {"source": "3d", "coordinates": xyz}}
        offset += count
    return {"_area_manager": {"maps_3d": originals, "groups": {"front": {
        "members": members, "led_count": total}}}}


def required():
    return set().union(*(set(json.loads((ROOT / f).read_text())["targets"]) for f in
                         ("christmas_show.json", "christmas_show_house_chase.json",
                          "christmas_show_elf_chase_v3.json")))


class OfflinePreviewTests(unittest.TestCase):
    def test_full_group_without_live_objects(self):
        a = fixture()
        data = mod.archive_preview(a, required())
        maps, aliases = data["maps"], data["aliases"]
        self.assertEqual(data["mapping_status"]["mapped_leds"], 4900)
        self.assertEqual(data["mapping_status"]["controllers"], 15)
        self.assertEqual(data["mapping_status"]["estimated_widths"], [])
        self.assertEqual(sum(m["count"] for m in maps.values()), 4900)
        self.assertEqual(set(aliases[mod.GROUP_KEY]), set(maps))
        for target in required():
            if target.startswith("light.twinkly_"):
                self.assertTrue(target in maps or aliases.get(target), target)
        self.assertEqual(len(aliases["light.twinkly_front_left_bush"]), 2)
        self.assertEqual(len(aliases["light.twinkly_back_right_bush"]), 2)
        self.assertEqual(maps["light.twinkly_icicles"]["count"], 190)
        self.assertEqual(maps["light.twinkly_master_bedroom_left"]["count"], 105)
        self.assertEqual(maps["light.twinkly_bar_pane_2"]["count"], 63)
        self.assertEqual(maps["light.twinkly_office_left_pane_2"]["count"], 84)
        self.assertEqual(data["movies"][mod.GROUP_KEY], ["Movie: Christmas Spirit", "Movie: Eclipse"])
        # Ensure the exact saved coordinates and pixel pattern order are preserved.
        bar = a["_area_manager"]["groups"]["front"]["members"][3]
        expected = [[p["x"], p["y"]] for p in bar["layout"]["coordinates"][42:105]]
        pane = maps["light.twinkly_bar_pane_2"]
        self.assertEqual(pane["points"], expected)
        self.assertEqual(len(pane["geometry"]), 63)
        self.assertEqual(len(base64.b64decode(pane["patterns"]["Static rainbow"])), 63*4)
        raw = json.dumps(data)
        self.assertNotIn("00abcdef", raw)
        self.assertNotIn("192.0.2.", raw)

    def test_instrument_audition_does_not_require_unrelated_maps(self):
        a = fixture()
        members = a["_area_manager"]["groups"]["front"]["members"]
        for member in members:
            if member["name"] != "Bar":
                member["layout"] = {}
        instruments = mod.archived_instrument_fixtures(a, required())
        self.assertEqual(set(instruments), {"light.twinkly_bar"} |
                         {"light.twinkly_bar_pane_" + str(i) for i in range(1, 5)})
        self.assertEqual(len(instruments["light.twinkly_bar"]["points"]), 210)
        pane = instruments["light.twinkly_bar_pane_2"]
        self.assertEqual(len(pane["points"]), 63)
        self.assertEqual(pane["points"], [[p["x"], p["y"]]
                         for p in members[3]["layout"]["coordinates"][42:105]])
        from _offline_preview_tests.orchestra_preview import audition
        output = audition(pane["points"], "kick", count=2)
        self.assertEqual(len(base64.b64decode(output["frames"][0])), 63*3)
        raw = json.dumps(instruments)
        self.assertNotIn("00abcdef", raw)
        self.assertNotIn("192.0.2.", raw)
        # The full Christmas show still requires complete mapping.
        del a["_area_manager"]["maps_3d"]
        with self.assertRaises(ValueError):
            mod.archive_preview(a, required())

    def test_instrument_aliases_require_complete_parts_and_unambiguous_captures(self):
        a = fixture()
        groups = a["_area_manager"]["groups"]
        valid = mod.archived_instrument_fixtures(a, required())
        self.assertEqual(len(valid[mod.GROUP_KEY]["points"]), 4900)
        self.assertEqual(len(valid["light.twinkly_front_left_bush"]["points"]), 800)
        groups["front"]["members"][4]["layout"] = {}
        partial = mod.archived_instrument_fixtures(a, required())
        self.assertNotIn(mod.GROUP_KEY, partial)
        self.assertNotIn("light.twinkly_front_left_bush", partial)
        self.assertIn("light.twinkly_front_left_top", partial)
        groups["duplicate"] = groups["front"]
        self.assertEqual(mod.archived_instrument_fixtures(a, required()), {})
        del groups["duplicate"]
        groups["front"]["members"].pop()
        self.assertEqual(mod.archived_instrument_fixtures(a, required()), {})

    def test_instrument_discovery_accepts_a_separate_saved_group(self):
        a = fixture()
        group = a["_area_manager"]["groups"]["front"]
        group["members"] = group["members"][:2]
        group["led_count"] = 800
        for i, member in enumerate(group["members"]):
            member.update(name=("Tree", "Presents")[i], size=800)
        # Presents has the wrong LED count for its verified pane definition;
        # this does not prevent using the independent Tree fixture.
        instruments = mod.archived_instrument_fixtures(a, required())
        self.assertEqual(set(instruments), {"light.twinkly_tree"})
        self.assertEqual(len(instruments["light.twinkly_tree"]["points"]), 400)

    def test_missing_or_ambiguous_archive_fails(self):
        a = fixture()
        records = a["_area_manager"]["groups"]
        records["another"] = records["front"]
        with self.assertRaises(ValueError):
            mod.archive_preview(a, required())
        del records["another"]
        records["front"]["members"].pop()
        with self.assertRaises(ValueError):
            mod.archive_preview(a, required())

    def test_incomplete_movies_are_not_claimed(self):
        a = fixture()
        a["_area_manager"]["groups"]["front"]["members"][0]["movies"] = {"ok": False}
        self.assertEqual(mod.archive_preview(a, required())["movies"][mod.GROUP_KEY], [])

    def test_saved_pane_reverse_is_preserved(self):
        a = fixture()
        m = a["_area_manager"]["groups"]["front"]["members"][3]
        a["_virtual_panes"] = {m["mac"]: {"reverse": True}}
        data = mod.archive_preview(a, required())
        expected = [[p["x"], p["y"]] for p in m["layout"]["coordinates"][-42:]]
        self.assertEqual(data["maps"]["light.twinkly_bar_pane_1"]["points"], expected)
