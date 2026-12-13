"""Exercise the actual blueprint template without a running Home Assistant."""
from pathlib import Path
import unittest

from jinja2 import Environment, StrictUndefined
import yaml


ROOT = Path(__file__).resolve().parents[1]
STATUS = "sensor.twinkly_area_manager_display_status"
FRONT = "light.twinkly_front"
BACK = "light.twinkly_conservatory"


class BlueprintLoader(yaml.SafeLoader):
    pass


BlueprintLoader.add_constructor("!input", lambda loader, node: loader.construct_scalar(node))


class DisplayStartupBlueprintTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.blueprint = yaml.load(
            (ROOT / "examples/display_startup_check_blueprint.yaml").read_text(encoding="utf-8"),
            Loader=BlueprintLoader)
        cls.template = Environment(undefined=StrictUndefined).from_string(
            cls.blueprint["variables"]["twinkly_startup_message"])

    def render(self, policies, state="idle", expected=(FRONT, BACK)):
        def states(entity):
            self.assertEqual(entity, STATUS)
            return state

        def state_attr(entity, attribute):
            self.assertEqual((entity, attribute), (STATUS, "startup_configuration"))
            return policies

        return self.template.render(status_entity=STATUS, expected_displays=expected,
                                    states=states, state_attr=state_attr).strip()

    def test_healthy_configuration_is_silent_even_if_scheduler_suspended(self):
        policies = {FRONT: "automatic_start", BACK: "automatic_start"}
        self.assertEqual(self.render(policies), "")
        self.assertEqual(self.render(policies, state="suspended"), "")

    def test_separate_groups_and_multiple_faults(self):
        message = self.render({FRONT: "manual_start_only", BACK: "scheduling_disabled"})
        self.assertEqual(message.splitlines(), [
            FRONT + ": automatic startup disabled",
            BACK + ": automatic scheduling disabled"])
        self.assertEqual(self.render({FRONT: "automatic_start", BACK: "invalid"}),
                         BACK + ": saved profile invalid")

    def test_missing_unknown_and_unreadable_configuration(self):
        self.assertIn("not reported", self.render(None))
        self.assertIn("not reported", self.render([]))
        self.assertIn(FRONT + ": startup configuration not reported", self.render({}))
        self.assertIn("unrecognised", self.render({FRONT: "unexpected"}, expected=(FRONT,)))
        self.assertIn("unrecognised", self.render({FRONT: []}, expected=(FRONT,)))
        self.assertIn("storage unreadable",
                      self.render({FRONT: "storage_unreadable"}, expected=(FRONT,)))

    def test_unavailable_status_never_trusts_stale_attributes(self):
        for state in ("unknown", "unavailable", "unload_pending"):
            with self.subTest(state=state):
                self.assertIn("unavailable or unloading", self.render(
                    {FRONT: "automatic_start", BACK: "automatic_start"}, state=state))

    def test_empty_selection_and_notification_only_default(self):
        self.assertIn("No expected displays", self.render({}, expected=()))
        self.assertEqual(self.blueprint["actions"], "notification_actions")
        inputs = self.blueprint["blueprint"]["input"]
        self.assertEqual(inputs["notification_actions"]["default"][0]["action"],
                         "persistent_notification.create")
        condition = Environment().from_string(self.blueprint["conditions"][0]["value_template"])
        self.assertEqual(condition.render(twinkly_startup_message=""), "False")
        self.assertEqual(condition.render(twinkly_startup_message="Problem"), "True")
