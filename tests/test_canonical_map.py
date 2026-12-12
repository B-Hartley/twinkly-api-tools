"""Canonical map updater regression checks without device access."""
import copy
from contextlib import ExitStack, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import check_grouped_map_write
import diagnose_cloud_area
import update_grouped_2d_map as maps

ROOT=Path(__file__).resolve().parents[1]

class CanonicalMapTests(unittest.TestCase):
    def test_existing_bundle_and_cloud_payload(self):
        bundle=maps.read_bundle(ROOT/"Front_2D_corrected_v3.zip")
        original=copy.deepcopy(bundle[0])
        corrected=maps.prepare(bundle)
        payload=maps.cloud_write_payload(bundle[0],bundle[2],corrected)
        self.assertEqual(bundle[0],original)
        self.assertEqual(payload["layout"]["coords"],bundle[2]["coords"])
        self.assertEqual(json.loads(payload["meta"]),corrected)
        for slot in payload["devices"]:
            self.assertNotIn("type",slot)
            for key in ("id","created","updated"):
                self.assertNotIn(key,slot["device"])
        for key in ("id","objectId","created","updated"):
            self.assertNotIn(key,payload["layout"])

    def test_fixed_decimal_and_layout_classification(self):
        self.assertEqual(maps.fixed_json(-0.00003379),"-0.000034")
        layout={"source":"2d","synthesized":True,"uuid":"test","coordinates":[{"x":0.0,"y":0.5,"z":0.0}]}
        target=copy.deepcopy(layout)
        target["coordinates"][0]["x"]=0.5
        self.assertEqual(maps.classify_layout(layout,layout,target),"ORIGINAL")
        self.assertEqual(maps.classify_layout(target,layout,target),"CORRECTED")
        other=copy.deepcopy(layout)
        other["coordinates"][0]["x"]=0.25
        with self.assertRaises(ValueError):
            maps.classify_layout(other,layout,target)

    def test_cloud_diagnostic_runs_offline_with_default_bundle(self):
        with patch("sys.argv",["diagnose_cloud_area.py","--offline"]), \
                patch("cloud_group_live.get_cloud_token") as auth, \
                redirect_stdout(io.StringIO()):
            diagnose_cloud_area.main()
        auth.assert_not_called()

    def test_controller_diagnostic_default_bundle_and_read_only_transport(self):
        bundle=maps.read_bundle(ROOT/"Front_2D_corrected_v3.zip")
        member=bundle[1]["members"][0]
        transport=Mock()
        transport.get.side_effect=[
            {"mac":member["mac"],"number_of_led":member["count"]},
            {"group":member["role"]},member["layout"],
        ]
        with patch("sys.argv",["check_grouped_map_write.py","--member",member["name"]]), \
                patch.object(maps,"PacedHTTP",return_value=transport), \
                patch.object(maps,"save"), \
                patch.object(Path,"mkdir"), redirect_stdout(io.StringIO()):
            check_grouped_map_write.main()
        self.assertEqual(transport.get.call_count,3)
        transport.request.assert_not_called()


class CanonicalPhaseTests(unittest.TestCase):
    """Exercise the real phase guards against simulated LAN/cloud state."""

    def setUp(self):
        self.bundle=maps.read_bundle(ROOT/"Front_2D_corrected_v3.zip")
        with redirect_stdout(io.StringIO()):
            self.corrected=maps.prepare(self.bundle)
        self.cloud=copy.deepcopy(self.bundle[0])
        self.members=self.bundle[1]["members"]
        self.layouts={m["mac"]:copy.deepcopy(m["layout"]) for m in self.members}
        self.written=[]
        self.transport=SimpleNamespace(
            external=lambda label,operation:operation(),
            auth=Mock(return_value="test-token"),
            get=Mock(side_effect=self.read),
            request=Mock(side_effect=self.write),
        )
        self.put=Mock(side_effect=self.put_cloud)

    def read(self,member,path,authenticated=True):
        if path=="/xled/v1/gestalt":
            return {"mac":member["mac"],"number_of_led":member["count"]}
        if path=="/xled/v1/application/group":
            return {"group":copy.deepcopy(member["role"])}
        if path=="/xled/v1/led/mode":
            return {"mode":"off"}
        if path=="/xled/v1/movies":
            return {"movies":[]}
        if path=="/xled/v1/led/layout/full":
            return copy.deepcopy(self.layouts[member["mac"]])
        raise AssertionError("Unexpected request: "+path)

    def write(self,member,path,method,payload,token):
        self.assertEqual((path,method,token),("/xled/v1/led/layout/full","POST","test-token"))
        self.written.append(member["mac"])
        self.layouts[member["mac"]]=copy.deepcopy(payload)
        return {"code":1000}

    def put_cloud(self,object_id,payload,token,timeout):
        self.assertEqual(str(object_id),str(self.cloud["id"]))
        self.cloud.update(copy.deepcopy(payload))

    def run_phase(self,lan_only,execute=True):
        with ExitStack() as stack:
            output=stack.enter_context(tempfile.TemporaryDirectory())
            stack.enter_context(redirect_stdout(io.StringIO()))
            stack.enter_context(patch.object(maps,"PacedHTTP",return_value=self.transport))
            stack.enter_context(patch.object(maps,"save"))
            stack.enter_context(patch("cloud_group_live.get_cloud_token",return_value="test-cloud-token"))
            stack.enter_context(patch("cloud_audit.cloud_get",side_effect=lambda *a:copy.deepcopy([self.cloud])))
            stack.enter_context(patch("cloud_layout_update.put_object",self.put))
            stack.enter_context(patch("archive_3d_maps.read_reference"))
            stack.enter_context(patch("twinkly_inspector.get_devices",return_value=self.members))
            phrase=("UPDATE LAN AREA " if lan_only else "UPDATE EXISTING AREA ")+str(self.cloud["id"])
            stack.enter_context(patch("builtins.input",return_value=phrase))
            args=SimpleNamespace(config="unused",root="unused",output=output,
                                 login=False,timeout=45,delay=0,lan_only=lan_only,execute=execute)
            maps.live(args,self.bundle,self.corrected)

    def test_lan_phase_only_writes_uncorrected_maps_with_master_last(self):
        already=self.bundle[3]["members"][1]
        self.layouts[already["mac"]]=copy.deepcopy(already["layout"])
        self.run_phase(lan_only=True)
        self.assertEqual(len(self.written),len(self.members)-1)
        self.assertNotIn(already["mac"],self.written)
        master=next(m for m in self.members if m["role"]["mode"]=="master")
        self.assertEqual(self.written[-1],master["mac"])
        self.put.assert_not_called()
        for member in self.bundle[3]["members"]:
            self.assertTrue(maps.layout_matches(self.layouts[member["mac"]],member["layout"]))

    def test_cloud_phase_cannot_write_lan_maps(self):
        self.layouts={m["mac"]:copy.deepcopy(m["layout"]) for m in self.bundle[3]["members"]}
        self.run_phase(lan_only=False)
        self.transport.request.assert_not_called()
        self.put.assert_called_once()
        self.assertEqual(json.loads(self.cloud["meta"]),self.corrected)

    def test_cloud_phase_refuses_uncorrected_lan_before_any_write(self):
        with self.assertRaisesRegex(ValueError,"requires every LAN map already corrected"):
            self.run_phase(lan_only=False)
        self.transport.request.assert_not_called()
        self.put.assert_not_called()

    def test_unknown_map_refuses_both_phases_before_any_write(self):
        first=self.members[0]["mac"]
        self.layouts[first]["coordinates"][0]["x"]+=0.2
        for lan_only in (True,False):
            with self.subTest(lan_only=lan_only), self.assertRaisesRegex(ValueError,"Unknown layout"):
                self.run_phase(lan_only)
        self.transport.request.assert_not_called()
        self.put.assert_not_called()

    def test_read_only_preflight_never_writes(self):
        self.run_phase(lan_only=True,execute=False)
        self.transport.request.assert_not_called()
        self.put.assert_not_called()
