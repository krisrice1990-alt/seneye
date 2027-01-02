"""v0.5.38: no async_create_task from non-loop threads."""

import asyncio
import json
import pathlib
import threading
import types
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PKG = ROOT / "custom_components" / "seneye"

import sys
sys.path.insert(0, str(ROOT / "tests"))
from test_ha_wiring import FakeEntry, FakeHass  # noqa: E402

from custom_components.seneye import const, dashboard as dashboard_mod  # noqa: E402


class ThreadTaskTests(unittest.TestCase):
    def test_version_bumped(self):
        manifest = json.loads((PKG / "manifest.json").read_text())
        self.assertEqual(manifest["version"], "0.5.57")
        self.assertEqual(const.VERSION, "0.5.57")
        self.assertIn(
            'SENEYE_CARD_VERSION = "0.5.57"',
            (PKG / "frontend" / "seneye-card.js").read_text(),
        )
        readme = (ROOT / "README.md").read_text()
        self.assertIn("Seneye cards v0.5.57", readme)
        self.assertIn("seneye/v0.5.57/blueprints", readme)

    def test_no_direct_async_create_task_outside_helper(self):
        for path in PKG.glob("*.py"):
            if path.name == "const.py":
                continue
            self.assertNotIn(
                "async_create_task", path.read_text(), path.name
            )

    def test_off_loop_creation_hops_to_loop(self):
        async def run():
            loop = asyncio.get_running_loop()
            created_in = []
            hass = types.SimpleNamespace(loop=loop)

            def create_task(coro):
                created_in.append(threading.current_thread())
                return asyncio.ensure_future(coro)

            hass.async_create_task = create_task
            done = asyncio.Event()
            got = []

            async def work():
                done.set()

            def from_thread():
                result = const.schedule_background_task(
                    hass, work, on_created=got.append
                )
                self.assertIsNone(result)  # deferred

            thread = threading.Thread(target=from_thread)
            thread.start()
            thread.join()
            await asyncio.wait_for(done.wait(), 2)
            self.assertEqual(created_in, [threading.main_thread()])
            self.assertEqual(len(got), 1)
            await got[0]

        asyncio.run(run())

    def test_entry_background_task_preferred_in_loop(self):
        async def run():
            calls = []
            hass = types.SimpleNamespace(
                loop=asyncio.get_running_loop()
            )
            hass.async_create_task = lambda coro: self.fail(
                "hass creator used despite entry background task"
            )

            def background(hass_arg, coro, name):
                calls.append((hass_arg is hass, name))
                return asyncio.ensure_future(coro)

            entry = types.SimpleNamespace(
                async_create_background_task=background
            )

            async def work():
                return 1

            task = const.schedule_background_task(
                hass, work, entry=entry, name="seneye test"
            )
            self.assertEqual(await task, 1)
            self.assertEqual(calls, [(True, "seneye test")])

        asyncio.run(run())

    def test_dashboard_sync_scheduled_from_thread(self):
        # No dashboard sync task is scheduled from anywhere: the
        # registry watch is @callback (loop) and generation is on
        # dashboard open only.
        source = (
            pathlib.Path(__file__).resolve().parent.parent
            / "custom_components" / "seneye" / "dashboard.py"
        ).read_text()
        self.assertIn("@callback", source)
        self.assertIn("def _on_registry_update", source)
        self.assertNotIn("async_schedule_dashboard_sync", source)
        self.assertNotIn("lovelace/dashboards/create", source)

