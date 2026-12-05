import ast
import pathlib
import unittest
from types import SimpleNamespace

ROOT = pathlib.Path(__file__).resolve().parents[1] / "custom_components/twinkly_area_state"
tree = ast.parse((ROOT / "show.py").read_text())
show = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "Show")
method = next(node for node in show.body if isinstance(node, ast.AsyncFunctionDef)
              and node.name == "run_orchestra_guest")


class GuestTimingTests(unittest.IsolatedAsyncioTestCase):
    async def run_cues(self, start, guest, farewell):
        now = start
        events = []
        async def sleep(seconds):
            nonlocal now
            now += seconds
        ns = {"sleep": sleep}
        exec(compile(ast.Module(body=[method], type_ignores=[]), "show.py", "exec"), ns)
        controller = SimpleNamespace(_house_brightness=100,
            house_lights=SimpleNamespace(symphony_guest=lambda action, level:
                events.append((action, round(now, 3), level))))
        await ns["run_orchestra_guest"](controller, lambda: now*1000, guest, farewell)
        return events

    async def test_independent_advances_preserve_wakes(self):
        self.assertEqual(await self.run_cues(0, 1200, 2500),
            [("wake",32,100), ("guest",60.8,100),
             ("farewell_wake",207,100), ("farewell",234.5,100)])

    async def test_default_preserves_original_cues(self):
        self.assertEqual([at for _,at,_ in await self.run_cues(0,0,0)],
                         [32,62,207,237])

    async def test_late_first_flash_is_not_replayed(self):
        self.assertEqual([name for name,_,_ in await self.run_cues(61.5,1200,2500)],
                         ["farewell_wake","farewell"])
