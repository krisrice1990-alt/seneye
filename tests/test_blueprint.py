"""Safety blueprint structure tests (no HA runtime needed)."""

import pathlib
import re
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
BLUEPRINT = (
    ROOT / "blueprints" / "automation" / "krisrice1990-alt"
    / "seneye_safety.yaml"
)


class _Loader(yaml.SafeLoader):
    pass


_Loader.add_constructor(
    "!input", lambda loader, node: {"!input": loader.construct_scalar(node)}
)


def _inputs(blueprint):
    """Flatten sectioned inputs to {key: spec}."""
    flat = {}
    for key, spec in blueprint["input"].items():
        if "input" in spec:  # section
            flat.update(spec["input"])
        else:
            flat[key] = spec
    return flat


def _input_refs(node):
    refs = set()
    if isinstance(node, dict):
        if set(node) == {"!input"}:
            refs.add(node["!input"])
        for value in node.values():
            refs |= _input_refs(value)
    elif isinstance(node, list):
        for value in node:
            refs |= _input_refs(value)
    return refs


class BlueprintTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = BLUEPRINT.read_text()
        cls.doc = yaml.load(cls.text, Loader=_Loader)
        cls.inputs = _inputs(cls.doc["blueprint"])

    def test_blueprint_header(self):
        bp = self.doc["blueprint"]
        self.assertEqual(bp["domain"], "automation")
        self.assertTrue(bp["name"])
        self.assertIn("min_version", bp["homeassistant"])

    def test_every_input_defined_and_used(self):
        refs = _input_refs(
            {k: v for k, v in self.doc.items() if k != "blueprint"}
        )
        self.assertEqual(refs, set(self.inputs))

    def test_required_and_optional_inputs(self):
        for key in (
            "temperature_sensor", "ph_sensor", "nh3_sensor",
            "o2_sensor", "temperature_safe_min",
            "temperature_safe_max", "ph_safe_min", "ph_safe_max",
            "nh3_safe_max", "o2_safe_min", "problem_sensors",
            "slide_days_left",
        ):
            self.assertNotIn("default", self.inputs[key], key)
        for key in ("heater_switch", "maintenance_sensor"):
            self.assertEqual(self.inputs[key]["default"], [], key)
        self.assertEqual(self.inputs["cooldown_minutes"]["default"], 30)
        self.assertEqual(self.inputs["slide_warn_days"]["default"], 7)

    def test_entity_thresholds_not_plain_numbers(self):
        for key in (
            "temperature_safe_min", "temperature_safe_max",
            "ph_safe_min", "ph_safe_max", "nh3_safe_max",
            "o2_safe_min",
        ):
            selector = self.inputs[key]["selector"]["entity"]
            filters = selector["filter"]
            self.assertTrue(
                any(f.get("domain") == "number" for f in filters), key
            )

    def test_unconfirmed_limits_never_judge(self):
        # Group 6: every read of a user-limit entity is gated
        # on its confirmed attribute; unconfirmed reads none,
        # so no alert/CO2/dosing judgement from a suggestion.
        reads = [
            line for line in self.text.splitlines()
            if "states(" in line and "_safe_" in line
        ]
        self.assertTrue(reads)
        for line in reads:
            self.assertIn(
                "state_attr", line, line
            )
            self.assertIn("'confirmed') == true", line, line)
        # Heater/fan thresholds are numbers the user typed
        # into the blueprint itself: they stay ungated.
        variables = self.doc["variables"]
        self.assertNotIn(
            "confirmed", variables["heater_cutoff_needed"]
        )
        self.assertNotIn(
            "confirmed", variables["fan_turn_on_needed"]
        )
        # README entity table lists the user-limit entities.
        readme = (ROOT / "README.md").read_text()
        self.assertIn("user limit", readme.lower())
        self.assertIn("unconfirmed", readme.lower())

    def test_only_fan_may_turn_on(self):
        # Heater/CO2/dosing are turn-off only. The fan/chiller
        # turn-on is the sole turn_on, guarded by its toggle via
        # fan_turn_on_needed.
        self.assertIn("homeassistant.turn_off", self.text)
        self.assertEqual(self.text.count("homeassistant.turn_on"), 1)
        actions = str(self.doc["actions"])
        on_at = actions.index("homeassistant.turn_on")
        self.assertIn("fan_chiller_switch", actions[on_at:on_at + 120])
        variables = self.doc["variables"]
        self.assertIn(
            "enable_fan_chiller", variables["fan_turn_on_needed"]
        )

    def test_safety_actions_default_off(self):
        for key in (
            "enable_co2_cutoff", "enable_dosing_pause",
            "enable_fan_chiller", "enable_critical_alert",
            "enable_voice_announce",
        ):
            self.assertIs(self.inputs[key]["default"], False, key)
            self.assertIn("boolean", self.inputs[key]["selector"], key)
        for key in (
            "co2_switch", "dosing_switch", "fan_chiller_switch",
            "camera_entity", "voice_action",
        ):
            self.assertEqual(self.inputs[key]["default"], [], key)

    def test_co2_dosing_fail_safe_guards(self):
        variables = self.doc["variables"]
        co2 = variables["co2_cutoff_needed"]
        self.assertIn("enable_co2_cutoff", co2)
        self.assertIn("ph_value is not none", co2)
        self.assertIn("ph_value < ph_safe_min_value", co2)
        dosing = variables["dosing_pause_needed"]
        self.assertIn("enable_dosing_pause", dosing)
        self.assertIn("nh3_value is not none", dosing)
        self.assertIn("nh3_value > nh3_safe_max_value", dosing)

    def test_fan_hysteresis_fail_safe(self):
        variables = self.doc["variables"]
        on = variables["fan_turn_on_needed"]
        off = variables["fan_turn_off_needed"]
        for tpl in (on, off):
            self.assertIn("temperature_value is not none", tpl)
            # Stop below start required, else no change.
            # Compared on the unit-converted values.
            self.assertIn(
                "fan_stop_value | float(none) is not none", tpl
            )
            self.assertIn(
                "fan_stop_value | float < fan_start_value | float",
                tpl,
            )
        self.assertIn(">= fan_start_value", on)
        self.assertIn("<= fan_stop_value", off)

    def test_critical_camera_voice_wiring(self):
        actions = str(self.doc["actions"])
        self.assertIn("critical_notify_action", actions)
        self.assertIn("enable_critical_alert", actions)
        self.assertIn("camera.snapshot", actions)
        self.assertIn("continue_on_error", actions)
        self.assertIn("snapshot_path", actions)
        self.assertIn("voice_action", actions)
        self.assertIn("enable_voice_announce", actions)
        # Critical default is the same persistent notification.
        default = self.inputs["critical_notify_action"]["default"]
        self.assertEqual(
            default[0]["action"], "persistent_notification.create"
        )

    def test_unavailable_is_fail_safe(self):
        # float(none) guards: unavailable/unknown -> none -> skipped.
        self.assertIn("float(none)", self.text)
        self.assertIn("temperature_value is not none", self.text)
        self.assertIn("value is not none", self.text)

    def test_cooldown_and_no_spam_mode(self):
        self.assertEqual(self.doc["mode"], "queued")
        self.assertEqual(self.doc["max"], 2)
        self.assertIn("wait_template", self.text)
        self.assertIn("cooldown_minutes", self.text)
        # The only plain delay is the anti-flap pacing step,
        # which runs after the cutoff action already fired.
        self.assertEqual(self.text.count("delay:"), 1)
        self.assertIn("new_urgent_trip and not urgent_notify_needed",
                      self.text)

    def test_maintenance_never_blocks_heater(self):
        variables = self.doc["variables"]
        self.assertIn("maintenance_on", variables["alert_needed"])
        self.assertNotIn("maintenance", variables["heater_cutoff_needed"])

    def test_notify_default_uses_title_message(self):
        default = self.inputs["notify_action"]["default"]
        self.assertEqual(
            default[0]["action"], "persistent_notification.create"
        )
        self.assertIn("{{ title }}", str(default))
        self.assertIn("{{ message }}", str(default))

    def test_readme_import_button_and_version(self):
        readme = (ROOT / "README.md").read_text()
        self.assertIn("my.home-assistant.io/redirect/blueprint_import", readme)
        self.assertIn("seneye_safety.yaml", readme)
        const = (ROOT / "custom_components/seneye/const.py").read_text()
        manifest = (ROOT / "custom_components/seneye/manifest.json").read_text()
        version = re.search(r'VERSION = "([^"]+)"', const).group(1)
        self.assertIn(f'"version": "{version}"', manifest)


if __name__ == "__main__":
    unittest.main()


WARNINGS = (
    ROOT / "blueprints" / "automation" / "krisrice1990-alt"
    / "seneye_warnings.yaml"
)


class SafetyUnitAndEmptyInputTest(unittest.TestCase):
    """Group 7: unit-aware thresholds, empty inputs warn."""

    @classmethod
    def setUpClass(cls):
        cls.text = BLUEPRINT.read_text()
        cls.doc = yaml.load(cls.text, Loader=_Loader)
        cls.inputs = _inputs(cls.doc["blueprint"])

    def test_threshold_unit_input_and_conversion(self):
        unit = self.inputs["temperature_threshold_unit"]
        # Legacy default preserves existing setups; explicit
        # °C/°F converts to the sensor unit.
        self.assertEqual(unit["default"], "sensor")
        values = [
            option["value"]
            for option in unit["selector"]["select"]["options"]
        ]
        self.assertEqual(values, ["sensor", "°C", "°F"])
        variables = self.doc["variables"]
        for key in (
            "heater_cutoff_value", "fan_start_value", "fan_stop_value",
        ):
            tpl = variables[key]
            self.assertIn("raw * 9 / 5 + 32", tpl, key)
            self.assertIn("(raw - 32) * 5 / 9", tpl, key)
            self.assertIn("sensor_temperature_unit", tpl, key)
        # Every comparison uses converted values, never the raw
        # typed numbers (a Fahrenheit sensor with Celsius
        # numbers typed must still cut).
        for raw in (
            "temperature_value > heater_cutoff | float",
            "temp > heater_cutoff | float",
            "temperature_value >= fan_start_temperature | float",
            "temperature_value <= fan_stop_temperature | float",
        ):
            self.assertNotIn(raw, self.text)
        self.assertIn(
            "temperature_value > heater_cutoff_value | float",
            variables["heater_cutoff_needed"],
        )
        # Unconvertible unit: warning, heater/fan left alone
        # (converted value is none, comparisons require not none).
        self.assertIn(
            "cannot be checked", variables["temperature_unit_warning"]
        )
        self.assertIn(
            "heater_cutoff_value | float(none) is not none",
            variables["heater_cutoff_needed"],
        )

    def test_empty_safety_inputs_warn(self):
        # Maintenance/problem empty: said in every alert.
        self.assertIn("Maintenance sensor not picked", self.text)
        self.assertIn("No problem sensors picked", self.text)
        self.assertIn(
            "NOT paused during maintenance",
            self.inputs["maintenance_sensor"]["description"],
        )
        # Enabled cutoff with no switch: alerts on condition.
        self.assertIn("no heater switch is picked", self.text)
        self.assertIn("no CO2 switch is picked", self.text)
        self.assertIn("no dosing switch is picked", self.text)
        self.assertIn("no fan/chiller switch is picked", self.text)
        self.assertIn("no voice action is set", self.text)


class SafetyCutoffNeverWaitsTest(unittest.TestCase):
    """Regression: cooldown must never postpone the heater cutoff."""

    @classmethod
    def setUpClass(cls):
        cls.text = BLUEPRINT.read_text()
        cls.doc = yaml.load(cls.text, Loader=_Loader)
        cls.repeat = cls.doc["actions"][1]["repeat"]
        cls.sequence = cls.repeat["sequence"]

    def test_delay_only_anti_flap_after_cutoff(self):
        # One delay, after every turn_off step, gated on a
        # suppressed urgent repeat (flapping switch). It can
        # never sit before a first cutoff.
        delay_at = next(
            i for i, step in enumerate(self.sequence)
            if "'delay'" in str(step)
        )
        cutoff_at = next(
            i for i, step in enumerate(self.sequence)
            if "homeassistant.turn_off" in str(step)
        )
        self.assertLess(cutoff_at, delay_at)
        self.assertIn(
            "new_urgent_trip and not urgent_notify_needed",
            str(self.sequence[delay_at]),
        )

    def test_cooldown_is_wait_template_on_live_cutoff(self):
        wait_step = self.sequence[-1]
        wait = wait_step["then"][0]
        template = wait["wait_template"]
        # Live states, not stale run variables.
        self.assertIn("states(temperature_sensor)", template)
        self.assertIn("heater_cutoff", template)
        self.assertIn("heater_on_live", template)
        # Already-alerted stuck switch must not wake the wait:
        # that was the urgent-notify flood.
        self.assertIn("not heater_alerted", template)
        self.assertIn("not co2_alerted", template)
        self.assertIn("not dosing_alerted", template)
        # Fail safe: unavailable -> none -> template false.
        self.assertIn("float(none)", template)
        self.assertIn("temp is not none", template)
        # Maintenance never blocks the wake-up.
        self.assertNotIn("maintenance", template)
        self.assertEqual(
            wait["timeout"], {"minutes": {"!input": "cooldown_minutes"}}
        )
        self.assertTrue(wait["continue_on_timeout"])

    def test_cutoff_runs_before_wait_each_pass(self):
        kinds = [list(step.keys())[0] for step in self.sequence]
        cutoff_at = next(
            i for i, step in enumerate(self.sequence)
            if "homeassistant.turn_off" in str(step)
        )
        wait_at = next(
            i for i, step in enumerate(self.sequence)
            if "wait_template" in str(step)
        )
        self.assertLess(cutoff_at, wait_at)
        self.assertEqual(kinds[0], "variables")  # refresh first

    def test_loop_exits_when_clear_and_refreshes_values(self):
        until = self.repeat["until"][0]["value_template"]
        self.assertIn("heater_cutoff_needed", until)
        self.assertIn("alert_needed", until)
        refreshed = self.sequence[0]["variables"]
        self.assertIn("problems_text", refreshed)
        self.assertIn("temperature_value", refreshed)

    def test_bounded_wait_for_switches_off(self):
        # After turn_off, a bounded 30 s wait for the safe
        # state, before notify: lagging switch gets time,
        # stuck switch cannot spin the loop.
        waits = [
            step for step in self.sequence
            if "wait_template" in str(step)
        ]
        bounded = waits[0]["then"][0]
        self.assertEqual(bounded["timeout"], {"seconds": 30})
        self.assertTrue(bounded["continue_on_timeout"])
        kinds = [str(step) for step in self.sequence]
        bounded_at = next(
            i for i, s in enumerate(kinds) if "'seconds': 30" in s
        )
        notify_at = next(
            i for i, s in enumerate(kinds)
            if "notify_action" in s
        )
        self.assertLess(bounded_at, notify_at)

    def test_episode_flags_and_pacing_timestamps(self):
        init = self.doc["actions"][0]["variables"]
        for key in ("heater_alerted", "co2_alerted",
                    "dosing_alerted", "fan_attempted"):
            self.assertIs(init[key], False, key)
        text = str(self.sequence)
        # Flags set from stuck reality after the bounded wait.
        self.assertIn("heater_stuck", text)
        self.assertIn("STILL ON", self.text)
        # Repeat alerts paced by timestamp, urgent anti-flap.
        self.assertIn("last_alert_at", text)
        self.assertIn("last_urgent_at", text)
        self.assertIn(">= 120", text)
        self.assertIn("cooldown_minutes | float * 60", text)

    def test_queued_mode_kept_for_no_spam(self):
        self.assertEqual(self.doc["mode"], "queued")
        self.assertEqual(self.doc["max"], 2)


class WarningsBlueprintTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = WARNINGS.read_text()
        cls.doc = yaml.load(cls.text, Loader=_Loader)
        cls.inputs = _inputs(cls.doc["blueprint"])

    def test_every_input_defined_and_used(self):
        refs = _input_refs(
            {k: v for k, v in self.doc.items() if k != "blueprint"}
        )
        self.assertEqual(refs, set(self.inputs))

    def test_all_warnings_default_off(self):
        for key in (
            "enable_fast_change", "enable_offline",
            "enable_light_too_long", "enable_par_too_high",
            "enable_slide_forecast", "enable_daily_report",
            "enable_water_change",
        ):
            self.assertIs(self.inputs[key]["default"], False, key)
            self.assertIn("boolean", self.inputs[key]["selector"], key)

    def test_no_switch_control_and_fail_safe(self):
        self.assertNotIn("turn_on", self.text)
        self.assertNotIn("turn_off", self.text)
        self.assertIn("float(none)", self.text)

    def test_slide_forecast_tiers(self):
        triggers = {
            t.get("id"): t for t in self.doc["triggers"] if t.get("id")
        }
        self.assertEqual(triggers["slide_14"]["below"], 14)
        self.assertEqual(triggers["slide_7"]["below"], 7)
        self.assertEqual(triggers["slide_3"]["below"], 3)

    def test_readme_lists_warnings_blueprint(self):
        readme = (ROOT / "README.md").read_text()
        self.assertIn("seneye_warnings.yaml", readme)
        self.assertIn("off by default", readme.lower())

    def test_daily_report_judges_confirmed_limits(self):
        # Group 7: all good requires confirmed-limit judgement;
        # out-of-range is named, unchecked is listed.
        for key in (
            "temperature_safe_min", "temperature_safe_max",
            "ph_safe_min", "ph_safe_max", "nh3_safe_max",
            "o2_safe_min",
        ):
            self.assertEqual(self.inputs[key]["default"], [], key)
        self.assertIn("out_of_range", self.text)
        self.assertIn("not_checked", self.text)
        self.assertIn("Out of range:", self.text)
        self.assertIn("Not checked:", self.text)
        self.assertIn("daily report: all good", self.text)
        # All-good title is gated on every check.
        title_at = self.text.index("daily report: check tank")
        gate = self.text[title_at - 300:title_at]
        self.assertIn("out_of_range", gate)
        self.assertIn("not_checked", gate)
        self.assertIn("readings_present", gate)
        # Only confirmed limits judge; empty/unconfirmed/
        # unavailable limits are not checked, never passed.
        self.assertIn("'confirmed') == true", self.text)
        self.assertIn("(not picked)", self.text)
        self.assertIn("(unconfirmed)", self.text)
        self.assertIn("problem sensors (none picked", self.text)
        self.assertIn("slide days left (unavailable)", self.text)
        self.assertIn("PAR warnings (picked PAR sensor", self.text)

    def test_fast_change_unit_conversion(self):
        unit = self.inputs["temperature_change_unit"]
        self.assertEqual(unit["default"], "sensor")
        tpl = self.doc["variables"]["temperature_change_warn_value"]
        self.assertIn("raw * 9 / 5", tpl)
        self.assertIn("raw * 5 / 9", tpl)
        self.assertIn(
            "temperature_change_warn_value | float", self.text
        )
        self.assertNotIn(
            ">= temperature_change_warn | float", self.text
        )


class ReauditGroupCBlueprintTest(unittest.TestCase):
    """Unknown/expired never passes silently (simulated)."""

    @classmethod
    def setUpClass(cls):
        cls.safety = BLUEPRINT.read_text()
        cls.warnings = WARNINGS.read_text()

    def test_daily_unknown_problem_and_expired_slide(self):
        # Picked-but-unknown/unavailable problem sensor is
        # not checked, so the all-good title cannot fire.
        self.assertIn(
            "states(entity) in ['unknown', 'unavailable']",
            self.warnings,
        )
        self.assertIn("problem sensor ", self.warnings)
        self.assertIn("not checked)", self.warnings)
        # Slide 0/expired is a named problem.
        self.assertIn("slide_days <= 0", self.warnings)
        self.assertIn(
            "Slide expired (0 days left)", self.warnings
        )
        # Slide forecast wording matches below-14/7/3 triggers.
        self.assertIn("below 14/7/3", self.warnings)
        self.assertNotIn("Warn at 14", self.warnings)

    def test_safety_unknown_not_checked_in_alert_text(self):
        for text in (
            "Maintenance sensor ",
            "maintenance was not checked",
            "Problem sensor ",
            "Heater switch ",
            "heater cutoff was not checked",
            # Heater unknown past cutoff alerts on its own,
            # in both safety_problems_text copies.
            "before any cutoff action, so the heater cutoff "
            "was not checked for it",
        ):
            self.assertIn(text, self.safety)
        self.assertEqual(
            self.safety.count(
                "before any cutoff action, so the heater cutoff "
                "was not checked for it"
            ),
            2,
        )


class Reaudit3BlueprintTest(unittest.TestCase):
    """Success only when ALL targets confirmed; PAR unit gate.

    Simulated/structure only: no HA runtime, so these pin the
    template gates that decide the wording, in both
    safety_problems_text copies where the blueprint
    duplicates them.
    """

    @classmethod
    def setUpClass(cls):
        cls.safety = BLUEPRINT.read_text()
        cls.safety_doc = yaml.load(cls.safety, Loader=_Loader)
        cls.sequence = cls.safety_doc["actions"][1]["repeat"]["sequence"]
        cls.post_wait = next(
            step["variables"] for step in cls.sequence
            if "variables" in step
            and "heater_all_off" in step["variables"]
        )
        cls.message = next(
            step["variables"]["message"] for step in cls.sequence
            if "variables" in step
            and "message" in step["variables"]
            and "sent, not confirmed" in step["variables"]["message"]
        )
        cls.bounded_wait = next(
            step["then"][0]["wait_template"] for step in cls.sequence
            if "wait_template" in str(step)
            and "'seconds': 30" in str(step)
        )
        cls.problems_copies = [
            cls.safety_doc["variables"]["safety_problems_text"],
            cls.sequence[0]["variables"]["safety_problems_text"],
        ]
        cls.warnings = WARNINGS.read_text()
        cls.warnings_doc = yaml.load(cls.warnings, Loader=_Loader)
        cls.branches = {}
        for branch in cls.warnings_doc["actions"][0]["choose"]:
            for condition in branch["conditions"]:
                if condition.get("condition") == "trigger":
                    ids = condition["id"]
                    for trigger_id in (
                        ids if isinstance(ids, list) else [ids]
                    ):
                        cls.branches[trigger_id] = branch

    def test_success_wording_needs_every_target_desired(self):
        # All-desired means every picked target, counted
        # against the picked list -- unknown/unavailable and
        # opposite states both fail it.
        for key, group in (
            ("heater_all_off", "heater_switch"),
            ("co2_all_off", "co2_switch"),
            ("dosing_all_off", "dosing_switch"),
        ):
            tpl = self.post_wait[key]
            self.assertIn(
                f"expand({group}) | selectattr('state', 'eq', 'off')"
                f" | list | length == {group} | unique | list | length",
                tpl, key,
            )
        fan = self.post_wait["fan_all_desired"]
        for state in ("on", "off"):
            self.assertIn(
                "expand(fan_chiller_switch)"
                f" | selectattr('state', 'eq', '{state}')"
                " | list | length"
                " == fan_chiller_switch | unique | list | length",
                fan,
            )
        # Each success sentence sits behind its all-desired
        # gate, and appears nowhere else.
        for gate, success in (
            ("heater_cutoff_needed and heater_all_off",
             "Heater switch turned off"),
            ("co2_cutoff_needed and co2_all_off",
             "CO2 turned off"),
            ("dosing_pause_needed and dosing_all_off",
             "Dosing paused"),
            ("fan_turn_on_needed and fan_all_desired",
             "Fan/chiller turned on"),
            ("fan_turn_off_needed and fan_all_desired",
             "Fan/chiller turned off"),
        ):
            self.assertEqual(self.message.count(success), 1, success)
            gate_at = self.message.index(gate)
            success_at = self.message.index(success)
            self.assertLess(gate_at, success_at, success)
            self.assertLess(success_at - gate_at, 400, success)
        # The old "none left opposite, so it worked" test is
        # gone from the whole blueprint.
        for group in (
            "heater_switch", "co2_switch", "dosing_switch",
            "fan_chiller_switch",
        ):
            self.assertNotIn(
                f"expand({group}) | selectattr('state', 'eq', 'on')"
                " | list | length == 0",
                self.safety, group,
            )
            self.assertNotIn(
                f"expand({group}) | selectattr('state', 'eq', 'off')"
                " | list | length == 0",
                self.safety, group,
            )

    def test_unknown_after_wait_sent_not_confirmed_named(self):
        for prefix, group in (
            ("heater", "heater_switch"),
            ("co2", "co2_switch"),
            ("dosing", "dosing_switch"),
            ("fan", "fan_chiller_switch"),
        ):
            flag = self.post_wait[f"{prefix}_unconfirmed"]
            self.assertIn(
                f"expand({group}) | selectattr('state', 'in',"
                " ['unknown', 'unavailable'])",
                flag, prefix,
            )
            names = self.post_wait[f"{prefix}_unconfirmed_names"]
            self.assertIn(f"for entity in {group}", names, prefix)
            self.assertIn(
                "states(entity) in ['unknown', 'unavailable']",
                names, prefix,
            )
            self.assertIn("friendly_name", names, prefix)
            self.assertIn("join(', ')", names, prefix)
            # Independent if, not elif behind stuck: a group
            # with one stuck and one unknown switch reports
            # both, naming the unknown one.
            self.assertIn(
                f"{{% if {prefix}_unconfirmed %}}", self.message
            )
            self.assertIn(
                "sent, not confirmed for ' ~ "
                f"({prefix}_unconfirmed_names | trim)",
                self.message, prefix,
            )
        # Fan wording names the direction that was sent.
        self.assertIn(
            "'on' if fan_turn_on_needed else 'off'", self.message
        )
        # The bounded wait waits for all-desired (unknown
        # keeps waiting to the 30 s timeout), gated on the
        # actions actually sent this pass.
        for snippet in (
            "not heater_cutoff_needed",
            "not co2_cutoff_needed",
            "not dosing_pause_needed",
            "not fan_turn_on_needed",
            "not fan_turn_off_needed",
            "heater_switch | unique | list | length",
            "co2_switch | unique | list | length",
            "dosing_switch | unique | list | length",
            "fan_chiller_switch | unique | list | length",
        ):
            self.assertIn(snippet, self.bounded_wait)

    def test_pre_action_unknown_not_checked_all_groups(self):
        # Condition met + a target unknown/unavailable before
        # any action: a named not-checked note in BOTH
        # safety_problems_text copies, so it alerts on its own
        # even when no switch is in the opposite state to act
        # on, and alongside the action when another switch is.
        notes = (
            "before any cutoff action, so the heater cutoff "
            "was not checked for it",
            "before any cutoff action, so the CO2 cutoff "
            "was not checked for it",
            "before any cutoff action, so the dosing pause "
            "was not checked for it",
            "before any fan/chiller action, so the fan/chiller "
            "was not checked for it",
        )
        conditions = (
            "temp_now > cutoff_now",
            "enable_co2_cutoff and co2_switch | length > 0",
            "ph_now < ph_min_now",
            "enable_dosing_pause and dosing_switch | length > 0",
            "nh3_now > nh3_max_now",
            "enable_fan_chiller"
            " and fan_chiller_switch | length > 0",
            "temp_now >= fan_start_now"
            " or temp_now <= fan_stop_now",
        )
        for copy in self.problems_copies:
            for note in notes:
                self.assertIn(note, copy)
            for condition in conditions:
                self.assertIn(condition, copy)
            # Fan note says which state was not confirmed.
            self.assertIn(
                "'on' if temp_now >= fan_start_now else 'off'",
                copy,
            )
        for note in notes:
            self.assertEqual(self.safety.count(note), 2, note)

    def test_par_branches_gate_on_umol_unit_like_daily(self):
        # One shared unit check, defined once: the branches
        # and the daily not-checked list cannot disagree.
        check = self.warnings_doc["variables"]["par_unit_is_umol"]
        self.assertIn(
            "(state_attr(par_sensor, 'unit_of_measurement')"
            " or '')[:4] == 'µmol'",
            check,
        )
        self.assertEqual(self.warnings.count("[:4]"), 1)
        for trigger_id, toggle in (
            ("light_too_long", "enable_light_too_long"),
            ("par_too_high", "enable_par_too_high"),
        ):
            conditions = str(
                self.branches[trigger_id]["conditions"]
            )
            self.assertIn(
                f"{toggle} and par_unit_is_umol", conditions
            )
        daily = self.branches["daily_report"]["sequence"]
        not_checked = daily[0]["variables"]["not_checked"]
        self.assertIn("not par_unit_is_umol", not_checked)
        self.assertIn(
            "PAR warnings (picked PAR sensor unit is not"
            " µmol/s·m²)",
            not_checked,
        )
        # Simulated slice check: a real PAR unit passes, a
        # Lux unit (and missing/empty) never does.
        for unit, expected in (
            ("µmol/s·m²", True),
            ("lx", False),
            ("", False),
            (None, False),
        ):
            self.assertEqual(
                (unit or "")[:4] == "µmol", expected, unit
            )
        self.assertIn("Lux", self.warnings)
        self.assertIn("never fires", self.warnings)


class MaintenanceSafetyNotCheckedTest(unittest.TestCase):
    """Maintenance must not silence safety-not-checked alerts.

    Simulated/structure only: no HA runtime, so these pin the
    split template gates and simulate their boolean logic.
    The audit case: maintenance on, temperature past the
    heater cutoff, heater switch unknown (none on) -- and
    the CO2/dosing/fan unknown-only, enabled-cutoff-no-
    switch and unconvertible-unit equivalents -- used to be
    silent, because alert_needed required not maintenance_on
    and an urgent trip required a switch actually on.
    """

    @classmethod
    def setUpClass(cls):
        cls.text = BLUEPRINT.read_text()
        cls.doc = yaml.load(cls.text, Loader=_Loader)
        cls.sequence = cls.doc["actions"][1]["repeat"]["sequence"]
        cls.normal_copies = [
            cls.doc["variables"]["problems_text"],
            cls.sequence[0]["variables"]["problems_text"],
        ]
        cls.safety_copies = [
            cls.doc["variables"]["safety_problems_text"],
            cls.sequence[0]["variables"]["safety_problems_text"],
        ]
        cls.alert_copies = [
            cls.doc["variables"]["alert_needed"],
            cls.sequence[3]["variables"]["alert_needed"],
        ]
        cls.safety_alert_copies = [
            cls.doc["variables"]["safety_alert_needed"],
            cls.sequence[3]["variables"]["safety_alert_needed"],
        ]

    def test_split_normal_vs_safety_not_checked(self):
        safety_notes = (
            "temperature_unit_warning",
            "no heater switch is picked",
            "heater cutoff was not checked for it",
            "no CO2 switch is picked",
            "CO2 cutoff was not checked for it",
            "no dosing switch is picked",
            "dosing pause was not checked for it",
            "no fan/chiller switch is picked",
            "fan/chiller was not checked for it",
        )
        for normal, safety in zip(
            self.normal_copies, self.safety_copies
        ):
            # Normal list: limits, problem sensors, slide only.
            self.assertIn("your limit", normal)
            self.assertIn("Slide has", normal)
            for note in safety_notes:
                self.assertNotIn(note, normal, note)
                self.assertIn(note, safety, note)
            # Safety list is not the normal list in disguise.
            self.assertNotIn("Slide has", safety)

    def test_maintenance_gates_only_normal_alerts(self):
        for raw_alert in self.alert_copies:
            # Maintenance sits inside the normal-problems
            # clause only; the safety clause is ungated.
            alert = " ".join(raw_alert.split())
            self.assertIn(
                "(problems_text | trim | length > 0"
                " and not maintenance_on)",
                alert,
            )
            self.assertIn(
                "or safety_problems_text | trim | length > 0",
                alert,
            )
            self.assertEqual(alert.count("maintenance_on"), 1)
        for safety_alert in self.safety_alert_copies:
            self.assertIn("safety_problems_text", safety_alert)
            self.assertNotIn("maintenance", safety_alert)
        # Simulated audit cases, mirroring the gate above:
        # (maintenance_on, normal problems, safety problems)
        def alert_needed(maintenance, normal, safety):
            return (bool(normal) and not maintenance) or bool(
                safety
            )

        cases = [
            # Unknown-only heater past cutoff in maintenance:
            # no normal problem, safety problem present.
            ((True, "", "heater unknown"), True),
            # Same for CO2/dosing/fan unknown-only, enabled
            # cutoff with no switch, unconvertible unit: all
            # land in the safety list, so all alert.
            ((True, "", "co2 unknown"), True),
            ((True, "", "no dosing switch"), True),
            ((True, "", "fan unknown"), True),
            ((True, "", "unit cannot be checked"), True),
            # Normal problem alone still pauses in maintenance.
            ((True, "pH out of limits", ""), False),
            # Nothing wrong: silent either way.
            ((True, "", ""), False),
            ((False, "", ""), False),
            # Outside maintenance both lists alert as before.
            ((False, "pH out of limits", ""), True),
            ((False, "", "heater unknown"), True),
        ]
        for args, expected in cases:
            self.assertIs(alert_needed(*args), expected, args)

    def test_safety_alert_urgent_first_cooldown_repeats(self):
        urgent_step = self.sequence[4]["variables"]
        # Urgent even though no switch is on, and maintenance
        # appears nowhere in the urgent/escalation gates.
        self.assertIn(
            "safety_alert_needed", urgent_step["urgent_needed"]
        )
        self.assertIn(
            "safety_alert_needed and not safety_alerted",
            urgent_step["new_urgent_trip"],
        )
        self.assertIn(
            "safety_alert_needed and safety_alerted",
            urgent_step["escalation_needed"],
        )
        for tpl in urgent_step.values():
            self.assertNotIn("maintenance", tpl)
        pacing = self.sequence[5]["variables"]
        # First alert at once (120 s anti-flap only); repeats
        # are escalation, paced by the cooldown timestamp.
        self.assertIn("new_urgent_trip", pacing["urgent_notify_needed"])
        self.assertIn(">= 120", pacing["urgent_notify_needed"])
        self.assertIn(
            "escalation_needed", pacing["regular_notify_needed"]
        )
        self.assertIn(
            "cooldown_minutes | float * 60",
            pacing["regular_notify_needed"],
        )
        # Episode flag: starts clear, clears when the safety
        # problem clears, set only when an alert went out.
        init = self.doc["actions"][0]["variables"]
        self.assertIs(init["safety_alerted"], False)
        refresh = self.sequence[3]["variables"]["safety_alerted"]
        self.assertIn("safety_alerted", refresh)
        self.assertIn("safety_problems_text", refresh)
        flags = self.sequence[19]["variables"]
        self.assertIn("safety_alert_needed", flags["safety_alerted"])
        self.assertIn("notify_needed", flags["safety_alerted"])
        # The loop and the cooldown wait stay alive on a
        # safety problem (alert_needed), so the repeat is
        # the cooldown timeout, not silence or loop speed.
        until = self.doc["actions"][1]["repeat"]["until"][0][
            "value_template"
        ]
        self.assertIn("alert_needed", until)
        self.assertIn("safety_alerted", until)
        wait_gate = self.sequence[-1]["if"][0]["value_template"]
        self.assertIn("alert_needed", wait_gate)
        self.assertIn("safety_alerted", wait_gate)
        # A new safety-not-checked problem wakes the cooldown
        # wait on live states (unknown/no switch for every
        # group, unconvertible unit), gated on not already
        # alerted so repeats stay cooldown-paced.
        wait_template = self.sequence[-1]["then"][0][
            "wait_template"
        ]
        self.assertIn("not safety_alerted", wait_template)
        for snippet in (
            "heater_unknown_live",
            "co2_unknown_live",
            "dosing_unknown_live",
            "fan_unknown_live",
            "heater_switch | length == 0",
            "co2_switch | length == 0",
            "dosing_switch | length == 0",
            "fan_chiller_switch | length == 0",
            "temperature_threshold_unit != 'sensor'",
        ):
            self.assertIn(snippet, wait_template, snippet)
        self.assertNotIn("maintenance", wait_template)
        # Message carries the safety text, title is urgent,
        # and the critical action can break through for it
        # (urgent_needed now includes the safety alert).
        message = self.sequence[15]["variables"]["message"]
        self.assertIn("safety_problems_text | trim", message)
        self.assertIn(
            "safety_problems_text",
            self.doc["variables"]["message"],
        )
        self.assertIn(
            "URGENT", self.doc["variables"]["title"]
        )
        self.assertIn(
            "never a safety-not-checked alert", self.text
        )
        readme = (ROOT / "README.md").read_text()
        self.assertIn("safety-not-checked", readme)
        self.assertIn("even in maintenance", readme)


class FanConfirmationFailureTest(unittest.TestCase):
    """Fan failure inside the limits alerts on the same pass.

    Simulated/structure only. Before: notify_needed was
    decided before the fan action, so a fan that stayed in
    the opposite state (or went unknown) with temperature
    inside the user limits had no normal/urgent alert and
    waited for the cooldown escalation.
    """

    @classmethod
    def setUpClass(cls):
        cls.text = BLUEPRINT.read_text()
        cls.doc = yaml.load(cls.text, Loader=_Loader)
        cls.sequence = cls.doc["actions"][1]["repeat"]["sequence"]

    def test_notify_recomputed_after_bounded_wait(self):
        # The recompute step sits after the post-wait fan
        # state variables and before title/message/notify.
        kinds = [str(step) for step in self.sequence]
        post_wait_at = next(
            i for i, s in enumerate(kinds) if "fan_unconfirmed" in s
            and "fan_all_desired" in s
        )
        recompute_at = next(
            i for i, step in enumerate(self.sequence)
            if "variables" in step
            and set(step["variables"]) == {"notify_needed"}
            and "fan_stuck" in step["variables"]["notify_needed"]
        )
        message_at = next(
            i for i, step in enumerate(self.sequence)
            if "variables" in step and "message" in step["variables"]
        )
        notify_at = next(
            i for i, s in enumerate(kinds) if "notify_action" in s
        )
        self.assertLess(post_wait_at, recompute_at)
        self.assertLess(recompute_at, message_at)
        self.assertLess(message_at, notify_at)
        tpl = self.sequence[recompute_at]["variables"][
            "notify_needed"
        ]
        self.assertIn("fan_stuck or fan_unconfirmed", tpl)
        self.assertIn("not fan_attempted", tpl)
        self.assertIn("last_fan_alert_at", tpl)
        self.assertIn(">= 120", tpl)
        # Simulated inside-limits cases, mirroring the gate:
        # no pre-existing notify, first failure alerts now,
        # confirmed success stays silent, an already-attempted
        # repeat and a flap inside 120 s do not re-alert here
        # (cooldown escalation / safety alert pace those).
        def notify(failure, attempted, since_last_fan):
            return bool(
                failure
                and not attempted
                and since_last_fan >= 120
            )

        self.assertTrue(notify(True, False, 10**9))  # stuck
        self.assertTrue(notify(True, False, 3600))  # unknown
        self.assertFalse(notify(False, False, 10**9))  # success
        self.assertFalse(notify(True, True, 10**9))  # repeat
        self.assertFalse(notify(True, False, 30))  # flap
        # Anti-flap timestamp: starts at 0, moves only when a
        # fan failure was actually notified.
        init = self.doc["actions"][0]["variables"]
        self.assertEqual(init["last_fan_alert_at"], 0)
        flags = next(
            step["variables"] for step in self.sequence
            if "variables" in step
            and "last_fan_alert_at" in step["variables"]
        )
        self.assertIn("notify_needed", flags["last_fan_alert_at"])
        self.assertIn(
            "fan_stuck or fan_unconfirmed",
            flags["last_fan_alert_at"],
        )
        # Unknown fan still is not episode-flagged (its
        # safety-not-checked alert paces repeats); stuck is.
        self.assertEqual(flags["fan_attempted"], "{{ fan_stuck }}")
        readme = (ROOT / "README.md").read_text()
        self.assertIn("inside the user limits", readme)
