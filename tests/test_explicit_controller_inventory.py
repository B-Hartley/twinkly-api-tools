"""Regression tests for authoritative controller lists and native discovery."""
import importlib.util
import json
from pathlib import Path
import types
import unittest

ROOT = Path(__file__).resolve().parents[1] / "custom_components/twinkly_area_state"
spec = importlib.util.spec_from_file_location("inventory_under_test", ROOT / "inventory.py")
inventory = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inventory)

validate = inventory.validate_devices
native_devices = inventory.configured_twinkly_devices


def device(name, ip):
    return {"name": name, "ip": ip}


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.a = device("Front", "192.168.1.10")
        self.b = device("Conservatory", "192.168.1.11")
        self.c = device("Office", "192.168.1.12")

    def test_manual_and_native_addresses_must_be_private_lan(self):
        for ip in ("127.0.0.1", "169.254.1.1", "0.0.0.1", "8.8.8.8", "224.0.0.1",
                   "255.255.255.255", "192.0.2.1", "fd00::1", "garden.invalid"):
            with self.subTest(ip=ip):
                with self.assertRaises(ValueError):
                    validate(json.dumps([device("Garden", ip)]))
                self.assertEqual(native_devices([types.SimpleNamespace(data={"host": ip})]), [])
        for ip in ("10.5.1.1", "172.31.255.5", "192.168.1.1"):
            self.assertEqual(validate(json.dumps([device("Garden", ip)])), [device("Garden", ip)])

    def test_legacy_inventory_still_merges_native_devices(self):
        result = inventory.effective_controller_inventory([self.a], [self.a, self.b])
        self.assertEqual(result, [self.a, self.b])

    def test_explicit_removal_does_not_reappear_after_reload(self):
        result = inventory.effective_controller_inventory([self.a], [self.a, self.b], explicit=True)
        self.assertEqual(result, [self.a])
        self.assertEqual(inventory.effective_controller_inventory(result, [self.a, self.b], explicit=True), [self.a])

    def test_new_native_device_does_not_change_explicit_inventory(self):
        result = inventory.effective_controller_inventory([self.a, self.b], [self.c], explicit=True)
        self.assertEqual(result, [self.a, self.b])

    def test_copy_does_not_modify_saved_inventory(self):
        result = inventory.effective_controller_inventory([self.a], [self.b], explicit=True)
        result[0]["name"] = "Other"
        self.assertEqual(self.a["name"], "Front")

    def test_removals_and_address_replacements_require_confirmation(self):
        self.assertEqual(inventory.removed_controller_ips([self.a, self.b], [self.a]), {self.b["ip"]})
        moved = device("Front", "192.168.1.20")
        self.assertEqual(inventory.removed_controller_ips([self.a], [moved]), {self.a["ip"]})

    def test_rename_and_addition_do_not_count_as_removal(self):
        renamed = device("Front display", self.a["ip"])
        self.assertEqual(inventory.removed_controller_ips([self.a], [renamed, self.b]), set())

    def test_whitespace_and_case_cannot_hide_duplicate_names(self):
        for duplicate in (" front ", "FRONT", "Front "):
            with self.subTest(duplicate=duplicate):
                with self.assertRaises(ValueError):
                    validate(json.dumps([self.a, device(duplicate, self.b["ip"])]))

    def test_native_title_collision_is_resolved_and_validated(self):
        entries = [
            types.SimpleNamespace(title="Front 192.168.1.11", data={"host": self.a["ip"]}),
            types.SimpleNamespace(title=" Front ", data={"host": self.c["ip"]}),
            types.SimpleNamespace(title="front", data={"host": self.b["ip"]}),
            types.SimpleNamespace(title="Ignored duplicate IP", data={"host": self.a["ip"]}),
        ]
        result = native_devices(entries)
        self.assertEqual(len(result), 3)
        self.assertEqual(len({d["name"].casefold() for d in result}), 3)
        self.assertEqual(validate(json.dumps(result)), result)

    def test_legacy_merge_keeps_existing_name_and_address(self):
        moved = device("front", "192.168.1.20")
        renamed = device("Other", self.a["ip"])
        result = inventory.effective_controller_inventory([self.a], [moved, renamed, self.b])
        self.assertEqual(result, [self.a, self.b])

    def test_explicit_inventory_preserves_manual_only_devices(self):
        self.assertEqual(inventory.effective_controller_inventory([self.a], [], explicit=True), [self.a])


if __name__ == "__main__":
    unittest.main()
