"""Offline physical mapping regression tests; no controller traffic."""
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

package=types.ModuleType("_orchestra_live_tests")
package.__path__=[str(Path(__file__).resolve().parents[1]/"custom_components/twinkly_area_state")]
sys.modules[package.__name__]=package
storage=types.ModuleType("homeassistant.helpers.storage")
storage.Store=object
with patch.dict(sys.modules, {"homeassistant.helpers.storage":storage}):
    from _orchestra_live_tests.orchestra_live import compile_live, physical_fingerprint
    from _orchestra_live_tests.orchestra_seasons import fingerprint
from _orchestra_live_tests.symphony_preview import compile_preview
from _orchestra_live_tests.symphony import draft_score
from _orchestra_live_tests.symphony_revision import current_revision

class PhysicalMappingTests(unittest.TestCase):
    def setUp(self):
        maps, roles, members, entities, panes = {}, {}, [], [], {}
        for i, track in enumerate(draft_score().tracks):
            key=f"fixture_{i}"
            member=dict(mac=f"test{i}",role="master" if i==0 else "slave",
                        width=3,led_count=12,offset=i*36,size=36)
            members.append(member)
            entities.append(types.SimpleNamespace(member=member,index=0,show_key=key))
            panes[member["mac"]]=[list(range(9))]
            maps[key]=dict(source="2d",count=9,points=[(x+i*4,y) for x in range(3) for y in range(3)])
            roles[track.role]=key
        self.geometry=dict(maps=maps,aliases={})
        self.group=types.SimpleNamespace(master=members[0],members=members,entities=entities,pane_maps=panes)
        self.ctx={"virtual_groups":[self.group]}
        self.preview,_=compile_preview(self.geometry,roles)
        self.profile=dict(roles=roles,reviewed=True,revision=1,fingerprint=fingerprint(self.preview),
                          show_revision=current_revision(),
                          physical_fingerprint=physical_fingerprint(self.ctx,self.preview))

    def compile(self):
        return compile_live(self.ctx,self.geometry,self.profile)

    def test_unchanged(self):
        prepared,groups=self.compile()
        self.assertEqual(groups,(self.group,))
        self.assertEqual(prepared.score.duration_ms,240000)

    def test_wire_order_change(self):
        self.group.pane_maps["test0"][0].reverse()
        with self.assertRaisesRegex(ValueError,"Physical controller or pane mapping changed"):
            self.compile()

    def test_controller_replacement(self):
        self.group.members[0]["mac"]="replacement"
        self.group.pane_maps["replacement"]=self.group.pane_maps.pop("test0")
        with self.assertRaisesRegex(ValueError,"Physical controller or pane mapping changed"):
            self.compile()

    def test_wire_format_change(self):
        self.group.members[0]["width"]=4
        with self.assertRaisesRegex(ValueError,"Physical controller or pane mapping changed"):
            self.compile()

    def test_offset_change(self):
        self.group.members[0]["offset"]=1
        with self.assertRaisesRegex(ValueError,"Physical controller or pane mapping changed"):
            self.compile()

    def test_legacy_review_cannot_enable_live(self):
        del self.profile["physical_fingerprint"]
        with self.assertRaisesRegex(ValueError,"lacks physical mapping approval"):
            self.compile()

    def test_live_rejects_missing_or_changed_show_revision(self):
        self.profile["show_revision"]["output"]["fps"] = 30
        with self.assertRaisesRegex(ValueError, "show revision changed"):
            self.compile()
        del self.profile["show_revision"]
        with self.assertRaisesRegex(ValueError, "unpinned"):
            self.compile()

    def test_geometry_change(self):
        key=next(iter(self.geometry["maps"]))
        self.geometry["maps"][key]["points"][0]=(0.1,0.1)
        with self.assertRaisesRegex(ValueError,"Season geometry changed"):
            self.compile()
