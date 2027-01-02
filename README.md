<img src="custom_components/seneye/brand/logo.png" alt="Seneye" width="520">

# Seneye

<!-- ha-marketplace:exclude-start -->
[![Open your Home Assistant instance and open a repository in the Marketplace.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=krisrice1990-alt&repository=seneye&category=integration)
[![Downloads](https://img.shields.io/github/downloads/krisrice1990-alt/seneye/total.svg)](https://github.com/krisrice1990-alt/seneye/releases)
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

A tester has confirmed readings, the dashboard, the
graph range lines and the light spectrum working on a
real Reef tank (Home Assistant 2026.12.3). The separate Lux
spectrum, safety blueprint and the custom cards (including
the rings/gauges look) have not been confirmed on real
hardware yet, and neither have the Maintenance switch and
Activate slide controls. The heater row and its controls
(Heat/Pause/Off, target steppers, hand-mapped pieces) are
new and have not been tested on a real heater controller
yet either — see Heater controller below.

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

Never post your password or a slide code.

## What you get

One device per tank, with the readings your model reports:

| Entity | Notes |
|---|---|
| Temperature | °C or °F (options; Seneye reports °C, Home Assistant converts once to your pick — the reading, limit lines and limit settings all display in the picked unit) |
| pH | pH units; needs an active slide |
| Ammonia (NH3) | ppm (same number in mg/L), measured, needs an active slide |
| Ammonium (NH4) | ppb or ppm (options; Seneye sends ppb, ppm = ppb ÷ 1000), calculated by Seneye |
| Oxygen (O2) | ppm (same number in mg/L), calculated by Seneye |
| Light | % — Home/Pond only; a Reef has no Light reading |
| Lux | lx (lux) — only when the tank reports it |
| PAR | µmol/s·m² — Reef only; a Home/Pond has no PAR here (a light upgrade on a Home/Pond is unproven and not shown as PAR) |
| Kelvin | K (colour temperature) — only when the tank reports it |
| PAR light red / green / blue, or Lux light red / green / blue | The one RAW RGB set, spectrum % from seneye.me, named for the widget that supplied it (neutral "Light red/green/blue" while no current point). On a Reef there is no separate Lux set — both widgets report the same percentages, so the duplicate Lux sensors and RAW Spectrum (Lux) picture were removed in v0.5.19; a Home/Pond keeps its Lux set as its only spectrum. See RAW Spectrum below |
| RAW Spectrum (PAR) / RAW Spectrum (Lux) | B/G/R curve picture (image entity), from seneye.me, titled by its source widget; neutral "RAW Spectrum" while no current point |
| Status | Connected / Disconnected / unknown when Seneye does not report it, with slide and status attributes |
| Slide expires / Slide serial / Last reading | Diagnostic; unknown when Seneye does not report them |
| Slide days left | Diagnostic; whole days rounded up, with exact days and source in attributes; unknown when Seneye reports neither expiry nor days left |
| Maintenance active | Diagnostic binary sensor; unknown (never guessed off) when Seneye reports no maintenance state |
| Maintenance ends | Diagnostic; when maintenance alert suppression ends on its own — a value only while maintenance is known on and Seneye reports an end time still ahead; unknown (not unavailable) while it is off, no end time is reported, the reported end has passed, or Seneye reports no maintenance state at all. The **Maintenance** switch and **Maintenance active** sensor are what tell off from unreported (off vs unknown) |
| Maintenance | Switch — turn maintenance mode on/off; state shows unknown until Seneye reports it or the switch is used (duration below) |
| Activate slide | Text — type the code from a new slide packet to activate it on that tank |
| Disconnected / Out of water / Wrong slide / Slide expired / Stale readings | Problem binary sensors — on means attention needed, unknown means Seneye did not report it |
| Temp / pH / PAR / Lux / Kelvin min/max limit, NH3 / NH4 warning + max limit, O2 min limit | Hidden diagnostic line sensors for the graphs — your set limits, not measurements (no statistics/history points are faked for them); labelled *(unconfirmed)* until you confirm a preset in Safety ranges, and unavailable with the tank/poll like the reading |
| Same names as number settings | On the device page (Configuration) — tweak your limits here; same unconfirmed labelling and availability. NH4 settings read in the same ppb/ppm unit as the NH4 sensor |
| Any other reading Seneye reports | Plain sensor named from the reported key, no unit invented for it; it also gets a dashboard graph/tile and a card tile (generic readings show by default and hide when every Dashboard card is unticked) |

Reading sensors carry `last_experiment`, `reading_age_minutes`,
`stale`, `live` and `maintenance_active` attributes (unknown when
Seneye does not report the experiment time or maintenance state).
`live` is the judgement gate: a disconnected/out-of-water
reading, a slide reading (pH/NH3) on a slide problem or stale
experiment, and a non-slide reading whose freshness cannot be
proven have `live: false` and are never judged as live data by
the banner or the safety blueprint (a non-slide reading like
temperature on a known-connected monitor stays live even with
an old slide experiment, because it keeps updating), while
`maintenance_active: true` suppresses normal alerts. They also carry `trend`, `avg`, `status`, `critical_in`, and
`advises` attributes where Seneye provides them — everything the
community YAML package exposed, plus NH4, O2, lux, PAR, Kelvin,
proper problem sensors, and multiple tanks without duplicating YAML.

Good to know:

- **Readings update every 30 minutes** on the device. Polling faster
  does not make fresher data, so polling runs every
  5 minutes. The main device list usually
  covers all tanks in one request; missing fields are filled from
  other Seneye routes and merged, with cooldowns so a route that
  does not help is not hammered.
- **Units.** Stored limits are canonical (temperature in
  °C, NH4 in ppm internally) and display converts once, so
  the reading, limit line and limit setting always agree in
  the unit you picked; changing the pick never rewrites a
  stored limit. NH3 and O2 show ppm, same as seneye.me
  (the same number in mg/L).
  NH4: ppb (default — that is
  what Seneye sends) or ppm in the options (ppb ÷ 1000, so
  NH4 reads 1:1 with NH3), shown to 2 decimal places in ppb
  (52.12 ppb; ppm mode adds three places, 0.05212 ppm) —
  display only, the sensor state and history keep Seneye's
  exact reported number, and Home Assistant's per-entity
  display precision can change it. Changing a unit pick
  changes that sensor's unit, and Home Assistant stops
  compiling its long-term statistics until the stored
  unit is fixed — if a reading's detail dialog says "No
  statistics found", go to **Settings → Tools →
  Statistics**, find the sensor, and use **Fix issue** to
  update the stored unit (or delete the old statistics to
  start over; deleted statistics cannot be restored and
  old history is not backfilled). Every reading sensor
  carries the measurement state class Home Assistant
  needs for statistics. Temperature: °C
  (default) or °F in the options. pH, light %, lux, PAR
  and Kelvin only come in one unit. If option names show
  as raw keys (like `nh4_unit`) after an update, restart
  Home Assistant once so it reloads the new labels.
- **pH and NH3 need an active slide.** Slide life is shown
  from Seneye's reported days left / expiry date; the linear
  bar (shown in every card look) scale assumes a 30-day slide life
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
  payload ever reports PUR, it appears as a plain generic
  reading, like any other reported key. The spectrum graph
  is a shaded curve through Seneye's reported
  blue/green/red percentages, in that order, each point at
  exactly its reported %, anchored at 0 at the graph
  edges. The curve only connects those reported points —
  the edge anchors at 0 are not extra measured channels — and
  it is not a measured wavelength spectrum.
- **Kelvin 0 means darkness** (lights off), not a measured
  colour temperature: it shows 0 K instead of unknown —
  including when Seneye omits Kelvin while the other
  readings arrive and PAR/Lux/Light are all 0. A poll
  failure or missing tank still shows unavailable. The
  Kelvin graph runs along the bottom overnight, its
  Min/Avg/Max stats describe the lit readings only, and
  0 is never coloured or warned as below your limit.
- **History graphs draw square steps by default** — each
  reported value holds flat until the next report, then
  jumps straight to it, like Home Assistant's own graph.
  Readings such as oxygen (reported in 0.1 steps) no
  longer slope through values Seneye never reported.
  The card settings **Graph style** option (or
  `graph_style: smooth` in YAML) switches to a smooth
  curved line through the reported points instead;
  `graph_style: raw` is the square-points default.
  Either way the curve only joins reported points and
  gaps in the readings stay gaps.
  The axis fits the readings first; a limit far from
  the readings draws as a dashed line on the graph edge
  labelled below/above instead of squashing the graph.
  The **Fit limits** button on the graph (or
  `graph_fit_limits: true` in YAML / the card editor)
  fits the axis to the limit lines instead, so how far
  into the limits the readings sit is visible.
- **Linear bar gauge (optional):** card settings **Show
  linear bar gauge above graph** (`show_bar_gauge: true`)
  draws a straight bar under the reading and above the
  history graph, with the same limit bands as the gauges —
  dodger blue below your limit min (like the graphs),
  green inside, amber in the warning zone, red above max —
  and a needle at the current reading. The gauge/ring
  below-limit band is dodger blue too.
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
  from Seneye as the slide serial shown by that sensor. If
  Seneye rejects a write's login form while readings poll
  fine with the same login, the write is retried on the
  other login forms the reads accept and no
  re-authentication is started — the password is not the
  problem, and asking for it again only loops.
- **Bad option picks error** instead of silently saving a
  default. A submitted form missing a required field keeps
  your stored pick for that field instead of resetting it
  to the default (Safety ranges excepted: a missing preset
  there errors, so nothing confirms itself by accident).
  Dashboard-only option changes apply on next dashboard
  open without reloading the whole entry.
- **Maintenance:** the **Maintenance** switch works like the app
  and seneye.me — on suppresses Seneye email/SMS alerts until
  you turn it off or Seneye's maintenance window ends. The
  Seneye V2 app shows the window as 180 minutes; when Seneye
  accepts a change without reporting an end time, the shown
  state ends 180 minutes later. That sensor only carries a
  value while maintenance is known on with a reported end
  time still ahead: unknown — not unavailable — while
  maintenance is off, no end time is reported, the reported
  end has passed, or Seneye reports no maintenance state at
  all, so a stale end time is never presented as a live
  window. To tell off from unreported, look at the
  **Maintenance** switch or **Maintenance active** sensor:
  off means Seneye reported it off or a maintenance
  change Seneye accepted landed there, unknown means
  Seneye has not reported a maintenance state and the
  switch has not been used. Some accounts' readings
  never carry maintenance state and the accepted
  change answers without it; the switch then shows the
  landed change (diagnostics label it reported,
  flipped or assumed) instead of failing.

## Requirements

- Home Assistant **2024.11.0 or newer**.
- A Seneye account (seneye.me). A monitor is not required to
  add the integration: a login-proven account with no tank
  yet is accepted and keeps retrying until one appears.
- For readings, the monitor must already be uploading:
  through a Seneye Web Server (wired or WiFi) or the Seneye
  app on a computer. If you can see readings on seneye.me,
  you are ready.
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
your devices and entities stay the same. Changing to a
different account replaces the tanks shown, but tanks not on
the new account are never deleted automatically: they stay
unavailable until you delete the device yourself in Home
Assistant. New and reconfigured
account entries are labelled with a partly masked email so multiple
accounts can be told apart.

### Where your login is stored

Your Seneye email and password are stored in the config
entry, like other Home Assistant integrations, and are never
logged. There is no separate settings backup: removing the
integration entry removes its stored login and settings with
it, and adding Seneye again starts from the login form (your
devices and entities are matched back up by Home Assistant
as usual). Older versions also kept a settings-backup copy
in Home Assistant storage (`.storage/seneye.settings_backup`)
so a removed entry could be restored; v0.5.12 deletes that
old copy automatically the first time it sets up, so no
saved password is left behind in storage.

## Dashboard

Seneye never creates a dashboard. You add one yourself, once,
and Seneye fills it in every time you open it:

1. **Settings → Dashboards → Add dashboard**. Name it
   **Seneye**, pick an icon if you want, and save.
2. Open the new dashboard, tap **⋮ → Edit dashboard**, then
   **⋮ → Raw configuration editor**.
3. Replace everything in the editor with:

   ```yaml
   strategy:
     type: custom:seneye
   ```

4. Save and open the dashboard. Your tanks, graphs, feed,
   heater and custom entities from the settings below are
   already in it.

Deleting that dashboard deletes it for good — Seneye does
not recreate it. An older dashboard an earlier version made
for you is left exactly as it is; delete it yourself when
you have added the strategy one. With more than one Seneye
account, add `entry_id:` under `strategy:` with that
entry's id; otherwise the first loaded account is used.

Pick the layout in **Settings → Devices & services → Seneye →
Configure → Dashboard**:

- **Full card** (default) — the Seneye card (below), everything
  in one card, with a graphs panel under it: one Seneye graph
  card per ticked reading (temperature, pH, NH3, NH4, O2, PAR,
  Lux, Kelvin, Light, plus RAW RGB and RAW when RAW Spectrum
  is ticked), each showing just that reading with no buttons
  row. The top card runs straight across the top with no
  RAW Spectrum curve in it by default — the panel below
  already carries the RAW graph. **Configure → Dashboard →
  Dashboard RAW Spectrum curve** (off by default) brings
  compact horizontal B/G/R bars back into the top card.
  One tab per tank.
- **Card set** — the separate Seneye readings, light and status
  cards stacked, the same graphs panel under them.

The graphs section follows **Configure → Graphs → Dashboard
graph style**: **Panel** (default, one graph per reading),
**Single** (one graph card with its reading buttons) or
**Off** (no graphs section). It applies to the shipped-card
forms (Full card, Card set, Compact strip) on every tank;
unticking a reading under **Dashboard cards shown** removes
its graph, and the accent pick applies to the panel cards
like every Seneye card. The HA built-in forms below keep
their own graphs and ignore this pick.
- **Seneye style** — stacked full-width graphs on Auto
  columns (see Dashboard columns below), one per
  reading, last 24 hours, like seneye.me, with status and problem
  sensors at the top. One tab per tank.
- **HA built-in compact** — big tiles with the current values,
  phone friendly, plus status and a temperature graph, using
  Home Assistant's own cards.
- **HA built-in grouped** — a water view (temperature, pH, NH3,
  NH4, O2) and a light view (light, lux, PAR, Kelvin), each with
  24-hour graphs and 7-day trend graphs, Home Assistant's own
  cards.
- **None** — the strategy dashboard shows a plain notice
  instead of views. It deletes nothing.

Nothing is removed: every form stays pickable, and the compact
strip card is under **Configure → Card look → Card set**.
Full card / Card set here and Card set there are the same pick:
changing either updates the other, so neither silently
overrides the other. The compact strip shows no spectrum or
slide section.

Changing the pick applies next time you open the strategy
dashboard. A tank added to your Seneye account gets its own
tab on next open.

Every generated view is a Home Assistant **sections view**, so
the panel graphs are all the same size (temperature included,
never one huge first graph) and cards sit on a grid.
**Settings → Devices & services → Seneye → Configure →
Dashboard → Dashboard columns** picks how many graph cards
sit side by side: **Auto** (default — up to **3** across on
a wide screen, fewer as the screen narrows, every panel
graph the same size), **2**, **3** or **4**. On the HA
built-in forms Auto keeps their stacked graphs; an explicit
2, 3 or 4 puts those side by side too. Strategy views are
generated on open, so cards cannot be dragged into a custom
layout there; use these column picks, or add Seneye cards to
a dashboard of your own instead.

A clearly **unused tank** — no slide and no real readings,
only placeholder values (for example 20 degrees, pH 8 and
zeros) or no readings at all — is hidden from the generated
dashboard by default, so it gets no tab. **Configure →
Dashboard → Show unused tanks** shows it instead, clearly
marked "(unused)" with a note saying why. Nothing is deleted
either way: its device, entities and history stay, and the
tank appears by itself once it reports a slide or real
readings. A tank with a slide (even an expired one) or any
real reading is never hidden this way, an unused tank never
appears in Compare, and if it is your only tank it stays
shown, marked unused, so the dashboard is never empty.

### Seneye cards

The cards are custom Lovelace cards shipped inside the
integration and loaded automatically — no resource to add by
hand. There are six, all sharing the same look settings:

- **Seneye card** — everything in one card: tank name and
  status, out-of-range alert strip, big reading tiles coloured
  green/amber/red against your confirmed user limits, the
  light row
  (PAR/Lux/Kelvin), one RAW Spectrum curve drawn in-card
  (PAR when the tank reports it, otherwise Lux),
  slide life, problem pills, and buttons for Maintenance and
  Activate slide (activate asks first).
- **Seneye readings card** — reading tiles only.
- **Seneye light card** — PAR/Lux/Kelvin/Light tiles with the
  one spectrum curve.
- **Seneye status card** — status, slide life (days and expiry
  date; expired slides say by how many days), problem pills
  and the buttons. It never duplicates the out-of-range
  alert strip. In a generated card set with Status unticked
  but buttons on, this card stays as the buttons host only —
  no status, slide or problem section.
- **Seneye compact card** — one-line strip: name, status and
  the key readings, good for a wall tablet.
- **Seneye graph card** — graph with short reading chips
  (°C, pH, NH3, NH4, O2, PAR, Lux, Kelvin, RGB, RAW, Light;
  the full name shows in the header), a **24h / 7d** picker,
  a **RAW RGB** chip graphing the red/green/blue history as
  joined lines with dots coloured to match their channel
  (the chip, header and legend dots are red/green/blue too;
  the RGB explanation — Seneye reports only B/G/R %, not a
  measured wavelength spectrum — is in the little "i" info
  popup, not written under the graph; a Lux-only tank gets
  the chip from its Lux spectrum). Each graph card has a
  two-line header — the reading name, then the current
  value coloured by its warning level (blue below your
  limit min, green in range, orange in the warning zone,
  red above your limit max, neutral while limits are
  unconfirmed), with Seneye's trend arrow next to the
  reading where the sensor reports one. On the RGB and RAW graphs the second line
  is coloured per channel instead: the R value red, G
  green and B blue (RAW reads B, G, R), in dark and light
  themes. History lines break across
  outages (unavailable/unknown) instead of drawing a
  diagonal through them; a silent stretch — Home
  Assistant history is change-only, so a stable reading
  writes no rows, even overnight — holds the last
  reported value flat to the next point and to now, the
  state Home Assistant actually held, with no invented
  intermediate values —
  an isolated point shows as a dot, and a reported **0**
  (lights off) is a real point, drawn and joined like any
  other, not treated as missing. A **RAW** chip showing the
  RAW Spectrum curve itself in the card (current point, so
  no 24h/7d picker on that view; both chips follow the RAW
  Spectrum tick — untick RAW Spectrum under Dashboard
  cards, or the card's own RAW Spectrum tick, and both
  chips go with it). The 7d axis is labelled with dates,
  Tick which of those chips show in the graph card's editor
  (**Graph buttons shown**), or hide the whole chip row
  (**Hide graph buttons**) for a one-reading panel where the
  editor's **Parameter** selector picks the one reading. In
  YAML: `hidden_readings: [ph, rgb]` and
  `hide_chip_row: true`. Defaults show every applicable
  chip. If the Parameter pick is hidden, the first shown
  chip graphs instead; hiding every chip shows a note and
  no graph. With the chip row hidden, the Parameter pick
  graphs even if it is also in `hidden_readings`.
  Limit colours: dodger blue
  below your limit min, green inside your limits, amber in
  the NH3/NH4 warning zone, red above your limit max. The
  dashed limit lines themselves are green for your limit
  min, red for your limit max and orange for the warning
  line (grey while limits are unconfirmed). With **Show
  min, average and max** on (`show_stats: true` in YAML, off
  by default) a Min (left) / Avg (centre) / Max (right) line
  sits under the graph for
  the displayed 24h/7d period and recomputes when you switch
  period; RAW RGB shows one line per channel, and the RAW
  Spectrum curve is current-only, so it has no period stats.
  No reported point in the period means no stats line.
  **Hide unit on min / average / max** (`hide_stats_unit: true`)
  drops the unit from that line, **Graph span** (`graph_span_hours:
  6`, `12`, `24`, `72`, `168` or `336`) sets the span the graph
  opens on — 24h, 3 days, 7 days and so on, with a picker button
  for a custom span — and **Graph control buttons shown** ticks
  which of the Hx / Fit limits / range buttons appear
  (`hidden_graph_buttons: [hx, fit_limits, range_24, range_168]`
  in YAML). Narrow cards (a 4-column sections view cast to a
  Nest Hub) halve their top and overall padding so the graphs
  scale instead of drowning in chrome. Adding a Seneye card
  auto-picks the live tank, so the card-picker preview shows
  its readings instead of "entity not picked".
  Every graph has a little "i" button: tap it for a popup
  saying whether the reading is measured, calculated by
  Seneye, or reported by Seneye, its current value, and the
  recommended ranges for Tropical, Pond and Marine (Pond has
  no recommended range set in the integration). Moving over
  or touching a history graph shows that point's value and
  time in the card heading above the graph, coloured by
  that point's warning level at that time; leaving
  restores the current reading. The graph itself carries
  only the **Hx** history shortcut on the left and the
  **Fit limits** toggle with the 24h / 7d picker on the
  right — no refresh button and no duplicate heading
  inside it.
  The **Hx** button opens the entity history; the
  little "i" button is the graph-info popup.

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

**Tap a tile** for its graph in the card (24h / 7d picker,
limit colours, user-limit lines grey while unconfirmed;
the range-lines pick below can hide the lines). The same
gap handling and reported-0 handling apply there: a
stable reading holds flat across silent stretches, a
brief unavailable stretch (a restart or re-authentication,
up to 6 hours between reported points) holds flat too
instead of breaking every graph at the same spot, and a
longer outage still shows as a break. History is fetched
with every reported change, not Home Assistant's
significant-changes-only default, so small swings and RAW
RGB points are not dropped, and **Show
min, average and max** adds the Min/Avg/Max line under that
graph too when it is on. The Dashboard form pick above and
**Configure → Card look → Card set** are the same pick —
**Full card**, **Card set** or **Compact strip card** — kept
in sync whichever place you change it.

Use them on your own dashboard too: add a card, pick any
**Seneye … card**, and open its editor. It starts with a
**Seneye device** picker — pick your tank and its entities
fill in (switching device replaces the entity picks and
tank name with that device's). The individual entity
pickers sit folded under **Advanced: entity picks** — open
it only to change an entity by hand (it holds exactly the
entities that card kind reads; the compact editor, for
example, has no maintenance, activate or feed pickers
because the strip never renders buttons). On a known Reef
the duplicate Lux spectrum pickers are not offered at all.
With
one Seneye device its entities are filled in for you — and
auto-fill keeps retrying as Home Assistant finishes loading,
so an editor opened early still picks up late devices and
entities. If you rename a Seneye entity in Home Assistant, a
card with a picked device re-resolves it from that device at
render time, so the card keeps showing your tank (a manual
entity pick that still exists always wins, and a cleared
picker stays cleared). The editor footer shows the card
version (**Seneye cards v0.5.60**) so a stale cached card file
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
The card picker preview has no device picked yet, so it
shows placeholders saying so — never sample readings. Pick
your device in the editor and your real readings show. (A
card saved with `demo: true` by an older version shows the
same honest placeholders until its entities are picked; the
flag is dropped on the next editor save.) The generated
dashboard fills the entity map in for you. For the generated
dashboard you do not need the card editor at all: the
strategy dashboard's options are in
**Settings → Devices & services → Seneye → Configure**, in
sections like Home Assistant's own settings — Dashboard, Card
look, Readings, Graphs and Safety ranges, with a colour
picker, dropdowns and toggles. A few hand-made-card options
live only in the card editor (or YAML), not in Configure:
hide header / hide top border / hide buttons, the graph
card's Parameter selector, Graph buttons shown and Hide
graph buttons, Show min, average and max (`show_stats` —
the strategy dashboard's equivalent is **Dashboard graph
statistics** under Graphs), and the feed button label. Each card's visual
editor covers the options that card renders, for hand-made
cards:

- **Advanced: entity picks** — folded away by default;
  picker for every entity the card reads, filled in from
  the Seneye device you pick (never from another tank or
  another integration).
- **Readings** — tick which tiles show and arrow them into
  order. Unticking every reading shows no tiles; it is never
  turned back into all readings.
- **Tile size** — small, medium (default) or large.
- **Look** — Tiles (default, unchanged), **Rings** (a coloured
  ring per reading: no icon, all coloured bands showing
  (red outside your confirmed limits, green inside, amber
  in the NH3/NH4 warning zone) with a needle dot at the
  reading, unit and name under the reading, and Seneye's
  larger trend arrow ↗ ↘ ≈ centred underneath the ring
  where the sensor reports one; slide life becomes a
  ring on the assumed 30-day scale — red at 0/expired, yellow
  1–7 days, green 8+, the same scheme as the slide bar and
  the dashboard countdown dial) or **Gauges** (value in the
  middle of a gauge arc, no icon, a larger trend arrow in
  the bottom of the horseshoe, unit and name under the
  reading, and all coloured bands showing — red outside
  your confirmed limits, green inside, amber in the
  warning zone — with a needle dot at the reading). Where
  no confirmed limit is set up there are no bands to show:
  the arc fills by position between your limit min/max
  (or fraction of a single limit), Light as percent of
  100%, and not at all where no limit exists — an empty
  ring in your accent colour, not an invented full-scale.
  A zero Lux/PAR reading puts the needle at the true
  start of the scale. Also in
  **Configure → Card look → Card look**. Tap a ring/gauge for
  its 24h/7d graph, same as a tile. Compact strip and graph
  cards keep their own look.
  Rings/gauges design inspired by
  [Elwinmage's ha-reef-card](https://github.com/Elwinmage/ha-reef-card)
  (MIT licence), used with his permission — thank you. The
  code here is our own; his card also reads this integration
  directly if you want his full card set.
- **Preset** — None (default, no preset label), Reef,
  Freshwater or Pond: icon and label. A tank is never
  labelled Reef unless you pick it.
- **Accent colour** — in Configure and in the card editor,
  pick where it comes from with the **Accent colour
  source** pick: your preset colour (neutral teal with no
  preset, the default for the strategy dashboard), your
  **HA theme**, or a custom colour from the picker. HA
  theme uses your Home Assistant theme's primary colour
  only on selected buttons and chips (the selected 24h/7d
  or reading button, active toggles), its card border
  colour for the card, top and graph borders and dividers,
  and neutral theme colours elsewhere, following theme
  changes live — set **Theme** to Auto as
  well for the full Home Assistant look. The picker starts
  on the colour your card already shows, so saving without
  touching it changes nothing, and your custom colour is
  kept while preset or HA theme is picked, so switching
  back restores it. Picking a colour sets a custom accent.
  A brand-new hand-made card starts on the HA theme
  accent; existing saved cards keep their saved look.
  Hand-made cards can set `accent: theme` in YAML.
- **Theme** — Dark (default in Configure), Light, or Auto (your
  Home Assistant theme).
- **Tank photo URL** — photo header behind the tank name, on
  any Seneye card. In the strategy dashboard it rides the
  first card of a set (never repeated), and the HA built-in
  forms show it as a picture card at the top of the tank.
  With several tanks, **Tank photo belongs to** in
  Configure → Card look says which tank it is for; until
  that is picked it shows on none of them, so one tank's
  photo never appears on another. With one tank it shows
  there without picking.
- **Layout** — Full (default) or Compact (tiles and buttons, no
  spectrum curve or slide bar in the card; the big-spectrum
  picture/history below it follows Big spectrum when the
  graph style is Off or on a built-in form — Panel/Single
  replace that extra on the shipped-card forms).
- **Feed shortcut** — optional entity shown as a button on
  the full/status cards. Only button, switch, input_boolean,
  script or timer entities (press / toggle / toggle / start /
  start); any other domain from YAML is shown disabled with
  the reason, never toggled. A button whose entity is
  missing or unavailable is disabled with the reason, and a
  failed service call shows its error on the card. With
  several tanks, **Feed shortcut belongs to** in Configure
  → Card look says which tank it is for; until that is
  picked the button shows on none of them. With one tank
  it shows there without picking.
- **Heater controller (new, not yet tested on a real heater
  controller)** — optional `climate` entity (pick it in
  Configure → Card look, or in the card editor) shown as a row
  under the temperature on the full/readings/compact cards and
  the strategy dashboard: Heating / Idle / Off / Paused, the
  heater's probe temperature next to the Seneye temperature
  with the difference, and its target (low–high range or
  single setpoint). **Heat / Pause / Off** buttons (Pause,
  Heat/cool and Auto only when the entity reports those
  modes) and target **−/+** steppers in the row, using the
  entity's own temperature step; rapid taps add up, and a
  range target steps both ends together, keeping its
  width. Turning off asks first (the confirm disappears
  after 15 seconds), so an accidental tap cannot leave the
  tank cold. With several tanks, **Heater belongs to** in
  Configure → Card look says which tank the heater is for;
  until that is picked the row and its controls show on
  none of them, so one tank's heater can never be
  controlled from another tank's card. With one tank it
  shows there without picking. Switching tank in the card
  editor clears the heater, feed and photo picks instead
  of carrying them to the new tank. The
  buttons send standard Home Assistant commands to the entity
  you picked, through your existing heater setup — Seneye
  never talks to the heater directly — so whether they take
  effect depends on that entity accepting them, which has
  not been tested on a real heater controller yet. Test
  carefully and watch the tank the first times you use them;
  if something misbehaves, open an issue with a debug log
  and diagnostics. The controller's own safeties (overheat
  cut-off, high/low alarms and the rest) stay in the
  controller. If the climate entity itself reports an
  alarm or fault, the row shows a plain **Heater alarm**
  warning beside the Seneye readings. The row is hidden until
  a heater entity is picked, and tapping it outside the
  controls opens the heater entity's own page. It is meant
  for any integration that exposes the heater as a `climate`
  entity, but that is unproven until someone tests it on
  real hardware. If the row says **unavailable**, that is
  the picked entity's own Home Assistant state — the row
  names the entity, and tapping it opens that entity's page
  so you can check it in its own integration (for example
  Tuya or Local Tuya). Seneye does not mark a heater
  unavailable itself.
  If your heater has no `climate` entity and is set up as
  separate hand-mapped pieces instead, leave the climate pick
  empty and use the hand-mapped picks beside it (Configure →
  Card look, or the card editor): an optional heater switch
  (`switch` / `input_boolean`, shown honestly as On / Off with
  On/Off controls, off asks first), probe temperature
  `sensor`, target low temperature (`number` / `input_number`
  gets steppers; a `sensor` target is display only), alarm
  `binary_sensor` (on shows the **Heater alarm** warning),
  an actively-heating `binary_sensor` or `switch` (it drives
  the row state: on shows **Heating**, off shows **Off** even
  when a smart-plug switch powering the controller stays on;
  switch off always shows **Off**), and alarm
  setpoint low/high entities (display only, shown with the
  linear thermostat gauge — blue below target, green target
  zone, red above, with the alarm/target/current
  temperatures under it — the white arrow beside the
  current temperature points up when it is higher than
  the last temperature and down when lower (a dash until
  a change has been seen; the last temperature is
  remembered across restarts) — when a target is picked). The
  On/Off controls sit in the heater row header (the lit
  button follows the same effective state), the row has a
  transparent background with a thin orange border while
  heating, and the **Probe** / **Target** / **Alarm** words
  are capitalised white with the values in their zone
  colours.
  Pick only the pieces you have; the climate pick wins when
  both are set. Controllers that report a low–high target
  range as separate entities can pick the second end as
  **Heater target high** beside the target pick — the row
  shows the range and the steppers move both ends together,
  keeping its width. A climate entity reporting only one
  end of its target range shows and steps that end. The pieces show on the shipped cards and
  strategy dashboard cards; the built-in dashboard forms
  tile only the climate pick.
- Alert strip, status section, buttons and in-card
  user-limit lines can each be turned off (each editor only
  offers the toggles its card actually renders). Turning the
  lines off hides the lines only; the alert strip and tile
  colours still judge. A reading that is not live (see the
  `live` attribute above) is never shown as a live
  out-of-limits alert (the strip says it is not judged as
  live, and its tile is not coloured as judged), and while
  maintenance is known on the strip pauses with a plain
  note instead of alerting; unknown maintenance never
  pauses it.
- **Hide header**, **Hide top border** and **Hide buttons**
  ticks in the card editor (or `hide_header: true`,
  `hide_top_border: true`, `hide_buttons: true` in YAML)
  trim a card down for single-card dashboards: no tank
  name/photo/status header row, no accent highlight along
  the top edge, and no maintenance/activate/feed button
  row. All default off, so existing cards look unchanged.
  On the graphs card, the editor's **Parameter** selector
  picks which reading (or RAW RGB / RAW Spectrum, offered
  only when they can actually render) the card opens on,
  **Graph buttons shown** ticks which parameter chips
  (Temp/pH/NH3/NH4/O2/PAR/Lux/Kelvin/Light/RGB/RAW, as
  applicable to the tank) appear, and **Hide graph
  buttons** hides the whole chip row for a one-reading
  panel (Parameter picks the one). These three are
  card-editor/YAML options (`reading:`, `hidden_readings:`,
  `hide_chip_row:`), not Configure options.
  Opening a generated-dashboard card in the editor changes
  nothing by itself: readings or sections unticked in
  Configure stay unticked until you change something.
- **Spectrum style** (full/light cards) — **Curve** (default)
  or **Horizontal B/G/R bars**, compact labelled bars instead
  of the curve (`spectrum_style: bars` in YAML). On the
  strategy dashboard the top/light card spectrum area is
  off by default (**Configure → Dashboard → Dashboard RAW
  Spectrum curve**); turning that on uses bars when its
  graph panel below already carries RAW, the curve
  otherwise. Hand-made cards keep their own tick.
- **Show min, average and max** — off by default
  (`show_stats: true` in YAML), on the full, readings,
  light, compact and graph cards: a Min/Avg/Max line under
  the history graph for the displayed 24h/7d period,
  recomputed when you switch period. RAW RGB shows one line
  per channel; the RAW Spectrum curve is current-only, so it
  has no period stats. For the strategy dashboard,
  **Configure → Graphs → Dashboard graph statistics** turns
  this on for the generated Panel/Single graph cards.
- **Language** — English (default), Auto (your Home Assistant
  language), Spanish, French, German, Italian, Portuguese, Dutch,
  Polish, Japanese or Chinese for the card labels, English
  fallback. Integration settings stay English for now.

Tiles is the default look; Rings/Gauges are opt-in.

**Card shows Configuration error / "Custom element doesn't
exist"?** Update to v0.5.31 or newer, restart Home Assistant,
then hard-refresh the browser (Ctrl/Cmd+Shift+R; in the
companion app, clear the frontend cache or force-close and
reopen) so the old cached page is dropped. Check
**Settings → Dashboards → ⋮ → Resources** lists
`/seneye-card/seneye-card.js?v=0.5.50` as a JavaScript module
— the integration adds that exact resource automatically in
storage mode and re-checks it on every setup/reload (our
resource deleted by hand is added back; duplicates under
our own `/seneye-card/` path are removed). A `seneye-card.js`
resource anywhere else — an old `/local/` copy, another
host — is never rewritten or deleted by Seneye; you get a
warning and a repair issue naming it, because an old copy
loading first can bring back the old card editor. Remove
old copies yourself in **Settings → Dashboards →
Resources**. Other resources are never touched. If your resources are in YAML
mode, add that URL by hand with type `module`. Still
broken? Pick Seneye style above as a fallback and report it
with logs.

### Dashboard settings

**Settings → Devices & services → Seneye → Configure** is
sectioned like Home Assistant's own settings. Pick a section;
each saves on its own and applies next time you open your
Seneye strategy dashboard.

| Section | Settings |
| --- | --- |
| **Dashboard** | Layout form, cards shown (status, spectrum, each reading), extra cards: out-of-limits warning, gauges, slide countdown, 30-day trends, tank compare, big spectrum, RAW Spectrum curve (off by default), show unused tanks, dashboard columns (auto / 2 / 3 / 4) |
| **Card look** | Card set (full card / card set / compact strip), accent source + colour picker, theme, preset, language, tile size, look (tiles / rings / gauges), layout, tank photo + which tank it belongs to, buttons, feed shortcut entity + which tank it belongs to, heater controller entity (or hand-mapped heater pieces) + which tank the heater belongs to — shipped-card forms only, except the photo (built-in forms show it as a picture card) and the heater climate entity (built-in forms tile it under the temperature; hand-mapped pieces show on shipped cards only) |
| **Readings** | Temperature unit, NH4 unit, light spectrum fetch, card reading tiles shown and their order |
| **Graphs** | Dashboard graph style (panel / single / off), user-limit line overlay, dashboard graph statistics (Min/Avg/Max under the generated panel/single graphs) |
| **Safety ranges** | Confirm your user limits: Reef / Freshwater / Off (numbers tweaked on the tank's device page; unconfirmed until you save a pick here) |

Card look defaults are clean: full card, English, dark theme,
no preset label with the preset accent source (neutral teal
with no preset; HA theme and custom colour are picks, not
the Configure default), medium
tiles, full layout,
every reading shown, buttons on, no photo, no feed shortcut,
no heater row.
Card look applies to the shipped-card forms on every tank:
preset, accent, theme, language, tile size, look and layout
are one pick for all tanks, not per tank — only the photo,
feed shortcut and heater are scoped to one tank with their
belongs-to picks (with several tanks they show on none
until picked; with one tank they show there). The HA
built-in Seneye style, compact and grouped forms use
Home Assistant's own cards and ignore Card look, except the
tank photo (picture card) and the heater climate entity
(tile under the temperature).
The generated top/light card RAW Spectrum curve is off by
default (**Dashboard RAW Spectrum curve** in **Dashboard**;
the panel RAW RGB/RAW graphs stay). The RAW Spectrum card
tick in **Dashboard** hides every spectrum presentation;
the website fetch itself is the RAW Spectrum toggle in
**Readings**.

More detail on the Dashboard and Graphs picks.

- **Dashboard cards shown** — the master pick: tick which
  cards show: Status, RAW Spectrum, and each reading.
  Unticking a reading hides its graph, tile, gauge, compare
  series and 30-day trend; unticking Status hides the status
  card and slide countdown; unticking RAW Spectrum hides
  every spectrum presentation (the **RAW Spectrum** option
  in Readings still controls the website fetch). The one
  exception is the out-of-limits warning: unticking a reading
  never silences its warning. Unticking everything leaves no
  reading/status/spectrum cards and no empty card shell — the
  warning and the tank photo, if picked, are all that remain.
  Sensors still exist and record history. Generic readings
  show by default and hide when everything is unticked.
  Compact built-in has no spectrum presentation unless Big
  spectrum is on.
- **Dashboard graph style** — Panel (default): one Seneye
  graph card per ticked reading under the top card, each
  showing just that reading, no buttons row, header or top
  border — a panel of equal-size graphs in the generated
  dashboard. Single: one graph card with its reading
  buttons. Off: no graphs section. Shipped-card forms only
  (Full card, Card set, Compact strip); the built-in forms
  keep their own graphs. Panel and Single replace the old
  built-in extra cards on the shipped-card forms — gauges,
  slide countdown, 30-day trends and big spectrum do not
  also show beside them, even if those toggles were left on
  from before the panel existed. Turn the graph style Off,
  or use a built-in form, to get those extras back. The
  out-of-limits warning is never removed by this pick, and
  unticking a reading removes its graph. A dashboard you
  edited yourself is never overwritten — delete it to get
  the generated one back.
- **Dashboard graph statistics** — off by default
  (**Configure → Graphs**). On adds a Min/Avg/Max line
  under each generated Panel/Single graph card, for the
  displayed 24h/7d period, recomputed when you switch
  period. RAW RGB shows one line per channel; the RAW
  Spectrum curve is current-only, so it has no period
  stats. It does not change the HA built-in forms or a
  graph card you added yourself — a hand-made card has its
  own **Show min, average and max** tick (`show_stats`).
- **Show unused tanks** — off by default (**Configure →
  Dashboard**): a clearly unused tank (no slide, and only
  placeholder values or no readings at all) is hidden from
  the strategy dashboard. On shows it marked "(unused)"
  with an explanatory note. Nothing is deleted either way,
  it appears by itself once it reports a slide or real
  readings, it never appears in Compare, and an only tank
  stays shown, marked unused.
- **Dashboard columns** — **Auto** (default), **2**, **3**
  or **4** (**Settings → Devices & services → Seneye →
  Configure → Dashboard**): how many graph cards sit side
  by side in the generated sections view. Auto shows up to
  3 across on a wide screen and fewer as it narrows, every
  panel graph the same size; on the built-in forms Auto
  keeps their stacked graphs and only an explicit 2/3/4
  puts them side by side. Strategy views are generated on
  open and cannot be drag-arranged; use these picks.
- **Dashboard range lines** — user-limit lines on all graphs
  (default) or none, on the built-in graphs and the Seneye
  card's in-card graph alike, NH3/NH4 warning lines
  included. This controls the lines only:
  **None** hides the lines but does not turn off the
  out-of-limits warning, gauges or tile colours, and your
  limit preset and tweaked numbers stay. Unconfirmed limits
  draw grey, named unconfirmed.

Extra cards, each its own on/off pick, so you can make the
dashboard the way you want. On the shipped-card forms the
Panel/Single graphs replace the gauges, slide countdown,
30-day trends and big spectrum below, even if those toggles
are on; graph style Off, or a built-in form, brings them
back. The out-of-limits warning and tank compare are not
part of that replacement — the warning is never removed.

- **Dashboard out-of-limits warning** — on by default, and
  presented exactly once per tank: the alert strip on the
  Seneye card, or a warning card at the top of each tank on
  the built-in forms (and on a card set with no alert-bearing
  card). It only appears while temperature, pH, NH3, NH4
  or O2 is outside your confirmed user limits — PAR/Lux/
  Kelvin limits and the NH3/NH4 warning zone colour tiles
  and graphs only, never this warning, so lights-off at
  night stays quiet. While everything is
  inside them it is invisible. It follows your tweaked limit
  numbers, and hiding a reading's graph or tile never hides
  its warning. While limits are unconfirmed it says so
  instead of judging; with ranges Off there is nothing to
  judge against, so no warning shows.
- **Dashboard gauges** — off by default (they repeat the reading tiles). Dial gauges for
  temperature, pH, NH3 and O2, green inside your confirmed
  user limits, amber in the NH3 warning zone, red outside.
  The
  colours follow your limit numbers on next open. Only readings ticked under
  **Dashboard cards shown** get a gauge. The gauge axis
  extends past your
  limits (temperature/pH: 60% of the limit span each side;
  NH3: 0 to twice your max, with a 0.01 floor so a max
  tweaked to 0 still has an axis; O2: 0 to 1.6× your min,
  with a 1.0 floor) as a
  display scale only so an out-of-limits needle still
  moves. Needs confirmed limits. There is no NH4 gauge:
  its scale changes with the ppb/ppm pick. On the
  shipped-card forms these only show when the graph style
  is Off (Panel/Single replace them); they always apply on
  the HA built-in forms.
- **Dashboard slide countdown** — off by default (slide life already shows on the card). A big slide
  days-left dial at the top of each tank: red at 0/expired,
  yellow 1–7 days, green 8+ — the same scheme as the card
  slide bar/ring. Needs Status ticked. Its 30-day full scale
  is an assumed slide
  life, labelled on the dial. On the shipped-card forms it
  only shows when the graph style is Off (Panel/Single
  replace it); it always applies on the HA built-in forms.
- **Dashboard 30-day trends** — off by default. 30-day trend
  graphs under the ticked readings. In Grouped they replace
  the 7-day trends instead of duplicating them. On the
  shipped-card forms they only show when the graph style is
  Off (Panel/Single replace them); they always apply on the
  HA built-in forms.
- **Dashboard tank compare** — off by default. An extra Compare
  tab with every used tank's temperature and pH on shared
  graphs (an unused tank never appears in Compare). Only
  appears when you have more than one used tank, and only for
  readings ticked under Dashboard cards shown.
- **Dashboard RAW Spectrum curve** — off by default: no
  RAW Spectrum curve (PAR / Lux curve) or B/G/R bars inside
  the generated top card / light card, because the graph
  panel below already carries RAW RGB and RAW. Turn it on
  to bring the curve/bars back in the top card. It never
  hides the RAW RGB / RAW graph cards or chips — unticking
  RAW Spectrum under Dashboard cards shown does that.
  Hand-made cards keep their own RAW Spectrum tick, a
  stored pick is honoured, and a dashboard you edited
  yourself is never overwritten.
- **Dashboard big spectrum** — off by default. Turn it on for the extra
  presentation beside it — the curve as a picture with the
  blue/green/red numbers as tiles under it, plus the B/G/R
  history graphs. On the shipped-card forms it only shows
  when the graph style is Off (Panel/Single replace it, and
  the panel already includes RAW RGB and RAW); it always
  applies on the HA built-in forms. Needs the RAW Spectrum
  card ticked under Dashboard cards and brings the spectrum
  into the Compact layouts too. The "No spectrum data yet"
  note, with the reason, shows only when there is no
  spectrum data at all to show — never beside a spectrum
  picture or RGB history that did generate, even if that
  point is stale.

### Graph ranges (your user limits)

The water and light graphs can show your user-limit lines
across them,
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
judgement is never silent), no gauges, and the safety
blueprint ignores them. That includes tanks set
up before this confirmation existed: open Safety ranges,
pick your preset, save, and judging turns on. Tweaking a
number on the device page alone does not confirm the preset.

The preset suggestions you can confirm:

- **Reef** — temperature 24–27 °C, pH 7.8–8.5,
  NH3 warning 0.02 / max 0.02 ppm, NH4 warning 0.1 /
  max 0.25 ppm, oxygen (O2) over 6.5 ppm, PAR 30–50,
  Lux 1200–3000, Kelvin 5000–7500.
- **Freshwater** — temperature 23–26 °C, pH 6.5–7.5,
  NH3 warning 0.01 / max 0.02 ppm, NH4 warning 0.05 /
  max 0.25 ppm, oxygen (O2) over 6 ppm, PAR 20–60,
  Lux 1000–4000, Kelvin 4500–6500.
- **Off** — no lines, no judging.

Only the NH3 max number (0.02 ppm) comes from Seneye — it
is Seneye's documented safe band edge. The other preset
numbers have no Seneye source; they are starting
suggestions to confirm or change for your own tank and
livestock, whatever model you have.

Lines appear on the temperature, pH, NH3, NH4, O2, PAR, Lux
and Kelvin graphs in the Seneye style and Grouped layouts
(and on the Compact temperature graph), and on the Seneye
card's in-card graph for every one of those readings. NH3
and NH4 also draw a **warning** line: green below it, amber
between warning and max, red above max. Light limits colour
the tile and graph only — below-min PAR/Lux/Kelvin at night
is lights-off, so it never raises the out-of-limits warning.
NH4 limits are set in the same unit the NH4 sensor shows
(ppb by default, or ppm if you picked it), so the setting,
the line and the graph axis always agree. Temperature limits
work the same way in your picked °C/°F: the stored limit is
canonical Celsius and Home Assistant converts the reading,
the line and the setting once, so comparisons are always
same-unit. Tweaks stored in an older entry's options are
honoured on setup (a newer device-page tweak wins).

Want different numbers? Each line is a short-named setting
on the tank's device page (**Temp min limit**, **NH3
warning**, **PAR max limit**, and so on, under
Configuration).
Change it there and the graph line moves. Your tweaks survive
restarts and confirming the same preset; picking a different
preset in the options resets every line to that preset. A
restored min/max pair is judged jointly: a valid pair
shifted wholly above or below the preset is kept whole,
while an inverted pair (min at or above max) is rejected
instead of reading backwards or half-applying.

Good to know:

- Home Assistant's built-in graph card cannot draw shaded
  bands, so on the built-in forms your limits are lines
  only (Your limit min in green, Your limit max in red,
  Your warning in orange; grey Unconfirmed lines while
  unconfirmed). The bundled Seneye
  cards shade their in-card graphs by value against your
  limits — dodger blue below min, green inside, amber in
  the warning zone, red above max — with the same dashed
  limit lines over the shading.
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
- Seneye never creates, edits or deletes a dashboard. The
  strategy dashboard you added regenerates its views from
  your stored picks — feed, heater and custom entities
  included — every time you open it, so entity renames and
  option changes show on next open. Deleting it stays
  deleted. Pick **None** under **Configure → Dashboard**
  and it shows a plain notice instead of views.
- A `seneye-card.js` dashboard resource outside Seneye's own
  `/seneye-card/` path is left exactly as it is and surfaced
  as a repair issue; remove old copies yourself.

### RAW Spectrum (blue/green/red curve)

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
  RAW Spectrum (Lux) and no PAR graph is made up from it.
- The spectrum curve in-card on the full and light Seneye
  cards (with how long ago the point was measured), and as
  a **RAW Spectrum (PAR)** / **RAW Spectrum (Lux)** curve picture on
  the HA built-in forms — points ordered blue, green, red
  at exactly the percentages Seneye reports. **Dashboard
  big spectrum** (off by default) adds the picture +
  B/G/R tiles + RGB history beside the in-card curve and
  brings the spectrum into the Compact layouts when the
  graph style is Off or on a built-in form (Panel/Single
  replace that extra on the shipped-card forms, and the
  panel already includes RAW RGB and RAW); leave it off
  for the in-card curve only. The "No spectrum data yet"
  note, with the reason, shows only when there is no
  spectrum data at all to show, instead of hiding the
  section — never beside a spectrum picture or RGB history
  that did generate, even if that point is stale. Hand-made
  cards can turn the in-card curve off with the editor's
  **RAW Spectrum graph** tick (or `show_spectrum: false`
  in YAML); on the graph card that same tick hides the
  **RAW** chip, which otherwise shows this curve in the
  graphs card beside the RGB history chip. A graphs card
  saved before the RAW chip existed (no spectrum entities
  in its config) picks the spectrum sensors up from the
  same tank automatically, so the RAW and RGB chips appear
  without rebuilding the card — unless the RAW Spectrum
  tick is off.
- When the seneye.me board exposes **both** PAR and Lux
  widgets, only **one** spectrum graph is shown — the PAR
  one on a Reef, since both widgets report the same B/G/R
  percentages. A Home or Pond (Lux only) shows the RAW
  Spectrum (Lux). There is only **one RAW RGB sensor set**:
  on a Reef the separate **Lux light red / green / blue**
  sensors and the RAW Spectrum (Lux) picture entity were
  removed in v0.5.19 (both widgets report the same
  percentages), and upgrading removes those duplicate
  entities from the device page. If you put the old Lux
  sensors on a hand-made dashboard, point those cards at
  the PAR light red / green / blue sensors instead. A
  Home/Pond keeps its Lux set as its only spectrum.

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
and grow from when the sensors first record. In the Seneye
graph card each channel's line and dots are coloured to
match (red, green, blue — chip, header and legend dots
too), the RAW RGB view carries the same little "i"
spectrum disclaimer as RAW, the lines break across outages
and very long missing stretches instead of interpolating
(shorter silent stretches hold the last value flat), and a
reported 0 (lights off) is drawn as a real point. The seneye.me
widget payloads carry older points, but the integration
keeps only the latest fresh point and does not import the
older ones, so a brand-new graph fills in over the first
hours instead of arriving backfilled.

Pick it in **Settings → Devices & services → Seneye → Configure
→ Readings → RAW Spectrum**. It is **on by default**, but only tanks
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
import links below are pinned to the **v0.5.50 release** — use
the blueprint from the same release as your installed
integration (change the tag in the URL to your version);
importing from `main` gets unreleased work that may not match
your installed integration:

[![Open your Home Assistant instance and show the blueprint import dialog with a specific blueprint pre-filled.](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fraw.githubusercontent.com%2Fkrisrice1990-alt%2Fseneye%2Fv0.5.60%2Fblueprints%2Fautomation%2Fkrisrice1990-alt%2Fseneye_safety.yaml)

Or import it by hand: **Settings → Automations & scenes →
Blueprints → Import blueprint**, paste
`https://raw.githubusercontent.com/krisrice1990-alt/seneye/v0.5.60/blueprints/automation/krisrice1990-alt/seneye_safety.yaml`

Pick the tank's temperature, pH, NH3 and O2 sensors, the
user-limit number settings from its device page (**Temp
min limit** and so on — the same numbers that draw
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
- **Stale readings are not judged as live** — a reading whose
  `live` attribute is false (stale experiment or disconnected
  monitor) raises no limit alert and cuts no switch; the
  stale/disconnected problem alert itself still fires.
- **Maintenance aware** — while Seneye maintenance mode is on,
  normal alerts pause and their text is left out of urgent
  messages too. The heater cutoff never pauses, and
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

Honest catch: the blueprint is structure-tested, not yet
proven live on a real tank. Test it once with a confirmed
user limit you can cross on purpose (for example set
Temp max limit below the current
temperature, watch the alert arrive, then put it back)
before trusting the heater cutoff with livestock.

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

The integration has its own debug logger — no Home Assistant
debug logging hunt:

1. **Settings → Devices & services → Seneye → Configure →
   Readings → Debug logger** — turn it **on** and save
2. Wait two polls (about 10 minutes) with the problem
   happening — for example lights off
3. Back on the Seneye page, three-dot menu → **Download
   diagnostics**
4. Attach that file to a GitHub issue
5. Turn **Debug logger** back **off** in Configure → Readings

While on, recent polls and spectrum fetches are captured
into diagnostics: the raw answers Seneye sent, the parsed
readings (including raw red/green/blue percentages and when
they were measured), and any errors. The capture is bounded
(last 20 entries), lives in memory only, and is cleared on
restart/reload; turning the logger off keeps it until then.
Diagnostics also always carries the current raw B/G/R
percentages, logger on or off.

Your password is never written to the log, and the diagnostics
file has your email and password removed, along with tokens,
device/board ids, tank names and slide serials. It states
where credentials live (the config entry). The diagnostics
tool also lists the field names Seneye sent for each device,
names only, so missing readings can be found.
Check the file before posting anyway, as with any log.

Home Assistant's own debug logging (three-dot menu →
**Enable debug logging**) still works too if asked for it.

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
- **Removed and re-added the integration** — setup starts from
  the login form; there is no saved-settings restore. Your
  options and tweaked user limits do not come back, so check
  **Configure** (dashboard, card look, safety ranges) after
  re-adding. Entities and their history are matched back up
  by Home Assistant as usual.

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
header. Credentials are stored in the config entry and are
never logged.

The two controls write to Seneye's cloud API: slide activation
sends the slide code, and maintenance toggles maintenance mode.
If Seneye rejects a write's login form, the other login forms
and device routes the readings use are tried in turn, and the
diagnostics download lists each attempt. Nothing else on your
Seneye account is changed.

RAW Spectrum (when on) additionally logs in to seneye.me the
same way a browser does and reads the dashboard widget data
that carries the red/green/blue percentages. It is read-only,
fetched at most every 30 minutes in the background, and fully
isolated: any website failure only makes the spectrum entities
unavailable.

## Support

- Issues and test reports (logs welcome):
  https://github.com/krisrice1990-alt/seneye/issues
