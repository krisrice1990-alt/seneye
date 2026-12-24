"""README/strings truth tests (grep-level, simulated).

These pin the claims the audit found false so they cannot
creep back: credential storage, one-request wording, history,
spectrum curve vs measured wavelength spectrum, maintenance
duration, entity table, manual ZIP layout, blueprint pin.
"""

import json
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
README = (ROOT / "README.md").read_text()
COMPONENT = ROOT / "custom_components" / "seneye"


def _component_text():
    parts = []
    for path in sorted(COMPONENT.rglob("*")):
        if path.suffix in (".py", ".js", ".json", ".yaml"):
            if "__pycache__" in path.parts:
                continue
            parts.append(path.read_text(errors="replace"))
    return "\n".join(parts)


class ReadmeClaimsTest(unittest.TestCase):
    def test_credential_storage_truth(self):
        # v0.5.12 trim: no settings backup/restore system.
        # The login lives in the config entry, and the old
        # backup copy is deleted on first setup.
        self.assertIn("Where your login is stored", README)
        self.assertIn(".storage/seneye.settings_backup", README)
        self.assertIn("deletes that", README)
        self.assertIn("no separate settings backup", README)
        self.assertNotIn("Settings backup and restore", README)
        self.assertNotIn("seneye.clear_settings_backup", README)
        self.assertNotIn(
            "Removing the integration entry does not delete",
            README,
        )
        component = _component_text()
        self.assertNotIn("clear_settings_backup", component)
        self.assertNotIn("Restore saved settings", component)


    def test_one_request_claim_corrected(self):
        self.assertNotIn("one request covers every tank", README)
        self.assertNotIn("one request covers all tanks", README)
        self.assertIn("merged field-by-field", README)
        self.assertIn("usually", README)

    def test_history_claim_precise(self):
        self.assertNotIn("no past colour history", README)
        self.assertNotIn(
            "Seneye's API only sends current readings.\n-", README
        )
        self.assertIn("does not import it", README)
        self.assertIn("discards", README)
        self.assertIn("other\n  widgets", README)

    def test_spectrum_curve_labelled_not_measured(self):
        self.assertIn("PAR vs Lux, honestly", README)
        self.assertIn("µmol/s·m²", README)
        self.assertIn("human eye sensitivity", README)
        # Curve through the three reported points, blue
        # green red, honestly not a measured spectrum.
        self.assertIn("curve through", README)
        self.assertIn("blue, green, red", README)
        self.assertIn(
            "not a measured wavelength spectrum", README)
        self.assertNotIn("reference overlay", README)
        self.assertNotIn("spectrum bars", README)
        self.assertIn("entity id still", README)
        self.assertIn("`spectrum_curve`", README)
        # Component wording carries the same honest caption.
        self.assertIn(
            "not a measured wavelength spectrum",
            _component_text())

    def test_entity_table_complete_with_units(self):
        for row in (
            "| Temperature | °C or °F",
            "| Light | % — Home/Pond only",
            "| Lux | lx",
            "| PAR | µmol/s·m²",
            "| Kelvin | K",
            "Maintenance active",
            "Any other reading Seneye reports",
        ):
            self.assertIn(row, README)

    def test_maintenance_duration_unproven(self):
        self.assertIn("unproven", README)
        self.assertNotIn("alerts suppressed for 3 hours", README)
        self.assertNotIn("3 hours or until", README)
        self.assertNotIn(
            "alerts suppressed for 3 hours", _component_text()
        )

    def test_manual_zip_layout(self):
        self.assertIn("seneye.zip", README)
        self.assertIn("no `seneye` folder inside it", README)
        self.assertIn(
            "config/custom_components/seneye/manifest.json", README
        )

    def test_blueprint_import_pinned_to_release(self):
        manifest = json.loads(
            (COMPONENT / "manifest.json").read_text()
        )
        version = manifest["version"]
        self.assertIn(f"seneye/v{version}/blueprints", README)
        self.assertIn(f"seneye%2Fv{version}%2Fblueprints", README)
        self.assertNotIn("seneye/main/blueprints", README)
        self.assertNotIn("seneye%2Fmain%2Fblueprints", README)
        self.assertIn("same release as your installed", README)

    def test_no_stale_version_framing_or_duplicate_status(self):
        self.assertNotIn("v0.5.4 custom cards", README)
        self.assertNotIn("cards are new in v0.5.0", README)
        self.assertEqual(
            README.count("confirmed readings, the"), 1
        )

    def test_strings_have_no_backup_or_trigger_keys(self):
        strings = json.loads((COMPONENT / "strings.json").read_text())
        en = json.loads(
            (COMPONENT / "translations" / "en.json").read_text()
        )
        self.assertEqual(strings, en)
        self.assertNotIn("services", strings)
        self.assertNotIn("device_automation", strings)
        steps = strings["config"]["step"]
        self.assertNotIn("restore", steps)
        self.assertNotIn("restore_menu", steps)
        self.assertNotIn(
            "restore_mismatch", strings["config"]["error"]
        )
        # Setup text makes no backup claim.
        user = steps["user"]["description"]
        self.assertNotIn("backup", user.lower())
        reconfigure = steps["reconfigure"]["description"]
        self.assertNotIn("backup", reconfigure.lower())


class ReauditGroupCReadmeTest(unittest.TestCase):
    """README nits pinned to code truth (simulated)."""

    def test_range_lines_no_water_pick(self):
        self.assertNotIn("water graphs only", README)
        # Lines cover water and light; warning lines named.
        self.assertIn("water and light graphs", README)
        self.assertIn("NH3 warning", README)

    def test_unconfirmed_banner_is_note_not_warning(self):
        self.assertIn("limits unconfirmed", README)
        self.assertNotIn(
            "no warning\nbanner or alert strip", README
        )

    def test_nh3_axis_floor_wording(self):
        self.assertIn("0.01 floor", README)
        self.assertIn("max\n  tweaked to 0", README)
        self.assertNotIn(
            "that is what creates the\nsettings", README
        )
        self.assertIn("unconfirmed suggestion", README)

    def test_zero_device_troubleshooting_and_429(self):
        self.assertNotIn(
            '"That account has no Seneye devices"', README
        )
        self.assertIn("no \"no devices\" setup error", README)
        self.assertIn("HTTP 429/5xx", README)
        self.assertIn("never falls back", README)

    def test_slide_code_serial_and_par_upgrade(self):
        self.assertNotIn("code is not stored", README)
        self.assertIn("reports it back as the slide serial", README)
        self.assertNotIn("(or light upgrade) only", README)
        self.assertIn("light upgrade on a Home/Pond is unproven", README)

    def test_warnings_blueprint_and_triggers_gone(self):
        # v0.5.12 trim: safety blueprint only, no device
        # triggers section.
        self.assertNotIn("seneye_warnings.yaml", README)
        self.assertNotIn("Extra warnings blueprint", README)
        self.assertNotIn("### Device triggers", README)
        self.assertIn("seneye_safety.yaml", README)


if __name__ == "__main__":
    unittest.main()
