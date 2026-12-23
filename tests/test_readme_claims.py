"""Group 7 README/strings truth tests (grep-level, simulated).

These pin the claims the audit found false so they cannot
creep back: backup disclosure, one-request wording, history,
spectrum bars vs measured/weighting shapes, maintenance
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
    def test_backup_section_truth(self):
        self.assertIn("Settings backup and restore", README)
        self.assertIn(".storage/seneye.settings_backup", README)
        self.assertIn("email and password", README)
        self.assertIn(
            "Removing the integration entry does not delete",
            README,
        )
        self.assertIn("seneye.clear_settings_backup", README)
        self.assertIn("ALL accounts", README)
        self.assertIn("tweaked user-limit", README)
        # The false claim is gone everywhere.
        self.assertNotIn("config entry only", README)
        self.assertNotIn("config entry only", _component_text())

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

    def test_spectrum_bars_not_measured_or_weighted(self):
        self.assertIn("PAR vs Lux, honestly", README)
        self.assertIn("µmol/s·m²", README)
        self.assertIn("human eye sensitivity", README)
        self.assertIn(
            "No PAR/Lux weighting shape is ever drawn", README
        )
        self.assertIn("entity id still ends in", README)
        self.assertIn("`spectrum_curve`", README)
        # "curve" survives only inside the legacy entity id,
        # in README and in code/strings/comments alike.
        for text in (README, _component_text()):
            stripped = text.replace("spectrum_curve", "")
            self.assertNotIn("curve", stripped.lower())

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

    def test_clear_strings_plural_all_accounts(self):
        strings = json.loads((COMPONENT / "strings.json").read_text())
        en = json.loads(
            (COMPONENT / "translations" / "en.json").read_text()
        )
        self.assertEqual(strings, en)
        service = strings["services"]["clear_settings_backup"]
        self.assertIn("all accounts", service["name"])
        self.assertIn("ALL accounts", service["description"])
        menu = strings["config"]["step"]["restore_menu"]
        self.assertIn(
            "ALL accounts", menu["menu_options"]["clear_backup"]
        )
        self.assertIn("ALL accounts", menu["description"])
        # Setup itself discloses the backup.
        user = strings["config"]["step"]["user"]["description"]
        self.assertIn("restore backup", user)


if __name__ == "__main__":
    unittest.main()
