"""Offline tests for conservative discovery and unavailable entities."""
import ast
import importlib.util
from pathlib import Path
import types
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1] / "custom_components/twinkly_area_state"
spec = importlib.util.spec_from_file_location("discovery_under_test", ROOT / "discovery.py")
discovery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(discovery)


def device(name, ip):
    return {"name": name, "ip": ip}


def identity(name, mac, width=4):
    return {"name": name, "mac": mac, "width": width}


class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.a = device("Lounge", "192.0.2.1")
        self.b = device("Presents", "192.0.2.2")
        self.c = device("Office", "192.0.2.3")
        self.ia = identity("Lounge", "000000000001")
        self.ib = identity("Presents", "000000000002", 3)
        self.ic = identity("Office", "000000000003")
        self.devices = [self.a, self.b, self.c]

    def test_cache_contains_only_verified_identity_fields(self):
        record = discovery.identity_record(dict(self.ia, token="secret", role="master",
                                               group_uid="group", ip=self.a["ip"]))
        self.assertEqual(record, self.ia)
        self.assertIsNot(record, self.ia)

    def test_invalid_identity_rejected(self):
        for change in ({"mac": ""}, {"mac": "XX" * 6}, {"width": True},
                       {"width": 5}, {"name": " "}, {"name": None}):
            with self.subTest(change=change):
                with self.assertRaises(ValueError):
                    discovery.identity_record(dict(self.ia, **change))

    def test_removed_renamed_and_invalid_records_are_pruned(self):
        data = {"identities": {
            self.a["ip"]: dict(self.ia, token="secret"),
            self.b["ip"]: dict(self.ib, name="Old controller"),
            self.c["ip"]: dict(self.ic, width=9),
            "192.0.2.99": identity("Removed", "000000000099"),
        }}
        self.assertEqual(discovery.read_identity_cache(data, self.devices),
                         {self.a["ip"]: self.ia})

    def test_corrupt_cache_cannot_invent_identity(self):
        for data in (None, [], "invalid", {"identities": []},
                     {"identities": {self.a["ip"]: "invalid"}}):
            self.assertEqual(discovery.read_identity_cache(data, self.devices), {})

    def test_offline_verified_identity_is_retained(self):
        cached = {self.a["ip"]: self.ia, self.b["ip"]: self.ib}
        live = {self.a["ip"]: self.ia}
        self.assertEqual(discovery.select_identities(self.devices, cached, live), cached)

    def test_live_replacement_supersedes_stale_cached_mac(self):
        replacement = dict(self.ia, mac="000000000099")
        result = discovery.select_identities(self.devices, {self.a["ip"]: self.ia},
                                             {self.a["ip"]: replacement})
        self.assertEqual(result, {self.a["ip"]: replacement})

    def test_cached_alias_cannot_duplicate_live_controller(self):
        cached = {self.a["ip"]: self.ia}
        live = {self.b["ip"]: dict(self.ib, mac=self.ia["mac"])}
        self.assertEqual(discovery.select_identities(self.devices, cached, live), live)

    def test_duplicate_live_mac_excludes_both_addresses(self):
        live = {self.a["ip"]: self.ia, self.b["ip"]: dict(self.ib, mac=self.ia["mac"]),
                self.c["ip"]: self.ic}
        self.assertEqual(discovery.duplicate_live_ips(live), {self.a["ip"], self.b["ip"]})
        self.assertEqual(discovery.select_identities(self.devices, {}, live),
                         {self.c["ip"]: self.ic})

    def test_ambiguous_offline_aliases_are_not_retained(self):
        cache = {self.a["ip"]: self.ia, self.b["ip"]: dict(self.ib, mac=self.ia["mac"])}
        self.assertEqual(discovery.select_identities(self.devices, cache, {}), {})

    def test_snapshot_distinguishes_managed_cached_and_unknown(self):
        managed = {self.a["ip"]: dict(self.ia, role="master", uid="verified-group")}
        identities = {self.a["ip"]: self.ia, self.b["ip"]: self.ib}
        snapshot = discovery.report(self.devices, managed,
            {self.b["ip"]: ("gestalt", "Controller status request failed"),
             self.c["ip"]: ("authentication", "Controller authentication failed")},
            identities, {self.a["ip"]: self.ia}, {self.b["ip"]},
            checked_at=12345, storage_error=True)
        self.assertEqual((snapshot["configured"], snapshot["managed"], snapshot["unavailable"]), (3, 1, 2))
        self.assertEqual(snapshot["checked_at"], 12345)
        self.assertTrue(snapshot["identity_storage_error"])
        a, b, c = snapshot["controllers"]
        self.assertEqual((a["status"], a["identity_source"]), ("managed", "live"))
        self.assertEqual((b["stage"], b["identity_source"], b["placeholder"]), ("gestalt", "cached", True))
        self.assertEqual((c["identity_source"], c["placeholder"]), ("unknown", False))
        self.assertNotIn("mac", c)
        b["name"] = "Changed"
        self.assertEqual(self.b["name"], "Presents")


# Execute only the relevant class definitions, without importing Home Assistant.
tree = ast.parse((ROOT / "light.py").read_text(encoding="utf-8"))
nodes = [node for node in tree.body if isinstance(node, (ast.ClassDef, ast.FunctionDef))
         and node.name in ("UnavailableController", "UnavailablePhysicalGroup", "UnavailableCombinedBush", "controller_slug")]
panes_spec = importlib.util.spec_from_file_location("discovery_test_panes", ROOT / "panes.py")
panes = importlib.util.module_from_spec(panes_spec)
panes_spec.loader.exec_module(panes)
ns = {"LightEntity": type("LightEntity", (), {}),
      "ColorMode": types.SimpleNamespace(RGB="rgb", RGBW="rgbw"),
      "HomeAssistantError": RuntimeError, "DeviceInfo": dict, "DOMAIN": "twinkly_area_state",
      "CONNECTION_NETWORK_MAC": "mac", "format_mac": lambda value: value,
      "slugify": lambda name: name.lower().replace(" ", "_"),
      "pane_label": panes.pane_label}
exec(compile(ast.Module(body=nodes, type_ignores=[]), "light.py", "exec"), ns)
UnavailableController = ns["UnavailableController"]
UnavailableCombinedBush = ns["UnavailableCombinedBush"]
UnavailablePhysicalGroup = ns["UnavailablePhysicalGroup"]


class PlaceholderTests(unittest.IsolatedAsyncioTestCase):
    async def test_verified_placeholder_retains_virtual_identity_and_never_controls(self):
        entity = UnavailableController(identity("Lounge", "000000000001"), "offline")
        self.assertEqual(entity._attr_unique_id, "000000000001_virtual")
        self.assertEqual(entity.entity_id, "light.twinkly_lounge")
        self.assertFalse(entity._attr_available)
        self.assertEqual(entity._attr_extra_state_attributes["discovery_error"], "offline")
        with self.assertRaisesRegex(RuntimeError, "Controller unavailable"):
            await entity.async_turn_on()
        with self.assertRaisesRegex(RuntimeError, "Controller unavailable"):
            await entity.async_turn_off()

    def test_pane_placeholder_retains_existing_unique_id_and_name(self):
        entity = UnavailableController(identity("Presents", "000000000002", 3), "offline", 1)
        self.assertEqual(entity._attr_unique_id, "000000000002_pane_2")
        self.assertEqual(entity.entity_id, "light.twinkly_presents_medium")
        self.assertEqual(entity._attr_supported_color_modes, {"rgb"})


class PhysicalGroupCacheTests(unittest.TestCase):
    FRONT = "12345678-1234-4321-8123-123456789abc"
    BACK = "abcdef01-1234-4321-8123-123456789abc"

    def setUp(self):
        self.a = device("Lounge", "192.0.2.1")
        self.b = device("Landing", "192.0.2.2")
        self.c = device("Presents", "192.0.2.3")
        self.d = device("Tree", "192.0.2.4")
        self.devices = [self.a, self.b, self.c, self.d]
        self.identities = {d["ip"]: identity(d["name"], f"{i:012x}")
                           for i, d in enumerate(self.devices, 1)}
        self.front = discovery.group_record("Front", [
            dict(d, **{"mac": self.identities[d["ip"]]["mac"]})
            for d in (self.a, self.b)])
        self.back = discovery.group_record("Conservatory", [
            dict(d, **{"mac": self.identities[d["ip"]]["mac"]})
            for d in (self.c, self.d)])

    def test_group_uid_is_canonical_and_requires_physical_role(self):
        self.assertEqual(discovery.observed_group_uid(
            {"mode": "slave", "uid": self.FRONT.upper()}), self.FRONT)
        for value in (None, {}, {"mode": "none", "uid": self.FRONT},
                      {"mode": "master", "uid": "invalid"}):
            self.assertIsNone(discovery.observed_group_uid(value))

    def test_cache_sanitizes_metadata(self):
        data = {"groups": {self.FRONT: dict(self.front, token="secret"),
                           self.BACK: {"name": "Broken", "members": {"x": "bad"}},
                           "invalid": self.front}}
        self.assertEqual(discovery.read_group_cache(data), {self.FRONT: self.front})

    def test_incomplete_group_retains_unavailable_aggregate(self):
        result = discovery.select_group_records({self.FRONT: self.front},
            {self.BACK: self.back}, self.identities, {self.a["ip"]: self.FRONT,
            self.c["ip"]: self.BACK, self.d["ip"]: self.BACK})
        self.assertEqual(result, {self.FRONT: self.front, self.BACK: self.back})
        rows = discovery.group_report(result, {self.BACK: self.back},
            {self.a["ip"]: self.FRONT, self.c["ip"]: self.BACK, self.d["ip"]: self.BACK},
            self.devices, {self.FRONT})
        front = next(row for row in rows if row["group_uid"] == self.FRONT)
        self.assertEqual(front["status"], "unavailable")
        self.assertEqual(front["unverified_controllers"], ["Landing"])
        self.assertEqual(front["observed_members"], 1)
        self.assertTrue(front["placeholder"])

    def test_all_offline_group_retains_identity_only(self):
        result = discovery.select_group_records({self.FRONT: self.front}, {},
                                                self.identities, {})
        self.assertEqual(result, {self.FRONT: self.front})

    def test_removed_or_replaced_controller_invalidates_group(self):
        for identities in ({ip: value for ip, value in self.identities.items() if ip != self.a["ip"]},
                           dict(self.identities, **{self.a["ip"]: identity("Lounge", "000000000099")})):
            self.assertEqual(discovery.select_group_records({self.FRONT: self.front}, {},
                                                            identities, {}), {})

    def test_live_membership_change_invalidates_group(self):
        for observed in ({self.a["ip"]: self.BACK}, {self.a["ip"]: None},
                         {self.c["ip"]: self.FRONT}):
            self.assertEqual(discovery.select_group_records({self.FRONT: self.front}, {},
                                                            self.identities, observed), {})

    def test_verified_group_replaces_cached_record(self):
        updated = dict(self.front, name="New Front")
        self.assertEqual(discovery.select_group_records({self.FRONT: self.front},
            {self.FRONT: updated}, self.identities, {}), {self.FRONT: updated})

    def test_cached_group_does_not_overlap_verified_members(self):
        self.assertEqual(discovery.select_group_records({self.FRONT: self.front},
            {self.BACK: dict(self.front, name="Moved")}, self.identities, {}),
            {self.BACK: dict(self.front, name="Moved")})

    def test_conflicting_cached_groups_are_discarded(self):
        self.assertEqual(discovery.select_group_records({self.FRONT: self.front,
            self.BACK: dict(self.front, name="Other")}, {}, self.identities, {}), {})

    def test_cached_group_cannot_duplicate_live_entity_slug(self):
        live = dict(self.back, name="FRONT")
        self.assertEqual(discovery.select_group_records({self.FRONT: self.front},
            {self.BACK: live}, self.identities, {}), {self.BACK: live})

    def test_ambiguous_cached_entity_names_are_discarded(self):
        self.assertEqual(discovery.select_group_records({self.FRONT: self.front,
            self.BACK: dict(self.back, name="FRONT")}, {}, self.identities, {}), {})


class PhysicalGroupPlaceholderTests(unittest.IsolatedAsyncioTestCase):
    async def test_placeholder_keeps_identity_but_cannot_control_hardware(self):
        uid = PhysicalGroupCacheTests.FRONT
        entity = UnavailablePhysicalGroup(uid, {"name": "Front", "members": {"a": "b", "c": "d"}})
        self.assertEqual(entity._attr_unique_id, "physical_group_" + uid)
        self.assertEqual(entity.entity_id, "light.twinkly_front")
        self.assertFalse(entity._attr_available)
        self.assertFalse(hasattr(entity, "twinkly_group"))
        self.assertEqual(entity._attr_extra_state_attributes["expected_controllers"], 2)
        with self.assertRaisesRegex(RuntimeError, "Physical group unavailable"):
            await entity.async_turn_on()
        with self.assertRaisesRegex(RuntimeError, "Physical group unavailable"):
            await entity.async_turn_off()


class CombinedBushTests(unittest.TestCase):
    def setUp(self):
        self.top = device("BackR Bush Top", "192.0.2.1")
        self.bottom = device("Back Right Bush Bottom", "192.0.2.2")
        self.devices = [self.bottom, self.top]
        self.identities = {
            self.top["ip"]: identity(self.top["name"], "000000000001"),
            self.bottom["ip"]: identity(self.bottom["name"], "000000000002", 3),
        }
        self.managed = dict(self.identities)
        self.aliases = discovery.COMBINED_BUSHES[1][2]

    def resolve(self):
        return discovery.resolve_combined_bush(
            self.devices, self.identities, self.managed, self.aliases)

    def test_verified_parts_are_returned_in_top_bottom_order(self):
        self.assertEqual(self.resolve(), ("managed", [self.top, self.bottom]))

    def test_offline_half_retains_unavailable_pair(self):
        self.managed.pop(self.bottom["ip"])
        self.assertEqual(self.resolve(), ("unavailable", [self.top, self.bottom]))

    def test_both_offline_halves_retain_unavailable_pair(self):
        self.managed.clear()
        self.assertEqual(self.resolve(), ("unavailable", [self.top, self.bottom]))

    def test_duplicate_alias_even_when_offline_blocks_playback(self):
        self.devices.append(device("Back Bush Top", "192.0.2.3"))
        self.assertEqual(self.resolve(), ("ambiguous", []))

    def test_removed_half_does_not_create_placeholder(self):
        self.devices.remove(self.bottom)
        self.assertEqual(self.resolve(), ("unconfigured", []))

    def test_unknown_hardware_does_not_create_placeholder(self):
        self.identities.pop(self.bottom["ip"])
        self.managed.pop(self.bottom["ip"])
        self.assertEqual(self.resolve(), ("unverified", [self.top, self.bottom]))

    def test_duplicate_mac_does_not_create_placeholder(self):
        self.identities[self.bottom["ip"]] = dict(
            self.identities[self.bottom["ip"]], mac="000000000001")
        self.assertEqual(self.resolve()[0], "unverified")

    def test_inconsistent_managed_identity_is_rejected(self):
        self.managed[self.bottom["ip"]] = dict(
            self.identities[self.bottom["ip"]], mac="000000000099")
        self.assertEqual(self.resolve()[0], "unverified")

    def test_front_aliases_are_separate_from_back(self):
        self.assertEqual(discovery.resolve_combined_bush(
            self.devices, self.identities, self.managed,
            discovery.COMBINED_BUSHES[0][2]), ("unconfigured", []))


class CombinedBushPlaceholderTests(unittest.IsolatedAsyncioTestCase):
    async def test_placeholder_preserves_entity_without_targets(self):
        entity = UnavailableCombinedBush("Back Right Bush", "back_right_bush",
            [identity("Top", "000000000001"), identity("Bottom", "000000000002", 3)],
            ["Bottom"])
        self.assertEqual(entity.entity_id, "light.twinkly_back_right_bush")
        self.assertEqual(entity._attr_unique_id, "combined_back_right_bush")
        self.assertFalse(entity._attr_available)
        self.assertEqual(entity._attr_supported_color_modes, {"rgb"})
        self.assertEqual(entity._attr_extra_state_attributes["unverified_controllers"], ["Bottom"])
        self.assertFalse(hasattr(entity, "targets"))
        self.assertFalse(hasattr(entity, "parts"))
        with self.assertRaisesRegex(RuntimeError, "Combined bush unavailable"):
            await entity.async_turn_on()
        with self.assertRaisesRegex(RuntimeError, "Combined bush unavailable"):
            await entity.async_turn_off()

    def test_rgbw_placeholder_preserves_colour_mode(self):
        entity = UnavailableCombinedBush("Front Left Bush", "front_left_bush",
            [identity("Top", "000000000001"), identity("Bottom", "000000000002")],
            ["Top", "Bottom"])
        self.assertEqual(entity._attr_supported_color_modes, {"rgbw"})
        self.assertFalse(entity._attr_extra_state_attributes["combined_3d_ready"])


if __name__ == "__main__":
    unittest.main()
