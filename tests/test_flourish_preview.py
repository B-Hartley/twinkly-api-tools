import base64
import pathlib
import sys
import types
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1] / "custom_components/twinkly_area_state"
package = types.ModuleType("_flourish_preview_test")
package.__path__ = [str(ROOT)]
sys.modules[package.__name__] = package
from _flourish_preview_test.flourish_library import member_frame, zones_for, PALETTES, DURATIONS
from _flourish_preview_test.flourish_preview import preview_chunk, preview_house_frames


class FlourishPreviewTests(unittest.TestCase):
    def setUp(self):
        self.a = dict(mac="a", name="Landing", led_count=2, width=4,
                      uid="group", role="master", offset=0, size=2)
        self.b = dict(mac="b", name="Bush", led_count=2, width=3,
                      uid="group", role="slave", offset=2, size=2)
        self.group = types.SimpleNamespace(members=[self.a, self.b],
            chase_zones=[("a", (0,)), ("a", (1,))],
            house_zones=[(("b", (0,1)),), (("a", (0,1)),)],
            patterns={"a": {"Countdown "+str(n): bytes((0,255,190,65,0,0,0,0))
                             for n in range(1,6)}, "b": {}})
        records = [dict(m, layout={"source": "2d", "coordinates":
                     [{"x": m["offset"]+i, "y": i} for i in range(2)]})
                   for m in self.group.members]
        self.archive = {"_area_manager": {"groups": {"group": {"members": records}}}}

    def test_exact_rgb_wire_parity(self):
        for name in DURATIONS:
            with self.subTest(name=name):
                data = preview_chunk(self.group,self.archive,name,"Winter",80,0,10)
                self.assertEqual(len(data["points"]),4)
                for i,encoded in enumerate(data["frames"]):
                    expected = bytearray()
                    for m in self.group.members:
                        raw = member_frame(self.group,m,zones_for(self.group,name),
                                           name,PALETTES["Winter"],i/10,DURATIONS[name],204)
                        if m["width"]==4:
                            expected.extend(raw[1:4]+raw[5:8])
                        else:
                            expected.extend(raw)
                    self.assertEqual(base64.b64decode(encoded),expected)

    def test_countdown_finale(self):
        data=preview_chunk(self.group,self.archive,"Countdown","Royal",100,50,10)
        self.assertEqual(len(data["frames"]),10)
        self.assertEqual(data["duration"],15)

    def test_invalid_requests(self):
        for args in [("Unknown","Winter",100,0,10),("Countdown","Unknown",100,0,10),
                     ("Countdown","Winter",101,0,10),("Countdown","Winter",100,145,10),
                     ("Countdown","Winter",100,0,11),("Countdown","Winter",100,-1,1)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                preview_chunk(self.group,self.archive,*args)

    def test_reject_incomplete_or_stale_mapping(self):
        self.archive["_area_manager"]["groups"]["group"]["members"][1]["offset"]=3
        with self.assertRaises(ValueError):
            preview_chunk(self.group,self.archive,"Grand illumination","Winter",100,0,10)

    def test_reject_missing_countdown_masks(self):
        self.group.patterns["a"].clear()
        with self.assertRaises(ValueError):
            preview_chunk(self.group,self.archive,"Countdown","Winter",100,0,10)

    def test_house_preview_is_opt_in_and_matches_planner(self):
        from _flourish_preview_test.house_flourish import room_cues
        self.assertEqual(preview_house_frames("Christmas magic","Royal",20,10,25,False), [])
        self.assertEqual(preview_house_frames("Bush chase","Royal",20,10,15,True), [])
        frames = preview_house_frames("Christmas magic","Royal",20,10,25,True)
        self.assertEqual(len(frames),10)
        for i, cues in enumerate(frames):
            self.assertEqual(cues, room_cues("Christmas magic",PALETTES["Royal"],(20+i)/10,25))
