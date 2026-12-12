# Seneye

Home Assistant integration for Seneye aquarium and pond monitors
(Home, Pond, Reef). It reads your readings from the Seneye cloud
through Seneye's documented API — one request covers every tank on
the account. No YAML, no Node-RED, no copying templates.

> Not affiliated with Seneye. This is a community integration.
> Seneye readings are for monitoring and trends, not lab measurement.

## What you get

One device per tank, with the readings your model reports:

| Entity | Notes |
|---|---|
| Temperature | °C |
| pH | Needs an active slide |
| Ammonia (NH3) | mg/L, needs an active slide |
| Ammonium (NH4) | mg/L, calculated by Seneye |
| Oxygen (O2) | mg/L, calculated by Seneye |
| Light | % |
| Lux / PAR / Kelvin | Reef (or light upgrade) models |
| Status | Connected / Disconnected, with slide and status attributes |
| Slide expires / Slide serial / Last reading | Diagnostic |
| Disconnected / Out of water / Wrong slide / Slide expired | Problem sensors — on means attention needed |

Reading sensors carry `trend`, `avg`, `status`, `critical_in`, and
`advises` attributes where Seneye provides them — everything the
community YAML package exposed, plus NH4, O2, lux, PAR, Kelvin,
proper problem sensors, and multiple tanks without duplicating YAML.

Good to know:

- **Readings update every 30 minutes** on the device. Polling faster
  does not make fresher data. Default poll is 5 minutes (adjustable
  1–30 in the integration options); one request covers all tanks.
- **pH and NH3 need an active slide.** Slides last about 30 days.
  When a slide expires or the wrong slide is fitted, pH and NH3 go
  *unavailable* instead of showing numbers you should not trust, and
  the Slide expired / Wrong slide problem sensor turns on.
- If a monitor disconnects, its readings go unavailable and the
  Disconnected problem sensor turns on. Nothing ever shows a fake
  value.
- A tank added to your Seneye account appears automatically on the
  next poll.

## Requirements

- A Seneye account (seneye.me) with at least one monitor.
- The monitor must already be uploading: through a Seneye Web Server
  (wired or WiFi) or the Seneye app on a computer. If you can
  see readings on seneye.me, you are ready.
- An active slide for pH and NH3 readings.

## Installation

### Marketplace (custom repository)

1. In Home Assistant, open **Settings → Marketplace**, then the
   three-dot menu → **Custom repositories**.
   (On Home Assistant older than 2026.11 this is HACS.)
2. Add this repository's URL, category **Integration**.
3. Install **Seneye**, then restart Home Assistant.

### Manual

Copy `custom_components/seneye/` into your Home Assistant
`config/custom_components/` folder and restart Home Assistant.

## Setup

1. **Settings → Devices & services → Add integration → Seneye**.
2. Enter your Seneye account email and password (the same login as
   seneye.me).
3. Done. Every tank on the account appears as its own device.

If you change your Seneye password, Home Assistant will ask you to
re-enter it — no need to delete and re-add the integration.

## Coming from the YAML package?

Everything the YAML exposed is here, with the same Status wording
(Connected/Disconnected) and the same attributes. Mapping:

| YAML sensor | Seneye |
|---|---|
| Status (+ attributes) | Status sensor (+ same attributes) |
| Temperature / NH3 / pH / Light (+ attributes) | Same-named sensors (+ same attributes) |
| NH4 / O2 (bash version) | Ammonium (NH4) / Oxygen (O2) sensors |
| Slide serial / expires, last experiment | Diagnostic sensors |

Delete the YAML REST sensors once this is working. Running both
means two pollers against a rate-limited API.

## Something wrong? Get debug logs in 1 minute

1. **Settings → Devices & services → Seneye**
2. Three-dot menu → **Enable debug logging**
3. Wait a few minutes, or make the problem happen
4. Same menu → **Disable debug logging** — Home Assistant offers the
   log file for download
5. Same menu → **Download diagnostics**
6. Attach both files to a GitHub issue

Your password is never written to the log, and the diagnostics file
has your email and password removed. Check the log before posting
anyway, as with any log.

<details>
<summary>Manual logger setup (only if the integration will not start)</summary>

```yaml
logger:
  logs:
    custom_components.seneye: debug
```

</details>

## Troubleshooting

- **"Seneye rejected that email or password"** — use the seneye.me
  login, not a forum or app-store account.
- **"That account has no Seneye devices"** — the monitor is not on
  this account yet, or has never uploaded. Check seneye.me first.
- **Readings look old** — check Last reading. The device records
  every 30 minutes, and only while it is uploading (Web Server
  online, or Seneye app running).
- **pH/NH3 unavailable** — slide expired or wrong slide. Check the
  Slide expires sensor and the problem sensors.
- **Everything unavailable** — Seneye cloud or your internet is down.
  The integration backs off and recovers on its own.

## How it connects

`GET https://api.seneye.com/v1/devices` — Seneye's documented device
list, which includes current readings for every device. Login uses
HTTP basic auth, falling back to Seneye's older query-parameter login
only if basic auth is rejected. Credentials are stored in the config
entry only and never logged.

Local options (USB, LDE webhook) are not in this version; this is
cloud polling for monitors that already upload.
