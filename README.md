<img src="custom_components/seneye/brand/logo.png" alt="Seneye" width="520">

# Seneye

<!-- ha-marketplace:exclude-start -->
[![Open your Home Assistant instance and open a repository in the Marketplace.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=krisrice1990-alt&repository=seneye&category=integration)
[![Downloads](https://img.shields.io/github/downloads/krisrice1990-alt/seneye/latest/total.svg?label=downloads&cacheSeconds=300)](https://github.com/krisrice1990-alt/seneye/releases/latest)
[![Support](https://img.shields.io/badge/support-PayPal-00457C?logo=paypal&logoColor=white)](https://paypal.me/ricearoni420)
<!-- ha-marketplace:exclude-end -->

Home Assistant integration for Seneye aquarium and pond monitors
(Home, Pond, Reef). It reads your readings from the Seneye cloud
through Seneye's API. The main device-list request usually
covers every tank on the account in one request; when that
answer is missing fields, other Seneye routes are fetched and
merged field-by-field (see "How it connects"), so a poll is
usually — not always — one request. No YAML, no Node-RED, no
copying templates.

> Not affiliated with Seneye. This is a community integration.
> Seneye readings are for monitoring and trends, not lab measurement.

## Status: partly proven, more testing welcome

A tester has confirmed readings, the automatic dashboard, the
graph range lines and the light spectrum working on a
real Reef tank (Home Assistant 2026.12.3). The separate Lux
spectrum, safety blueprints, device triggers and the custom
cards (including the rings/gauges look) have not been
confirmed on real hardware yet, and neither have the
Maintenance switch and Activate slide controls, or the
settings-backup restore described below.

If you own a Seneye, testing is needed and **logs are welcome**:
install it, check the readings against seneye.me, and report what
you find in a
[GitHub issue](https://github.com/krisrice1990-alt/seneye/issues).
Debug logs and the diagnostics download (steps below) help most.
Your password is never written to the log and diagnostics have
your email, password, tank names, and slide serials removed.
Check any log before posting it anyway.

## What it does not support

- **No direct USB or local connection to the monitor.** The monitor
  must already be uploading to Seneye through a Seneye Web Server
  or the Seneye app. This integration reads Seneye's cloud API.
- **The Web Server itself is not a separate device** in Home
  Assistant, and its settings cannot be changed here.
- **No account sign-up or sign-off.** Use seneye.me for your
  account.
- **No QR-code scanning for slides.** Type the code from the slide
  packet into the Activate slide text entity instead.
- **No alert or email/SMS settings.** The Maintenance switch is
  the only alert control. Everything else stays on seneye.me.
- **Unknown device types are unproven.** Any other Seneye device
  on the account appears with the readings it reports, exactly as
  reported. Its model name shows the plain reported type, and a
  reading this integration does not know gets a plain sensor with
  no unit. Nothing is invented for a device or reading Seneye
  has not named.

**Logs are welcome, and needed.** If your device or a reading is
missing or wrong, or anything does not work, please open a
[GitHub issue](https://github.com/krisrice1990-alt/seneye/issues)
and attach the debug log and diagnostics download (steps under
"Something wrong, or testing it?" below). Say which Seneye model
you have and what seneye.me shows compared to Home Assistant.
That is how missing devices and readings get found and fixed.
Never post your password or a slide code.

## What you get

One device per tank, with the readings your model reports:

| Entity | Notes |
|---|---|
| Temperature | °C or °F (options; Seneye reports °C) |
| pH | pH units; needs an active slide |
| Ammonia (NH3) | ppm or mg/L (options, same number), needs an active slide |
| Ammonium (NH4) | ppb or ppm (options; Seneye sends ppb, ppm = ppb ÷ 1000), calculated by Seneye |
| Oxygen (O2) | ppm or mg/L (options, same number), calculated by Seneye |
| Light | % — Home/Pond only; a Reef has no Light reading |
| Lux | lx (lux) — only when the tank reports it |
| PAR | µmol/s·m² — Reef only; a Home/Pond has no PAR here (a light upgrade on a Home/Pond is unproven and not shown as PAR) |
| Kelvin | K (colour temperature) — only when the tank reports it |
| PAR light red / green / blue, or Lux light red / green / blue | Spectrum %, from seneye.me, named for the widget that supplied it (neutral "Light red/green/blue" while no current point); see Light spectrum below |
| PAR spectrum / Lux spectrum | B/G/R curve picture (image entity), from seneye.me, titled by its source widget; neutral "Light spectrum" while no current point |
| Lux light red / green / blue + Lux spectrum | Separate Lux-widget spectrum % and curve, only when seneye.me exposes both PAR and Lux widgets for the tank |
| Status | Connected / Disconnected / unknown when Seneye does not report it, with slide and status attributes |
| Slide expires / Slide serial / Last reading | Diagnostic; unknown when Seneye does not report them |
| Slide days left | Diagnostic; whole days rounded up, with exact days and source in attributes; unknown when Seneye reports neither expiry nor days left |
| Maintenance active | Diagnostic binary sensor; unknown (never guessed off) when Seneye reports no maintenance state |
| Maintenance ends | Diagnostic; unknown when Seneye reports no maintenance state |
| Maintenance | Switch — turn maintenance mode on/off; state shows unknown until Seneye reports it or the switch is used (duration below) |
| Activate slide | Text — type the code from a new slide packet to activate it on that tank |
| Disconnected / Out of water / Wrong slide / Slide expired / Stale readings | Problem binary sensors — on means attention needed, unknown means Seneye did not report it |
| Temperature / pH user limit min/max, Ammonia (NH3) user limit max, Oxygen (O2) user limit min | Hidden diagnostic line sensors for the graphs — your set limits, not measurements (no statistics/history points are faked for them); labelled *(unconfirmed)* until you confirm a preset in Safety ranges, and unavailable with the tank/poll like the reading |
| Temperature / pH user limit min/max setting, Ammonia (NH3) user limit max setting, Oxygen (O2) user limit min setting | Number settings on the device page (Configuration) — tweak your limits here; same unconfirmed labelling and availability |
| Any other reading Seneye reports | Plain sensor named from the reported key, no unit invented for it; it also gets a dashboard graph/tile and a card tile (generic readings show by default and hide when every Dashboard card is unticked) |

Reading sensors carry `last_experiment`, `reading_age_minutes`, and
`stale` attributes (unknown when Seneye does not report the experiment
time), plus `trend`, `avg`, `status`, `critical_in`, and
`advises` attributes where Seneye provides them — everything the
community YAML package exposed, plus NH4, O2, lux, PAR, Kelvin,
proper problem sensors, and multiple tanks without duplicating YAML.

Good to know:

- **Readings update every 30 minutes** on the device. Polling faster
  does not make fresher data. Default poll is 5 minutes (adjustable
  3–30 in the integration options). The main device list usually
  covers all tanks in one request; missing fields are filled from
  other Seneye routes and merged, with cooldowns so a route that
  does not help is not hammered.
- **Units are in the integration options.** NH3 and O2:
  ppm (default, same as seneye.me) or mg/L, same number either
  way. NH4: ppb (default — that is what Seneye sends) or ppm
  (ppb ÷ 1000, so NH4 reads 1:1 with NH3). NH4 rounding is also
  in the options: decimal places in ppb (default 2, so 52.12 ppb;
  ppm mode adds three places, 0.05212 ppm). That rounding is
  display only: the sensor state and history keep Seneye's
  exact reported number. NH3/O2 ppm and mg/L are
  approximately 1:1 in water, not exactly equal — only the
  label changes, the number is Seneye's.
  Temperature: °C (default) or °F. pH, light %, lux, PAR and
  Kelvin only come in one unit. If option names show as raw keys
  (like `nh4_unit`) after an update, restart Home Assistant once
  so it reloads the new labels.
- **pH and NH3 need an active slide.** Slide life is shown
  from Seneye's reported days left / expiry date; the bar,
  ring and countdown dial scale assumes a 30-day slide life
  (labelled as assumed — Seneye does not report a start
  date to derive the real total from).
  When a slide expires or the wrong slide is fitted, pH and NH3 go
  *unavailable* instead of showing numbers you should not trust, and
  the Slide expired / Wrong slide problem sensor turns on. The same
  applies when the last slide experiment is more than two hours old.
  Temperature, light and the other non-slide readings keep showing
  the values from the latest successful poll even then; their
  `last_experiment` / `reading_age_minutes`
  attributes show how old the slide experiment is.
- If a monitor is known to be disconnected or out of water, readings
  go unavailable and the matching problem sensor turns on, so an old
  payload never looks live. Nothing ever shows a fake value.
- A tank added to your Seneye account appears automatically on the
  next poll. Any other Seneye device on the account appears too,
  with whatever readings it reports.
- **New slide:** put the slide in the monitor, then type the code
  from the slide packet into that tank's **Activate slide** text
  entity and set it. Allow a few minutes for the device to
  synchronise, same as the Seneye app. The code is sent to Seneye
  once and is not stored as the Activate slide field's state;
  Seneye reports it back as the slide serial, which the
  **Slide serial** sensor does show and record.
- **Standard entities exist from the start.** Each model's
  normal set (Reef: PAR/Lux/Kelvin, no Light; Home/Pond:
  Light, no PAR, Lux-only spectrum) is created up front.
  Anything Seneye has not reported yet is visible and
  enabled, unavailable/unknown — never a fake value — and
  starts reporting when it appears. (Earlier versions
  created some entities hidden until data appeared, which
  left them hidden behind an untoggled switch; on setup
  those are unhidden again, unless you hid them yourself.
  The user-limit line sensors stay hidden on purpose:
  they are graph helpers.)
- **No PUR sensor is invented.** Seneye's PC app and Web
  Server calculate PUR % live, but no cloud payload or
  seneye.me widget this integration reads has been seen
  carrying it, so there is nothing honest to show. If a
  payload ever reports PUR, it appears as "PUR (estimated
  by Seneye)" in %. The spectrum graph is a curve through
  Seneye's three reported blue/green/red percentages, in
  that order, each point at exactly its reported % — the
  curve only connects those three reported points and is
  not a measured wavelength spectrum.
- **Kelvin 0 means darkness**, not a real 0 K: it shows
  unknown, with the reason in attributes.
- **Zero tanks / last tank removed:** a login-proven account
  with no tanks yet is accepted and keeps retrying until a
  tank appears (a wrong password still fails as a login
  error, never as "no tanks"). If the last tank is removed,
  entities go unavailable rather than being deleted on a
  possible glitch. A tank missing from the account is
  never deleted automatically: its entities stay
  unavailable (a warning is logged after two missing
  polls), and you can delete its device yourself in
  Home Assistant once the tank really is gone.
- **Entity ids:** normal tanks keep their existing entity
  and device ids. Only a tank whose entry/device id itself
  falls outside the old joined id's safe charset (letters,
  digits and hyphens — an underscore, colon or similar made
  the old joined id ambiguous between tanks, or able to
  collide with the new form) moves to a length-prefixed id
  form. Where an orphaned entity for the same tank can be
  matched unambiguously (same tank, same reading, no live
  entity already using the current id), it is adopted onto
  the current id keeping its entity id and history;
  ambiguous orphans are left alone rather than risk
  attaching one tank's history to another.
- **Writes are verified, not assumed.** Maintenance and
  slide activation refresh and check Seneye's real state
  afterwards; if Seneye accepts but the follow-up poll
  cannot confirm it, that is said plainly instead of fake
  success. Maintenance is a server-side toggle with no
  set-to-value call, so if the refresh before a change
  fails, nothing is toggled blind (Seneye may already be
  in the state you asked for) and the change is reported
  unverified; a toggle that may have landed without
  reporting its state is checked by a recovery refresh,
  or shown unknown until the next poll proves it. The Activate slide code field is a password
  field and keeps no state of its own; the code comes back
  from Seneye as the slide serial shown by that sensor.
- **Bad option picks error** instead of silently saving a
  default. A submitted form missing a required field keeps
  your stored pick for that field instead of resetting it
  to the default (Safety ranges excepted: a missing preset
  there errors, so nothing confirms itself by accident).
  Dashboard-only option changes rebuild the dashboard
  without reloading the whole entry.
- **Maintenance:** the **Maintenance** switch works like the app
  and seneye.me — on suppresses Seneye email/SMS alerts until
  you turn it off or Seneye's maintenance window ends. The
  app/dashboard wording suggests about 3 hours; that duration
  is **unproven** here (not confirmed on real hardware), so
  trust the **Maintenance ends** sensor when Seneye reports an
  end time, not a fixed 3 hours.

## Requirements

- Home Assistant **2024.11.0 or newer**.
- A Seneye account (seneye.me) with at least one monitor.
- The monitor must already be uploading: through a Seneye Web Server
  (wired or WiFi) or the Seneye app on a computer. If you can
  see readings on seneye.me, you are ready.
- An active slide for pH and NH3 readings.

<!-- ha-marketplace:exclude-start -->
## Installation

### Marketplace (custom repository)

1. In Home Assistant, open **Settings → Marketplace**, then the
   three-dot menu → **Custom repositories**.
2. Add `https://github.com/krisrice1990-alt/seneye`, category
   **Integration**.
3. Install **Seneye**, then restart Home Assistant.
4. Go to **Settings → Devices & services → Add integration →
   Seneye**.

### Manual

From a release ZIP (`seneye.zip` on the
[releases page](https://github.com/krisrice1990-alt/seneye/releases)):
the ZIP's contents are the integration files themselves
(`manifest.json`, `sensor.py`, … at the top of the ZIP — there
is no `seneye` folder inside it).

1. In your Home Assistant config folder, create
   `custom_components/seneye` if it does not exist yet — that
   is normal on a fresh install.
2. Unzip `seneye.zip` **into** `config/custom_components/seneye/`,
   so this exact file exists:
   `config/custom_components/seneye/manifest.json`.
3. Do not unzip it into `custom_components/` itself (loose
   files there will not load), and do not nest it
   (`custom_components/seneye/seneye/...`).

From a source checkout instead: copy the whole `seneye` folder
from the repository's `custom_components/` into your config's
`custom_components/`, reaching the same
`config/custom_components/seneye/manifest.json`.

Then restart Home Assistant and add the integration as above.
<!-- ha-marketplace:exclude-end -->

## Setup

1. **Settings → Devices & services → Add integration → Seneye**.
2. Enter your Seneye account email and password (the same login as
   seneye.me).
3. Done. Every tank on the account appears as its own device.

If you change your Seneye password, Home Assistant will ask you to
re-enter it — no need to delete and re-add the integration. To
change the account email, use **Reconfigure** on the integration;
your devices and entities stay the same. New and reconfigured
account entries are labelled with a partly masked email so multiple
accounts can be told apart.

### Settings backup and restore (read this)

While an entry is set up, the integration saves a **settings
backup snapshot** in Home Assistant storage
(`.storage/seneye.settings_backup` in your config folder), one
snapshot per account. Each snapshot holds that account's
**email and password**, every option (dashboard, card look,
readings, graphs, safety ranges), your **tweaked user-limit
values**, the entry title and its identity. It is refreshed on
every setup, every options save (dashboard-only picks
included), and whenever you tweak a user limit.

**Removing the integration entry does not delete the backup.**
That is deliberate: add Seneye again and the setup offers
**Restore saved settings**, reconnecting with the saved login
and bringing the options and tweaks back with no password to
retype. It also means the password stays in Home Assistant
storage after removal until you clear it — the same trust
level as the config entry itself, and as a Home Assistant
backup of your config folder.

To delete backups, either:

- run the **`seneye.clear_settings_backup`** service
  (**Settings → Developer tools → Actions**), or
- start adding Seneye and pick **Delete saved settings for
  ALL accounts**.

Both delete the snapshots for **all accounts**, not just one —
there is no per-account clear. Run it after removing entries;
while an entry is still set up, its snapshot is saved again on
the next setup, options save, or user-limit tweak. Changing an entry's email in **Reconfigure**
deletes the old account's snapshot automatically, and setup
then saves a fresh one under the new email. Diagnostics never
include snapshot contents (only how many accounts are saved
and whether this one is), and the password is never logged.

## Dashboard

You do not have to build anything in Home Assistant. The
integration makes a **Seneye** dashboard and puts it in your
sidebar by itself, with your tanks and readings already in it.

Pick the layout in **Settings → Devices & services → Seneye →
Configure → Dashboard**:

- **Full card** (default) — the Seneye card (below), everything
  in one card, with the built-in 24-hour history graphs under
  it. One tab per tank.
- **Card set** — the separate Seneye readings, light, status
  and graph cards stacked, history graphs under them.
- **Seneye style** — stacked full-width graphs, one per
  reading, last 24 hours, like seneye.me, with status and problem
  sensors at the top. One tab per tank.
- **HA built-in compact** — big tiles with the current values,
  phone friendly, plus status and a temperature graph, using
  Home Assistant's own cards.
- **HA built-in grouped** — a water view (temperature, pH, NH3,
  NH4, O2) and a light view (light, lux, PAR, Kelvin), each with
  24-hour graphs and 7-day trend graphs, Home Assistant's own
  cards.
- **None** — no dashboard. Picking this removes the generated one.

Nothing is removed: every form stays pickable, and the compact
strip card is under **Configure → Card look → Card set**.
Full card / Card set here and Card set there are the same pick:
changing either updates the other, so neither silently
overrides the other. The compact strip shows no spectrum or
slide section.

Changing the pick rebuilds the dashboard in the new layout. A tank
added to your Seneye account gets its own tab automatically.

### Seneye cards

The cards are custom Lovelace cards shipped inside the
integration and loaded automatically — no resource to add by
hand. There are six, all sharing the same look settings:

- **Seneye card** — everything in one card: tank name and
  status, out-of-range alert strip, big reading tiles coloured
  green/red against your confirmed user limits, the light row
  (PAR/Lux/Kelvin), PAR and Lux spectrum curves drawn in-card,
  slide life, problem pills, and buttons for Maintenance and
  Activate slide (activate asks first).
- **Seneye readings card** — reading tiles only.
- **Seneye light card** — PAR/Lux/Kelvin/Light tiles with both
  spectrum curves.
- **Seneye status card** — status, slide life (days and expiry
  date; expired slides say by how many days), problem pills
  and the buttons. It never duplicates the out-of-range
  alert strip. In a generated card set with Status unticked
  but buttons on, this card stays as the buttons host only —
  no status, slide or problem section.
- **Seneye compact card** — one-line strip: name, status and
  the key readings, good for a wall tablet.
- **Seneye graph card** — 24-hour graph with a reading picker
  and user-limit lines.

Missing or unavailable readings, problems and slide data
show a placeholder with the real reason (entity not picked,
entity not found, unavailable, unknown) instead of silently
vanishing or looking like an all-clear: the status pill is
green only for an exact reported Connected with no known
disconnected/stale flag, an unavailable problem sensor is
shown as not checked, and a reading or user limit that
cannot be checked — or limits you have not confirmed yet —
is labelled not checked / unconfirmed, never in range.
The graph card keeps a picked-but-missing reading as its own
placeholder — it never substitutes a different reading.

**Tap a tile** for its 24-hour graph in the card, user-limit
lines included (grey while unconfirmed; the range-lines pick
below can hide the lines). The Dashboard form pick above and
**Configure → Card look → Card set** are the same pick —
**Full card**, **Card set** or **Compact strip card** — kept
in sync whichever place you change it.

Use them on your own dashboard too: add a card, pick any
**Seneye … card**, and open its editor. It starts with a
**Seneye device** picker — pick your tank and its entities
fill in (switching device replaces the entity picks and
tank name with that device's). The **Entities** section
below has a picker for exactly the entities that card kind
reads (the compact editor, for example, has no maintenance,
activate or feed pickers because the strip never renders
buttons). With
one Seneye device its entities are filled in for you — and
auto-fill keeps retrying as Home Assistant finishes loading,
so an editor opened early still picks up late devices and
entities. If you rename a Seneye entity in Home Assistant, a
card with a picked device re-resolves it from that device at
render time, so the card keeps showing your tank (a manual
entity pick that still exists always wins, and a cleared
picker stays cleared). The editor footer shows the card
version (**Seneye cards v0.5.11**) so a stale cached card file
is easy to spot. With
several tanks nothing is filled in until you pick the
device, so readings are never mixed up between tanks or
taken from another integration. No YAML needed; picks save
into the card config. Clearing a picker stays cleared —
auto-fill will not put it back, even after reopening the
editor; pick an entity again to undo that. Metrics your
model does not have are not offered: a Reef has PAR, Lux
and Kelvin and no Light reading; a Home or Pond has Light
and no PAR (Lux/Kelvin only when that tank reports them).
The card picker preview shows sample readings badged
**DEMO** — that is not your tank, and demo never alerts,
shows buttons, or graphs history. Pick your device in the
editor and demo turns off; do not save a card as demo. The
generated dashboard fills the entity map in for you. For the generated dashboard you do not
need the card editor at all: **every card option is also in
Settings → Devices & services → Seneye → Configure**, in
sections like Home Assistant's own settings — Dashboard, Card
look, Readings, Graphs and Safety ranges, with a colour
picker, dropdowns and toggles. Each card's visual editor
covers the same options for hand-made cards:

- **Entities** — picker for every entity the card reads,
  filled in from the Seneye device you pick (never from
  another tank or another integration).
- **Readings** — tick which tiles show and arrow them into
  order. Unticking every reading shows no tiles; it is never
  turned back into all readings.
- **Tile size** — small, medium (default) or large.
- **Look** — Tiles (default, unchanged), **Rings** (a coloured
  ring per reading: green inside your confirmed user limits,
  red outside, no orange warn zone, with Seneye's trend arrow
  ↗ ↘ ≈ where the sensor reports one; slide life becomes a
  ring on the assumed 30-day scale — red at 0/expired, yellow
  1–7 days, green 8+, the same scheme as the slide bar and
  the dashboard countdown dial) or **Gauges** (same colours,
  value in the middle of a gauge arc). Ring fill is position
  between your limit min/max (or fraction of a single limit),
  Light as percent of 100%, and no fill at all where there is
  no honest scale — NH4, lux, PAR and Kelvin draw in your
  accent colour with an empty ring, not an invented
  full-scale. Zero is an empty ring. Also in
  **Configure → Card look → Card look**. Tap a ring/gauge for
  its 24-hour graph, same as a tile. Compact strip and graph
  cards keep their own look.
  Rings/gauges design inspired by
  [Elwinmage's ha-reef-card](https://github.com/Elwinmage/ha-reef-card)
  (MIT licence), used with his permission — thank you. The
  code here is our own; his card also reads this integration
  directly if you want his full card set.
- **Preset** — None (default, no preset label), Reef,
  Freshwater or Pond: icon, label and accent colour. A tank
  is never labelled Reef unless you pick it.
- **Accent colour** — in Configure, pick **Use preset colour**
  (default; neutral teal with no preset) or **Custom colour**
  to override the preset. In the card editor, **Use preset
  colour** clears a custom accent back to the preset.
- **Theme** — Dark (default in Configure), Light, or Auto (your
  Home Assistant theme).
- **Tank photo URL** — photo header behind the tank name, on
  any Seneye card. In the generated dashboard it rides the
  first card of a set (never repeated), and the HA built-in
  forms show it as a picture card at the top of each tank.
- **Layout** — Full (default) or Compact (tiles and buttons, no
  spectrum curve or slide bar in the card; the spectrum
  picture/history below it follows Big spectrum).
- **Feed shortcut** — optional entity shown as a button on
  the full/status cards. Only button, switch, input_boolean,
  script or timer entities (press / toggle / toggle / start /
  start); any other domain from YAML is shown disabled with
  the reason, never toggled. A button whose entity is
  missing or unavailable is disabled with the reason, and a
  failed service call shows its error on the card.
- Alert strip, status section, buttons and in-card
  user-limit lines can each be turned off (each editor only
  offers the toggles its card actually renders). Turning the
  lines off hides the lines only; the alert strip and tile
  colours still judge.
- **Language** — English (default), Auto (your Home Assistant
  language), Spanish, French, German, Italian, Portuguese, Dutch,
  Polish, Japanese or Chinese for the card labels, English
  fallback. Integration settings stay English for now.

The integration registers the card JavaScript as a Lovelace
resource as well as serving it, and the card waits for Home
Assistant's frontend before registering itself. The card
editor starts with a **Seneye device** picker: pick your
device and its entities fill in (demo data turns off); every
entity can still be changed under it. Tiles is the default
look; Rings/Gauges are opt-in.

**Card shows Configuration error / "Custom element doesn't
exist"?** Update to v0.5.11 or newer, restart Home Assistant,
then hard-refresh the browser (Ctrl/Cmd+Shift+R; in the
companion app, clear the frontend cache or force-close and
reopen) so the old cached page is dropped. Check
**Settings → Dashboards → ⋮ → Resources** lists
`/seneye-card/seneye-card.js?v=0.5.11` as a JavaScript module
— the integration adds that exact resource automatically in
storage mode, re-checks it on every setup/reload (a resource
deleted by hand is added back), and removes any other
module/js resource whose URL ends in `seneye-card.js` beside
it — an old `/local/` copy, a legacy `js` type, an absolute
URL (an old copy loading first would bring back the old card
editor with no entity pickers; check the editor footer
version). Other resources are never touched. If your resources are in YAML
mode, add that URL by hand with type `module`. Still
broken? Pick Seneye style above as a fallback and report it
with logs.

### Dashboard settings

**Settings → Devices & services → Seneye → Configure** is
sectioned like Home Assistant's own settings. Pick a section;
each saves on its own and rebuilds the generated dashboard for
every tank. A dashboard you edited yourself is still never
touched.

| Section | Settings |
| --- | --- |
| **Dashboard** | Layout form, cards shown (status, spectrum, each reading), card order, header reading, extra cards: out-of-limits warning, gauges, slide countdown, 30-day trends, tank compare, big spectrum |
| **Card look** | Card set (full card / card set / compact strip), accent colour source + custom colour picker, theme, preset, language, tile size, look (tiles / rings / gauges), layout, tank photo, buttons, feed shortcut entity — shipped-card forms only, except the photo, which built-in forms show as a picture card |
| **Readings** | Poll interval, NH3/O2 unit, temperature unit, NH4 unit and rounding, light spectrum fetch, card reading tiles shown and their order |
| **Graphs** | Graph hours, user-limit line overlay |
| **Safety ranges** | Confirm your user limits: Reef / Freshwater / Off (numbers tweaked on the tank's device page; unconfirmed until you save a pick here) |

Card look defaults are clean: full card, English, dark theme,
no preset label with the preset/neutral-teal accent, medium
tiles, full layout,
every reading shown, buttons on, no photo, no feed shortcut.
Card look applies to the shipped-card forms on every tank;
the HA built-in Seneye style, compact and grouped forms use
Home Assistant's own cards and ignore it, except the tank
photo.
The spectrum curve on/off is the Light spectrum card tick in
**Dashboard** (the website fetch itself is the Light spectrum
toggle in **Readings**).

More detail on the Dashboard and Graphs picks:

- **Dashboard graph hours** — 12, 24 (default), 48 or 72 hours
  on the reading graphs in every layout, and on the spectrum
  RGB history when Big spectrum is on. The Grouped 7-day
  trend graphs do not change.
- **Dashboard cards shown** — the master pick: tick which
  cards show: Status, Light spectrum, and each reading.
  Unticking a reading hides its graph, tile, gauge, compare
  series and 30-day trend; unticking Status hides the status
  card and slide countdown; unticking Light spectrum hides
  every spectrum presentation (the **Light spectrum** option
  in Readings still controls the website fetch). The one
  exception is the out-of-limits warning: unticking a reading
  never silences its warning. Unticking everything leaves no
  reading/status/spectrum cards and no empty card shell — the
  warning and the tank photo, if picked, are all that remain.
  Sensors still exist and record history. Generic readings
  show by default and hide when everything is unticked.
  Compact built-in has no spectrum presentation unless Big
  spectrum is on.
- **Dashboard card order** — Status first (default), Water
  first, or Light first. In Grouped it picks which view opens
  first (Water also moves status below the water graphs). In
  Compact, Water/Light split the tiles into water and light
  grids.
- **Dashboard header reading** — current reading over each
  graph (default), or plain graph titles. HA built-in forms
  only; the shipped cards already show current values.
  Compact tiles always show current values.
- **Dashboard range lines** — user-limit lines on all graphs
  (default) or none, on the built-in graphs and the Seneye
  card's in-card graph alike. (There is no separate water
  pick: only water readings have lines, so it would draw
  exactly the same as All; a stored water pick from an older
  version reads as All.) This controls the lines only:
  **None** hides the lines but does not turn off the
  out-of-limits warning, gauges or tile colours, and your
  limit preset and tweaked numbers stay. Unconfirmed limits
  draw grey, named unconfirmed.

Extra cards, each its own on/off pick, so you can make the
dashboard the way you want:

- **Dashboard out-of-limits warning** — on by default, and
  presented exactly once per tank: the alert strip on the
  Seneye card, or a warning card at the top of each tank on
  the built-in forms (and on a card set with no alert-bearing
  card). It only appears while temperature, pH, NH3 or O2 is
  outside your confirmed user limits; while everything is
  inside them it is invisible. It follows your tweaked limit
  numbers, and hiding a reading's graph or tile never hides
  its warning. While limits are unconfirmed it says so
  instead of judging; with ranges Off there is nothing to
  judge against, so no warning shows.
- **Dashboard gauges** — on by default. Dial gauges for
  temperature, pH, NH3 and O2, green inside your confirmed
  user limits and red outside — no yellow warn zone. The
  colours follow your limit numbers; changing a number
  rebuilds the dashboard. Only readings ticked under
  **Dashboard cards shown** get a gauge. The gauge axis
  extends past your
  limits (temperature/pH: 60% of the limit span each side;
  NH3: 0 to twice your max, with a 0.01 floor so a max
  tweaked to 0 still has an axis; O2: 0 to 1.6× your min,
  with a 1.0 floor) as a
  display scale only so an out-of-limits needle still
  moves. Needs confirmed limits. There is no NH4 gauge:
  NH4 safety depends on pH and temperature, which the NH3
  gauge already covers.
- **Dashboard slide countdown** — on by default. A big slide
  days-left dial at the top of each tank: red at 0/expired,
  yellow 1–7 days, green 8+ — the same scheme as the card
  slide bar/ring. Needs Status ticked. Its 30-day full scale
  is an assumed slide
  life, labelled on the dial.
- **Dashboard 30-day trends** — off by default. 30-day trend
  graphs under the ticked readings. In Grouped they replace
  the 7-day trends instead of duplicating them.
- **Dashboard tank compare** — off by default. An extra Compare
  tab with every tank's temperature and pH on shared graphs.
  Only appears when you have more than one tank, and only for
  readings ticked under Dashboard cards shown.
- **Dashboard big spectrum** — on by default. The extra
  spectrum presentation: the curve as a picture with the
  blue/green/red numbers as tiles under it, plus the B/G/R
  history graphs, beside the in-card curve. Needs the
  Light spectrum card ticked under Dashboard cards, brings
  the spectrum into the Compact layouts too, and shows a
  note with the reason while no spectrum data exists yet
  instead of silently vanishing. Turn it off if you only
  want the in-card curve.

### Graph ranges (your user limits)

The water graphs can show your user-limit lines across them,
so you can see at a glance whether a reading is inside the
limits **you** set. These are your limits, not Seneye
measurements and not a Seneye safe zone.

**Confirm first.** There is no default preset judging every
tank. Until you pick a preset in **Settings → Devices &
services → Seneye → Configure → Safety ranges** and save,
the limits are an *unconfirmed suggestion*: the line and
setting entities exist with *(unconfirmed)* in their names
(so nothing vanishes), the lines draw grey, and **nothing
judges against them** — no green/red colours, no
out-of-limits warning banner or alert strip (a plain
"limits unconfirmed" note shows instead, so the missing
judgement is never silent), no gauges, no device triggers,
and the safety blueprint ignores them. That includes tanks set
up before this confirmation existed: open Safety ranges,
pick your preset, save, and judging turns on. Tweaking a
number on the device page alone does not confirm the preset.

The preset suggestions you can confirm:

- **Reef** — temperature 24–27 °C, pH 7.8–8.5,
  ammonia (NH3) under 0.02 ppm, oxygen (O2) over 6.5 ppm.
- **Freshwater** — temperature 23–26 °C, pH 6.5–7.5,
  ammonia (NH3) under 0.02 ppm, oxygen (O2) over 6 ppm.
- **Off** — no lines, no judging.

Only the NH3 number (0.02 ppm) comes from Seneye — it is
Seneye's documented safe band edge. The temperature, pH and
O2 preset numbers have no Seneye source; they are starting
suggestions to confirm or change for your own tank and
livestock, whatever model you have.

Lines appear on the temperature, pH, NH3 and O2 graphs in the
Seneye style and Grouped layouts (and on the Compact temperature
graph). There are no lines for NH4, PAR, lux or Kelvin: NH4
safety depends on pH and temperature (the NH3 line covers it),
and light has no one limit — it depends on your corals or
plants and where the monitor sits.

Want different numbers? Each line is a setting on the tank's
device page (**Temperature user limit min setting**, **pH
user limit max setting**, and so on, under Configuration).
Change it there and the graph line moves. Your tweaks survive
restarts and confirming the same preset; picking a different
preset in the options resets every line to that preset. A
restored min/max pair is judged jointly: a valid pair
shifted wholly above or below the preset is kept whole,
while an inverted pair (min at or above max) is rejected
instead of reading backwards or half-applying.

Good to know:

- Home Assistant's built-in graph card cannot draw shaded bands,
  so your limits are shown as lines (Your limit min / max;
  grey Unconfirmed limit lines while unconfirmed), not a
  shaded gradient. The bundled Seneye cards show the same
  lines on their in-card graphs; they do not draw shaded
  bands either.
- The limit line sensors are settings, not measurements:
  they carry no statistics state class and do not write a
  fake history point every poll, so a history graph may show
  the line only from when the value last changed. They go
  unavailable with the tank and the cloud poll, exactly like
  the reading they belong to.
- Each graph has the current reading in its header.

Good to know:

- Graphs come from Home Assistant's own history, so they build up
  from when the integration started running; nothing is
  backfilled. Precisely: Seneye's API sends current readings
  only, and while the seneye.me dashboard widgets do carry
  history points (the PAR/Lux/Kelvin widgets' points are how
  the spectrum percentages arrive), this integration reads
  only the latest fresh point from those widgets and discards
  the older points, and it does not fetch the board's other
  widgets at all. So Seneye does hold history on the website,
  but this integration does not import it — your graphs start
  when Home Assistant starts recording.
- The light **spectrum curve** is included (see below).
- If you edit the generated dashboard yourself, it becomes yours:
  the integration stops updating it, will not delete it, and
  dashboard options stop applying to it. That is surfaced as a
  repair issue in **Settings** (not just a log line), and it
  clears on the next successful sync. To get the generated one
  back, delete your edited dashboard in **Settings →
  Dashboards**, then reload the integration or change a
  dashboard option. The same applies to a dashboard that
  already exists at the generated dashboard's address but
  cannot be proven to be the one this entry created —
  including an empty one: it is left alone and surfaced,
  never overwritten or deleted on a guess.

### Light spectrum (blue/green/red curve)

Seneye's official API sends no colour data at all — only Kelvin.
The red/green/blue percentages seneye.me shows
live in the website's dashboard data, so this integration also
logs in to seneye.me with the same account login you already
gave it, and reads them from there. Seneye's login bounces
through its own seneye.com sign-in page on the way; the
integration follows that chain over https only and never
posts your login anywhere except Seneye's own hosts. You get:

- **PAR light red / green / blue** or **Lux light red /
  green / blue** sensors (%) — named for the widget the
  percentages actually came from. The PAR curve only ever
  comes from the PAR widget and the Lux curve only from
  the LUX widget:
  if Seneye only gives your tank the Lux values, you get a
  Lux spectrum and no PAR graph is made up from it.
- The spectrum curve in-card on the full and light Seneye
  cards (with how long ago the point was measured), and as
  a **PAR spectrum** / **Lux spectrum** curve picture on
  the HA built-in forms — points ordered blue, green, red
  at exactly the percentages Seneye reports. **Dashboard
  big spectrum** (on by default) adds the picture + B/G/R
  tiles + RGB history beside the in-card curve and brings
  the spectrum into the Compact layouts; turn it off for
  the in-card curve only. If spectrum data has not landed
  yet, or the tank could not be matched to a seneye.me
  board, the card/dashboard says "No spectrum data yet"
  with the reason instead of hiding the section. Hand-made
  cards can turn the in-card curve off with the editor's
  **Spectrum graphs** tick (or `show_spectrum: false` in
  YAML).
- When the seneye.me board exposes **both** PAR and Lux
  widgets, each widget's curve shows once, with separate
  **Lux light red / green / blue** sensors for the Lux widget.
  If only one widget exists, only that one spectrum is shown
  and no duplicate copy is made. A Reef can show both; a Home
  or Pond shows the Lux spectrum only.

**PAR vs Lux, honestly:** they are different weightings of
light, not two names for one number. PAR
(photosynthetically active radiation, in µmol/s·m²) counts
photons across roughly 400–700 nm about equally — the light
plants and corals can use. Lux (lx, lumens per square metre)
weights wavelengths by human eye sensitivity, which peaks in
the green and falls off toward red and blue. The same lamp
therefore gives different PAR and Lux numbers, and neither
can be converted into the other without knowing the lamp's
actual spectrum. Kelvin (K) is colour temperature, a third
separate thing.

Plainly: Seneye sends **only** the three blue/green/red
percentages per widget — no wavelength data — so there is no
measured wavelength spectrum to draw, and this integration
does not invent one. The spectrum graph is a curve through
those three reported points, ordered blue, green, red,
labelled PAR or Lux for the widget that actually supplied
them; the curve only connects the three reported points
and is not a measured wavelength spectrum. (The picture's
entity id still ends in `spectrum_curve`, kept so existing
dashboards keep working.) The points are Seneye's exact
reported numbers (50.6% shows as 50.6, and a value over
100 rescales the graph instead of being clamped). If
Seneye reports only some channels, those show, the missing
one says "not reported", and no curve segment is drawn
across it. A point more than two hours old, undated, or
from a disconnected/stale monitor is not shown as current:
the spectrum sensors and curve go *unavailable* instead,
with the reason in the sensors' `spectrum_status`
attribute. Boards are matched to tanks by identity only —
the tank name seneye.me shows for the board, or a device
id — never by similar values or by there being one tank,
so spectrum is never put on the wrong tank; if seneye.me
gives no identity for a board, its spectrum is left
unshown, the dashboard says so, and the diagnostics
spectrum section (boards found, unassigned tanks, last
error) says why.

The RGB history lines are Home Assistant recorder history
and grow from when the sensors first record. The seneye.me
widget payloads carry older points, but the integration
keeps only the latest fresh point and does not import the
older ones, so a brand-new graph fills in over the first
hours instead of arriving backfilled.

Pick it in **Settings → Devices & services → Seneye → Configure
→ Readings → Light spectrum**. It is **on by default**, but only tanks
reporting PAR or lux ever use it (Home/Pond: lux), and it is
fetched at most every 30 minutes in the background.

Honest catch: this is an **unofficial website route**. If
Seneye changes the seneye.me site, spectrum can break until the
integration catches up. When that happens the spectrum sensors
and curve go *unavailable* and a warning is logged — **your
core readings are never affected**, because they come from the
official API on a separate path. Pick **Off** if you never want
the integration to log in to the website. If spectrum is not
showing, download diagnostics (below) — it has a spectrum
section with the last error. Changed your Seneye password?
Update it in the integration too, or both paths stop.

## Safety alerts and heater cutoff (blueprint)

The dashboard warning only helps if you are looking at it. This
automation blueprint watches one tank and notifies you. The
import links below are pinned to the **v0.5.11 release** — use
the blueprint from the same release as your installed
integration (change the tag in the URL to your version);
importing from `main` gets unreleased work that may not match
your installed integration:

[![Open your Home Assistant instance and show the blueprint import dialog with a specific blueprint pre-filled.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fraw.githubusercontent.com%2Fkrisrice1990-alt%2Fseneye%2Fv0.5.11%2Fblueprints%2Fautomation%2Fkrisrice1990-alt%2Fseneye_safety.yaml)

Or import it by hand: **Settings → Automations & scenes →
Blueprints → Import blueprint**, paste
`https://raw.githubusercontent.com/krisrice1990-alt/seneye/v0.5.11/blueprints/automation/krisrice1990-alt/seneye_safety.yaml`

Pick the tank's temperature, pH, NH3 and O2 sensors, the
user-limit number settings from its device page (**Temperature
user limit min setting** and so on — the same numbers that draw
the graph lines, so alerts and graphs always agree; needs a
preset confirmed in **Safety ranges**, unconfirmed limits are
ignored), the problem sensors
(stale readings, disconnected, out of water), and the slide
days-left sensor. One automation per tank.

What it does:

- **Outside your limits** — temperature, pH, NH3 or O2 outside
  your confirmed user limits sends an alert naming the
  reading, its value and your limit. Problem sensors turning
  on and a slide running low
  (7 days by default) alert too.
- **Heater cutoff** — pick a heater switch and a cutoff
  temperature, and passing the cutoff turns the heater off and
  sends an urgent alert. It **never turns the heater back on**:
  you check the tank and turn it on yourself. Leave the switch
  empty for alerts only (passing the cutoff then still alerts,
  saying no heater switch is picked). **Set the temperature
  threshold unit**: pick °C or °F for the cutoff and fan
  numbers you typed and the blueprint converts them to your
  temperature sensor's unit before comparing — a Fahrenheit
  sensor with Celsius numbers typed (or the other way round)
  is judged correctly instead of never cutting. "Same as
  sensor" is only for existing setups whose numbers are
  already in the sensor's unit; the default numbers are
  Celsius numbers. If you pick a unit but the sensor reports
  no °C/°F unit, the heater/fan are left alone and an alert
  says the unit could not be checked.
- **Extra safety actions (all off by default)** — turn on only
  the ones you want:
  - **CO2 cutoff** — pH below your confirmed limit min turns the CO2
    solenoid off. Never back on automatically.
  - **Dosing pause** — NH3 above your confirmed limit max turns the dosing
    switch off. Never back on automatically.
  - **Fan / chiller** — on at the start temperature, off at the
    stop temperature (hysteresis; stop must be below start).
    This is the **only** switch the blueprint may turn on, and
    only while its toggle is on. Unavailable temperature means
    no change.
  - **Critical alert action** — heater / CO2 / dosing trips and
    safety-not-checked urgent alerts use
    a separate notify action (for example a phone critical
    notification that breaks through Do Not Disturb). Set it
    yourself; by default it is the same persistent notification
    as the normal alert.
  - **Camera snapshot** — pick one camera and a snapshot is
    saved before each alert; attach `{{ snapshot_image }}` in
    your notify action. Empty means no snapshot, and a camera
    failure never blocks the alert.
  - **Voice announce** — run your TTS / media action for every
    alert sent, at the same pacing as notifications.
- **No spam, no flood** — alerts repeat at most once per
  cooldown (30 minutes by default) while a problem lasts. A
  first heater / CO2 / dosing trip never waits for the
  cooldown: crossing during the wait cuts the switch at once.
  After a cutoff the blueprint waits up to 30 seconds for
  every target switch to actually reach the wanted state; a
  switch that stays on is reported as still on and re-cut /
  re-alerted once per cooldown, never in a tight loop, and a
  target still unknown/unavailable after the wait is named
  as **sent, not confirmed** — it is only said to have turned
  off (or the fan/chiller on/off) when every picked target
  switch is confirmed in that state. A fan/chiller switch
  that does not reach the wanted state alerts on that same
  pass, even when temperature is inside the user limits;
  repeats stay cooldown-paced.
- **Maintenance aware** — while Seneye maintenance mode is on,
  normal alerts pause. The heater cutoff never pauses, and
  neither does a **safety-not-checked** alert: a cutoff or
  fan/chiller condition met with its switch
  unknown/unavailable or no switch picked, or a temperature
  threshold unit that cannot be checked, alerts urgently
  even in maintenance (first alert at once, repeats paced
  by the cooldown) — with no switch on, nothing else would
  ever make those urgent. Pick
  the **Maintenance active** sensor for this: leave it empty
  and alerts are **not** paused during maintenance, and every
  alert says maintenance was not checked. Likewise, pick no
  problem sensors and every alert says
  disconnected/stale/out-of-water were not checked, and an
  enabled CO2/dosing/fan/voice action with nothing picked
  warns instead of silently doing nothing. A picked
  maintenance sensor or problem sensor that is
  unknown/unavailable is likewise named as not checked in
  the alert text — never silently treated as off — and a
  heater, CO2, dosing or fan/chiller switch in that state
  while its cutoff or start/stop condition is met is named
  as not checked before any action and alerts on its own,
  even while maintenance is on.
- **Fail safe** — a reading that is unavailable or unknown never
  triggers an alert and never cuts the heater, and neither
  does an unconfirmed user limit. Missing data is not
  treated as zero. (The heater cutoff and fan thresholds are
  numbers you type into the blueprint yourself, so they work
  whether or not limits are confirmed.)

In the notify action, use `{{ title }}` and `{{ message }}`
for the alert text (for example in a `notify.mobile_app` action).
The default action creates a persistent notification in Home
Assistant, so it works before you set up phone notifications.

### Extra warnings blueprint (all off by default)

A second blueprint, every warning **off by default** — turn on
only the ones you want:

[![Open your Home Assistant instance and show the blueprint import dialog with a specific blueprint pre-filled.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fraw.githubusercontent.com%2Fkrisrice1990-alt%2Fseneye%2Fv0.5.11%2Fblueprints%2Fautomation%2Fkrisrice1990-alt%2Fseneye_warnings.yaml)

Or import by hand, paste
`https://raw.githubusercontent.com/krisrice1990-alt/seneye/v0.5.11/blueprints/automation/krisrice1990-alt/seneye_warnings.yaml`

- Fast temperature / pH change between readings (the
  temperature change number has its own °C/°F unit pick,
  converted to the sensor's unit).
- Monitor offline: readings stale for hours.
- Light on too long, and PAR too high for a while (needs PAR;
  models without PAR leave these off). These only fire when
  the picked sensor's unit is µmol/s·m² — a Lux sensor never
  fires a PAR warning.
- Slide expiry forecast below 14, 7 and 3 days left.
- Daily report with current readings. It says **all good**
  only when every reading is present, every picked problem
  sensor is known to be off, slide days left is reported
  and above 0, and temperature/pH/NH3/O2 are inside your
  **confirmed** user limits (pick the limit number settings
  in the blueprint). Out-of-range readings and an expired
  slide (0 days) are named as problems; a limit not picked,
  unconfirmed or unavailable, no problem sensors picked, a
  picked problem sensor that is unknown/unavailable, or
  PAR warnings enabled without a real PAR sensor are listed
  as **not checked** instead of passing as all good.
- Weekly water-change reminder on your chosen weekdays.

It never touches any switch, and unavailable readings never
trigger a warning.

Honest catch: the blueprints are structure-tested, not yet proven
live on a real tank. Test it once with a confirmed user limit
you can cross on purpose (for example set Temperature user
limit max setting below the
current temperature, watch the alert arrive, then put it back)
before trusting the heater cutoff with livestock.

### Device triggers

In the automation editor, pick the tank as a device trigger and
Home Assistant offers ready-made ones: disconnected, out of
water, wrong slide, slide expired, readings gone stale, slide
days left below 7, and each water reading crossing your user
limit (temperature/pH below min or above max, ammonia above
max, oxygen below min). Limit triggers judge against the same
tweakable limit settings as the dashboard lines, so changing a
number moves the trigger too. The limit settings exist
before confirmation (labelled unconfirmed), but limit
triggers only appear once a preset is confirmed in Safety
ranges, and only for readings the tank reports.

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

## Something wrong, or testing it? Get debug logs in 1 minute

1. **Settings → Devices & services → Seneye**
2. Three-dot menu → **Enable debug logging**
3. Wait a few minutes, or make the problem happen
4. Same menu → **Disable debug logging** — Home Assistant offers the
   log file for download
5. Same menu → **Download diagnostics**
6. Attach both files to a GitHub issue

Your password is never written to the log, and the diagnostics file
has your email and password removed, along with tank names and slide
serials. It states where credentials live (config entry plus the
settings-backup snapshot in Home Assistant storage — see "Settings
backup and restore") and how many accounts have a saved backup, but
never the backup's contents. The diagnostics tool also lists the field names Seneye
sent for each device, names only, so missing readings can be found.
Check the log before posting anyway, as with any log.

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
- **Account accepted but no tank appears** — a login-proven
  account with no devices yet is accepted and keeps
  retrying; there is no "no devices" setup error. The
  monitor is not on this account yet, or has never
  uploaded. Check seneye.me first, and the tank appears on
  a later poll once Seneye reports it.
- **Readings look old** — check Last reading and each reading's
  `reading_age_minutes` attribute. The slide experiment records
  every 30 minutes, and only while it is uploading (Web Server
  online, or Seneye app running). An expired slide stops that
  experiment time advancing and makes pH/NH3 unavailable, but
  temperature and the other readings still show.
- **pH/NH3 unavailable** — slide expired or wrong slide. Check the
  Slide expires / Slide days left sensors and the problem sensors.
- **Everything unavailable** — Seneye cloud or your internet is down,
  or the account now reports no devices. The integration backs off
  and recovers on its own.
- **Removed the integration but setup offers to restore** — that is
  the settings backup in Home Assistant storage, which survives
  entry removal on purpose. Pick **Delete saved settings for ALL
  accounts** in that setup menu (or run
  `seneye.clear_settings_backup`) to delete every account's
  saved login and settings.

## How it connects

`GET https://api.seneye.com/v2/sud?IncludeState=1` signed in the
same way the Seneye app signs in — the same device list the app
uses — falling back to Seneye's documented
`GET /v1/devices?IncludeState=1` (basic auth, then the older
query-parameter login) if v2 does not answer with your devices.
That primary list usually covers every tank in one request,
but no single answer is trusted to be complete: when a device
is missing expected fields (readings, status flags, slide
fields, last experiment, maintenance state), the other list
routes are fetched too and **merged field-by-field** by device
id — merging only fills a missing field, never overwrites a
reported one — and a device still missing fields is asked on
its own the documented way,
`GET /v1/devices/{id}?IncludeState=1`. A supplemental route
that does not help, or is unavailable, is not retried for the
same missing fields for an hour, and a rate-limit/server error
on a supplemental route pauses supplemental fetching for an
hour and keeps the data already known, so completeness never
becomes hammering a rate-limited API. Whichever primary method
works is remembered; if it later fails or reports no devices,
the other methods are retried once before the poll is treated
as failed — except on HTTP 429/5xx (rate limit or Seneye
outage), which never falls back or retries other routes in
that poll: the poll backs off instead of hammering. The
query-parameter login is only the last fallback: it is HTTPS, but credentials in a URL are more
likely to be logged by servers/proxies than an Authorization
header. Credentials are stored in the config entry **and** in
the settings-backup snapshot in Home Assistant storage (see
"Settings backup and restore" — removing the entry does not
delete the snapshot; clear it for all accounts to remove it),
and are never logged.

The two controls use the same calls as the Seneye app:
`POST /v2/sud/{device}/slide` with the slide code, and
`POST /v2/sud/{device}/maintenance` to toggle maintenance mode.
Nothing else on your Seneye account is changed.

Light spectrum (when on) additionally logs in to seneye.me the
same way a browser does and reads the dashboard widget data
that carries the red/green/blue percentages. It is read-only,
fetched at most every 30 minutes in the background, and fully
isolated: any website failure only makes the spectrum entities
unavailable.

## Support

- Issues and test reports (logs welcome):
  https://github.com/krisrice1990-alt/seneye/issues
