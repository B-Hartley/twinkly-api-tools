"""Offline tests for bounded Home Assistant controller transactions."""
import ast
import time
import asyncio
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import AsyncMock, Mock

ROOT=Path(__file__).resolve().parents[1]/"custom_components/twinkly_area_state"
spec=importlib.util.spec_from_file_location("ha_parallel",ROOT/"parallel.py")
parallel=importlib.util.module_from_spec(spec)
spec.loader.exec_module(parallel)
tree=ast.parse((ROOT/"light.py").read_text())
ns={"MODE":"/xled/v1/led/mode","asyncio":asyncio,"HomeAssistantError":RuntimeError,"_LOGGER":Mock(),"time":time,"communication_error":parallel.communication_error}
exec(compile(ast.Module(body=[n for n in tree.body if getattr(n,"name","")=="Group"],type_ignores=[]),str(ROOT/"light.py"),"exec"),ns)
Group=ns["Group"]

def devices(n):
    return [{"mac":str(i),"ip":str(i),"name":str(i),"role":"master" if i==0 else "slave"} for i in range(n)]

class ControllerBatchTests(unittest.IsolatedAsyncioTestCase):
    async def test_three_at_once_and_order_preserved(self):
        batch=parallel.ControllerBatch()
        active=0
        peak=0
        async def work(m):
            nonlocal active,peak
            active+=1
            peak=max(active,peak)
            await asyncio.sleep(.001*(6-int(m["mac"])))
            active-=1
            return m["mac"]
        self.assertEqual(await batch.run(devices(6),work),list(map(str,range(6))))
        self.assertEqual(peak,3)

    async def test_limit_shared_between_groups_and_same_controller_serial(self):
        batch=parallel.ControllerBatch()
        active=set()
        peak=0
        async def work(m):
            nonlocal peak
            key=m["ip"]
            self.assertNotIn(key,active)
            active.add(key)
            peak=max(peak,len(active))
            await asyncio.sleep(.002)
            active.remove(key)
            return key
        await asyncio.gather(batch.run(devices(5),work),batch.run(devices(5),work))
        self.assertEqual(peak,3)

    async def test_fallback_does_not_replay_failed_operation(self):
        batch=parallel.ControllerBatch()
        calls=[]
        active=0
        async def work(m):
            nonlocal active
            active+=1
            calls.append((m["mac"],active))
            try:
                await asyncio.sleep(.001)
                if m["mac"]=="0":
                    raise RuntimeError("HTTP 401")
                if int(m["mac"])>=3:
                    self.assertEqual(active,1)
                return m["mac"]
            finally:
                active-=1
        result=await batch.run(devices(6),work,return_exceptions=True)
        self.assertIsInstance(result[0],RuntimeError)
        self.assertEqual(batch.limit,1)
        self.assertEqual(sorted(k for k,_ in calls),list(map(str,range(6))))
        self.assertEqual(active,0)

    async def test_read_result_failure_falls_back(self):
        batch=parallel.ControllerBatch()
        async def work(m):
            return {"ok":m["mac"]!="0"}
        results=await batch.run(devices(5),work,failed_result=lambda r:not r["ok"])
        self.assertEqual(len(results),5)
        self.assertEqual(batch.limit,1)

    def group(self,n=6):
        group=Group.__new__(Group)
        group.members=devices(n)
        group.master=group.members[0]
        group._batch=parallel.ControllerBatch()
        group.tokens={m["mac"]:"token" for m in group.members}
        return group

    async def test_movie_selection_only_master_and_verified(self):
        group=self.group()
        group.call=AsyncMock(side_effect=[{}, {"id":20}])
        selection={m["mac"]:int(m["mac"])+20 for m in group.members}
        await group.select_movie({"0":"/current"},selection)
        self.assertEqual(group.call.await_count,2)
        self.assertTrue(all(call.args[0] is group.master for call in group.call.await_args_list))
        self.assertEqual(group.call.await_args_list[0].kwargs["payload"],{"id":20})

    async def test_movie_selection_retries_known_mismatch(self):
        group=self.group()
        group.call=AsyncMock(side_effect=[{}, {"id":19}, {}, {"id":20}])
        selection={m["mac"]:int(m["mac"])+20 for m in group.members}
        await group.select_movie({"0":"/current"},selection)
        self.assertEqual(group.call.await_count,4)

    async def test_lost_write_response_verified_without_replay(self):
        group=self.group()
        group.call=AsyncMock(side_effect=[RuntimeError("HTTP 503"), {"id":20}])
        selection={m["mac"]:int(m["mac"])+20 for m in group.members}
        await group.select_movie({"0":"/current"},selection)
        self.assertEqual(group.call.await_count,2)

    async def test_unknown_readback_never_replays(self):
        group=self.group()
        group.call=AsyncMock(side_effect=[{}, {}])
        selection={m["mac"]:int(m["mac"])+20 for m in group.members}
        with self.assertRaisesRegex(RuntimeError,"unrecognised"):
            await group.select_movie({"0":"/current"},selection)
        self.assertEqual(group.call.await_count,2)

    async def test_bad_movie_metadata_no_writes(self):
        group=self.group()
        group.call=AsyncMock()
        with self.assertRaises(RuntimeError):
            await group.select_movie({"0":"/current"},{"0":1})
        group.call.assert_not_awaited()

    def test_unsupported_endpoint_not_network_failure(self):
        self.assertFalse(parallel.communication_error("HTTP 404"))
        self.assertTrue(parallel.communication_error("HTTP 401"))
        self.assertTrue(parallel.communication_error("ClientPayloadError"))


    async def test_scheduled_read_retries_once_but_post_does_not(self):
        group=self.group()
        group.guard_wire=Mock()
        group.session=None
        group._scheduled_read_resilience=True
        group.query=AsyncMock(side_effect=[
            {"ok":False,"error":"TimeoutError"},
            {"ok":True,"data":{"id":20}}])
        self.assertEqual(await group.call(group.master,"/current"),{"id":20})
        self.assertEqual(group.query.await_count,2)
        group.query=AsyncMock(return_value={"ok":False,"error":"TimeoutError"})
        with self.assertRaisesRegex(RuntimeError,"TimeoutError"):
            await group.call(group.master,"/current",method="POST")
        group.query.assert_awaited_once()

    async def test_scheduled_read_flag_cleared_after_failure(self):
        group=self.group()
        group.lock=asyncio.Lock()
        group.native_effect="Movie: A"
        group.active=group.error=False
        group.guard=Mock()
        group._play_movie_locked=AsyncMock(side_effect=RuntimeError("timeout"))
        with self.assertRaisesRegex(RuntimeError,"timeout"):
            await group.scheduled_movie("Movie: A","Movie: B",100)
        self.assertFalse(group._scheduled_read_resilience)


    async def test_passive_health_recovery_and_latency(self):
        group=self.group(2)
        m=group.master
        self.assertEqual(group.controller_health()[0]["status"],"unobserved")
        group.record_controller_health(m,.100,True)
        group.record_controller_health(m,.200,True)
        group.record_controller_health(m,1,False,"TimeoutError")
        group.record_controller_health(m,1,False,"HTTP 404")
        row=group.controller_health()[0]
        self.assertEqual(row["status"],"degraded")
        self.assertEqual(row["transport_failures"],1)
        self.assertEqual(row["consecutive_failures"],1)
        self.assertEqual(row["average_response_ms"],120)
        self.assertEqual(row["successful_requests"],2)
        self.assertIsNotNone(row["last_success"])
        self.assertIsNotNone(row["last_failure"])
        group.record_controller_health(m,.150,True)
        row=group.controller_health()[0]
        self.assertEqual(row["status"],"responsive")
        self.assertEqual(row["consecutive_failures"],0)
        self.assertEqual(row["transport_failures"],1)
        row["transport_failures"]=999
        self.assertEqual(group.controller_health()[0]["transport_failures"],1)
        self.assertEqual(group.controller_health()[1]["status"],"unobserved")

    async def test_health_observation_does_not_add_requests(self):
        group=self.group(1)
        group.guard_wire=Mock()
        group.session=None
        group.query=AsyncMock(return_value={"ok":True,"data":{"id":1}})
        await group.call(group.master,"/current")
        group.query.assert_awaited_once()
        self.assertEqual(group.controller_health()[0]["successful_requests"],1)


    async def test_scheduled_catalogue_cache_refreshes_master_and_expires(self):
        group=self.group(3)
        group.ensure_login=AsyncMock()
        group.notify_registered=Mock()
        catalogue={"movies":[{"unique_id":"uid-a","id":1,"name":"A"}]}
        group.call=AsyncMock(return_value=catalogue)
        await group.refresh_movies()
        self.assertEqual(group.call.await_count,3)
        group._scheduled_read_resilience=True
        await group.refresh_movies()
        self.assertEqual(group.call.await_count,4)
        self.assertIs(group.call.await_args.args[0],group.master)
        self.assertEqual(group.movies,{"Movie: A":{"0":1,"1":1,"2":1}})
        signature,stamp,catalogues=group._movie_catalogue_cache
        group._movie_catalogue_cache=(signature,stamp-301,catalogues)
        await group.refresh_movies()
        self.assertEqual(group.call.await_count,7)
        group._scheduled_read_resilience=False
        await group.refresh_movies()
        self.assertEqual(group.call.await_count,10)

    async def test_changed_master_catalogue_invalidates_slave_cache(self):
        group=self.group(3)
        group.ensure_login=AsyncMock()
        group.notify_registered=Mock()
        group.call=AsyncMock(return_value={"movies":[{"unique_id":"uid-a","id":1,"name":"A"}]})
        await group.refresh_movies()
        group._scheduled_read_resilience=True
        group.call.return_value={"movies":[{"unique_id":"uid-b","id":2,"name":"B"}]}
        await group.refresh_movies()
        self.assertEqual(group.call.await_count,7)
        self.assertEqual(group.movies,{"Movie: B":{"0":2,"1":2,"2":2}})

    async def test_failed_catalogue_refresh_discards_cache(self):
        group=self.group(2)
        group.ensure_login=AsyncMock()
        group.notify_registered=Mock()
        group.call=AsyncMock(return_value={"movies":[{"unique_id":"uid-a","id":1,"name":"A"}]})
        await group.refresh_movies()
        group._scheduled_read_resilience=True
        group.call.side_effect=RuntimeError("TimeoutError")
        with self.assertRaisesRegex(RuntimeError,"TimeoutError"):
            await group.refresh_movies()
        self.assertIsNone(group._movie_catalogue_cache)

    async def test_failed_scheduled_rotation_does_not_switch_off(self):
        group=self.group(2)
        group.lock=asyncio.Lock()
        group.native_effect="Movie: A"
        group.active=group.error=False
        group.guard=Mock()
        group.validate=AsyncMock()
        group.refresh_movies=AsyncMock()
        group.movies={"Movie: A":{"0":1,"1":1},"Movie: B":{"0":2,"1":2}}
        group.movie_current_path=AsyncMock(return_value="/current")
        group.native_level=AsyncMock()
        group.select_movie=AsyncMock(side_effect=RuntimeError("TimeoutError"))
        group.mode=AsyncMock()
        group.notify_registered=Mock()
        with self.assertRaisesRegex(RuntimeError,"TimeoutError"):
            await group.scheduled_movie("Movie: A","Movie: B",100)
        self.assertEqual(group.native_effect,"Movie: A")
        group.mode.assert_not_awaited()
        self.assertFalse(group._scheduled_read_resilience)

    async def test_recovery_respects_external_off_without_writes(self):
        group=self.group(2)
        group.lock=asyncio.Lock()
        group.native_effect="Movie: A"
        group.active=group.error=False
        group.guard=Mock()
        group.validate=AsyncMock()
        group.notify_registered=Mock()
        group.call=AsyncMock(return_value={"mode":"off"})
        group.mode=AsyncMock()
        group._native_reconcile_required=True
        self.assertFalse(await group.scheduled_movie("Movie: A","Movie: B",100))
        self.assertIsNone(group.native_effect)
        group.mode.assert_not_awaited()
        self.assertFalse(group._native_reconcile_required)

    async def test_recovery_adopts_confirmed_movie_without_replaying(self):
        group=self.group(2)
        group.lock=asyncio.Lock()
        group.native_effect="Movie: A"
        group.active=group.error=False
        group.guard=Mock()
        group.validate=AsyncMock()
        group.refresh_movies=AsyncMock()
        group.movies={"Movie: A":{"0":1,"1":1},"Movie: B":{"0":2,"1":2}}
        group.movie_current_path=AsyncMock(return_value="/current")
        group.call=AsyncMock(side_effect=[{"mode":"movie"},{"id":2}])
        group.notify_registered=Mock()
        group.select_movie=AsyncMock()
        group.mode=AsyncMock()
        group._native_reconcile_required=True
        self.assertFalse(await group.scheduled_movie("Movie: A","Movie: B",100))
        self.assertEqual(group.native_effect,"Movie: B")
        group.mode.assert_not_awaited()
        group.select_movie.assert_not_awaited()
