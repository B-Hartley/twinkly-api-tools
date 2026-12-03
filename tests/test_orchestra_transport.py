import asyncio
from pathlib import Path
import sys
import time
import types
import unittest

package=types.ModuleType("_transport_tests")
package.__path__=[str(Path(__file__).resolve().parents[1]/"custom_components/twinkly_area_state")]
sys.modules[package.__name__]=package
from _transport_tests.orchestra_transport import OrchestraTransport
from _transport_tests.orchestra_score import Controller, Fixture, Season, Score, PreparedScore

class Group:
    def __init__(self):
        self.master={"mac":"a","role":"master","width":3,"led_count":2}
        self.members=[self.master]
        self.active=True
        self.native_effect=None
        self.expiry={"a":time.monotonic()+100}
        self.output=[]
    def guard(self):
        pass
    async def send_waves(self, frames):
        self.output.append(list(frames))

class TransportTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.group=Group()
        season=Season("test",{"a":Controller(2,3)},{},{})
        self.prepared=PreparedScore(Score(1000,()),season)
        self.owned=True
        self.transport=OrchestraTransport([self.group],self.prepared,lambda g:self.owned)

    async def test_valid_frame(self):
        await self.transport.send({"a":bytes(6)})
        self.assertEqual(self.transport.sent,1)
        self.assertEqual(len(self.group.output),1)

    async def test_ownership_loss(self):
        self.owned=False
        with self.assertRaisesRegex(RuntimeError,"ownership"):
            await self.transport.send({"a":bytes(6)})
        self.assertFalse(self.group.output)

    async def test_wrong_length(self):
        with self.assertRaisesRegex(ValueError,"wire frame"):
            await self.transport.send({"a":bytes(5)})
        self.assertFalse(self.group.output)

    async def test_expired_auth(self):
        self.group.expiry["a"]=0
        with self.assertRaisesRegex(RuntimeError,"expired"):
            await self.transport.send({"a":bytes(6)})
        self.assertFalse(self.group.output)

    async def test_finished_clock(self):
        await self.transport.play(lambda:1000)
        self.assertFalse(self.group.output)
