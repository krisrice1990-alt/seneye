"""v0.5.35 device/entity registry deprecation warning fix."""

import pathlib
import types
import unittest

from _load import load

const = load("const")

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "custom_components" / "seneye"


class _NewContainer:
    """HA 2026.12 container: iteration yields entries,
    mapping access warns (modelled as raising)."""

    def __init__(self, entries):
        self._entries = entries

    def __iter__(self):
        return iter(self._entries)

    def values(self):
        raise AssertionError("deprecated .values() used")

    def get(self, key, default=None):
        raise AssertionError("deprecated .get() used")

    def __getitem__(self, key):
        raise AssertionError("deprecated [id] lookup used")


class RegistryDeprecationTests(unittest.TestCase):
    _all = object()

    def test_iter_new_container_no_mapping_access(self):
        a, b = object(), object()
        self.assertEqual(
            const.iter_registry_entries(_NewContainer([a, b])),
            [a, b],
        )

    def test_iter_legacy_dict_resolves_keys(self):
        a = object()
        self.assertEqual(
            const.iter_registry_entries({"dev-1": a}), [a]
        )
        self.assertEqual(const.iter_registry_entries(None), [])

    def test_device_entries_scoped_when_helper_present(self):
        calls = []
        dr = types.SimpleNamespace(
            async_entries_for_config_entry=(
                lambda registry, entry_id: (
                    calls.append(entry_id) or ["scoped"]
                )
            )
        )
        registry = types.SimpleNamespace(
            devices=_NewContainer([self._all])
        )
        self.assertEqual(
            const.device_registry_entries(dr, registry, "e1"),
            ["scoped"],
        )
        self.assertEqual(calls, ["e1"])
        # Unscoped cross-entry scan iterates, no mapping use.
        self.assertEqual(
            const.device_registry_entries(dr, registry),
            [self._all],
        )

    def test_entity_entries_scoped_and_unscoped(self):
        er = types.SimpleNamespace(
            async_entries_for_config_entry=(
                lambda registry, entry_id: ["scoped"]
            )
        )
        registry = types.SimpleNamespace(
            entities=_NewContainer([self._all])
        )
        self.assertEqual(
            const.entity_registry_entries(er, registry, "e1"),
            ["scoped"],
        )
        self.assertEqual(
            const.entity_registry_entries(er, registry),
            [self._all],
        )
        # Older HA without the scoped helper falls back.
        self.assertEqual(
            const.entity_registry_entries(
                types.SimpleNamespace(), registry, "e1"
            ),
            [self._all],
        )

    def test_no_deprecated_registry_access_in_source(self):
        banned = (
            ".devices.values()", ".entities.values()",
            ".devices.get(", ".entities.get(",
            '"async_get_device"', "async_get_device(",
            "via_device", "primary_config_entry",
            "config_entries_subentries",
            "add_config_entry_id", "remove_config_entry_id",
        )
        for path in SRC.glob("*.py"):
            text = path.read_text()
            for needle in banned:
                self.assertNotIn(
                    needle, text, f"{path.name}: {needle}"
                )

    def test_scoped_lookup_used_for_device_sync(self):
        text = (SRC / "entity.py").read_text()
        self.assertIn("async_get_device_by_identifier", text)
        coord = (SRC / "coordinator.py").read_text()
        self.assertIn("device_registry_entries(", coord)

    def test_version_pins(self):
        self.assertEqual(const.VERSION, "0.5.35")
        self.assertIn(
            '"version": "0.5.35"',
            (SRC / "manifest.json").read_text(),
        )
        self.assertIn(
            'SENEYE_CARD_VERSION = "0.5.35"',
            (SRC / "frontend" / "seneye-card.js").read_text(),
        )
        readme = (ROOT / "README.md").read_text()
        self.assertIn("Seneye cards v0.5.35", readme)
        self.assertIn("seneye/v0.5.35/blueprints", readme)


if __name__ == "__main__":
    unittest.main()
