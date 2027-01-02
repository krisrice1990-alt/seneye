"""v0.5.59 (issue #2, 2027-01-02 01:58): "Arrow looks
unchanged" after v0.5.57. The heater arrow track lived on
the card element and first sighting was a fabricated up
arrow, so after the update/restart a stable temperature
showed the identical glyph indefinitely. The track now
persists (module memory + localStorage, keyed by probe
entity + unit), first sighting is neutral, and the
compared value is rounded to the displayed 0.1. A stale
previous-version extra-JS URL is also dropped on
re-register so a reload-only upgrade cannot shadow the
new card module.
"""

import json
import pathlib
import shutil
import subprocess
import unittest

R = pathlib.Path(__file__).resolve().parents[1]
JS = (R / "custom_components/seneye/frontend"
      / "seneye-card.js").read_text()
FRONTEND = (R / "custom_components/seneye/frontend.py").read_text()

HARNESS = r"""
const fs = require("fs");
const src = fs.readFileSync(process.argv[1], "utf8");
const start = src.indexOf("const SENEYE_HEATER_ARROW_MEMORY");
const end = src.indexOf("\nconst KNOWN_ENTITY_KEYS", start);
if (start < 0 || end < 0) { console.error("not found"); process.exit(2); }
const code = src.slice(start, end);
const store = {};
globalThis.localStorage = {
  getItem: (k) => (k in store ? store[k] : null),
  setItem: (k, v) => { store[k] = String(v); },
};
// First load: first sighting neutral, stable stays neutral,
// fall down, stable stays down, rise up, sub-0.05 jitter
// does not flip, a different unit starts neutral.
let fn = new Function(code + "\n; return seneyeHeaterTempArrow;")();
const out = [];
out.push(fn(27.5, "sensor.probe", "°C"));
out.push(fn(27.5, "sensor.probe", "°C"));
out.push(fn(27.4, "sensor.probe", "°C"));
out.push(fn(27.4, "sensor.probe", "°C"));
out.push(fn(27.44, "sensor.probe", "°C"));
out.push(fn(27.6, "sensor.probe", "°C"));
out.push(fn(81.7, "sensor.probe", "°F"));
// Reload: fresh module memory, same localStorage. Same
// temperature keeps the stored direction; a fall from the
// stored value flips down at once.
fn = new Function(code + "\n; return seneyeHeaterTempArrow;")();
out.push(fn(27.6, "sensor.probe", "°C"));
out.push(fn(27.5, "sensor.probe", "°C"));
// Storage throwing must not break the arrow.
globalThis.localStorage = {
  getItem: () => { throw new Error("denied"); },
  setItem: () => { throw new Error("denied"); },
};
fn = new Function(code + "\n; return seneyeHeaterTempArrow;")();
out.push(fn(20.0, "sensor.other", "°C"));
out.push(fn(20.1, "sensor.other", "°C"));
console.log(JSON.stringify(out));
"""


class ArrowPersistTests(unittest.TestCase):
    def test_version(self):
        self.assertIn(
            '"version": "0.5.59"',
            (R / "custom_components/seneye/manifest.json")
            .read_text())
        self.assertIn('SENEYE_CARD_VERSION = "0.5.59"', JS)

    def test_no_fabricated_up(self):
        self.assertNotIn('{ value: null, arrow: "▲" }', JS)
        self.assertIn("seneyeHeaterTempArrow", JS)
        self.assertIn("localStorage", JS)
        self.assertIn("data-heater-arrow", JS)

    @unittest.skipUnless(shutil.which("node"),
                         "node not available")
    def test_arrow_sequence(self):
        card = str(R / "custom_components/seneye/frontend"
                   / "seneye-card.js")
        result = subprocess.run(
            ["node", "-e", HARNESS, card],
            capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            json.loads(result.stdout),
            ["–", "–", "▼", "▼", "▼", "▲", "–",
             "▲", "▼", "–", "▲"])


class ExtraJsStaleTests(unittest.TestCase):
    def test_previous_extra_js_removed(self):
        self.assertIn("remove_extra_js_url", FRONTEND)
        self.assertIn("_EXTRA_JS_KEY", FRONTEND)


if __name__ == "__main__":
    unittest.main()


class MaintenanceVariantTests(unittest.TestCase):
    """All eight v0.5.57 variants 403'd on the reporter's
    account while polling worked; v0.5.59 adds app-style
    headers and an MD5-password token, unproven until a
    reporter account answers one."""

    def _client(self, answers):
        import asyncio  # noqa: F401  (used by callers)
        from _load import load
        api = load("api")

        class _Content:
            def __init__(self, body):
                self._body = body

            async def iter_chunked(self, size):
                yield self._body

        class _Response:
            def __init__(self, status, payload):
                self.status = status
                body = (b"" if payload is None else
                        json.dumps(payload).encode())
                self.content = _Content(body)
                self.headers = {"Content-Length": str(len(body))}

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

        class _Session:
            def __init__(self, answers):
                self.answers = list(answers)
                self.requests = []

            def request(self, method, url, headers=None,
                        data=None, params=None, **kwargs):
                self.requests.append(
                    {"method": method, "url": url,
                     "headers": headers or {},
                     "params": params})
                status, payload = self.answers.pop(0)
                return _Response(status, payload)

        session = _Session(answers)
        return session, api.SeneyeClient(
            session, "a@b.example", "hunter2")

    def test_appsen_app_headers_second(self):
        import asyncio
        session, client = self._client(
            [(403, None), (403, None), (200, {"a": True})])
        result = asyncio.run(
            client.async_toggle_maintenance("555"))
        self.assertTrue(result.active)
        self.assertEqual(client.last_write_auth, "appsen-app")
        headers = session.requests[2]["headers"]
        self.assertIn("App 2.1.2", headers["User-Agent"])
        self.assertEqual(headers["X-Requested-With"],
                         "com.seneye.live")

    def test_appsen_md5_token(self):
        import asyncio
        import base64
        import hashlib
        session, client = self._client(
            [(403, None)] * 5 + [(200, {"a": True})])
        result = asyncio.run(
            client.async_toggle_maintenance("555"))
        self.assertTrue(result.active)
        self.assertEqual(client.last_write_auth, "appsen-md5")
        expected = base64.b64encode(
            b"a@b.example:" +
            hashlib.md5(b"hunter2").hexdigest().encode()
        ).decode()
        self.assertEqual(
            session.requests[5]["headers"]["Authorization"],
            f"appsen {expected}")
