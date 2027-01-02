/*
 * Seneye cards — custom Lovelace card set shipped with the
 * Seneye integration. Vanilla custom elements, no build step,
 * no external requests. One file, six cards sharing the same
 * config, customization, language, theme, accent and preset:
 *   custom:seneye-card           full card (everything)
 *   custom:seneye-readings-card  reading tiles only
 *   custom:seneye-light-card     PAR/Lux/Kelvin + spectrum curve
 *   custom:seneye-status-card    status, slide, problems, buttons
 *   custom:seneye-compact-card   one-line strip
 *   custom:seneye-graph-card     24h graph, reading picker
 *   strategy type custom:seneye  dashboard the user adds;
 *                                views generated on open
 * Each has its own visual editor (entity pickers for every
 * entity the card reads, auto-filled from Seneye entities)
 * and a stub config for the card picker preview (the
 * live Seneye tank is auto-picked into it, so the
 * preview shows that tank's real readings, never
 * sample readings).
 *
 * Config (the strategy dashboard fills this in for you):
 *   type: custom:seneye-card
 *   name: Reef Tank            (optional)
 *   entities:                  (key -> entity_id map)
 *     temperature: sensor.reef_temperature
 *     ph: sensor.reef_ph
 *     nh3 / nh4 / o2 / light / lux / par / kelvin
 *     status / slide_days_left / slide_expires / last_reading
 *     disconnected / out_of_water / wrong_slide /
 *       slide_expired / stale_readings   (problem sensors)
 *     temperature_safe_min / temperature_safe_max /
 *       ph_safe_min / ph_safe_max / nh3_warning /
 *       nh3_safe_max / nh4_warning / nh4_safe_max /
 *       o2_safe_min / par_safe_min / par_safe_max /
 *       lux_safe_min / lux_safe_max / kelvin_safe_min /
 *       kelvin_safe_max   (user-limit lines; NH3/NH4
 *       warning = amber zone below the max; light limits
 *       colour tiles/graphs only, never the alert strip)
 *     light_red / light_green / light_blue        (spectrum;
 *                               titled by its source widget)
 *     lux_light_red / lux_light_green / lux_light_blue
 *   show_alert: true           (out-of-limits strip, default on;
 *                               full/readings/compact only —
 *                               the status card never duplicates
 *                               it. A reading/limit that cannot
 *                               be checked, or limits that are
 *                               unconfirmed, say so, never an
 *                               implied in-range all-clear.
 *                               Stale/disconnected readings
 *                               (live: false) never banner as
 *                               live, and maintenance on pauses
 *                               the strip with a plain note)
 *   show_status: true          (status pill / slide / problems,
 *                               default on; full/status/compact.
 *                               The strategy dashboard sets it
 *                               false when Status is unticked,
 *                               so hidden stays hidden instead
 *                               of a not-set-up placeholder)
 *   show_spectrum: true        (spectrum curve, default on;
 *                               full + light cards, and the
 *                               RAW chip on the graph card)
 *   spectrum_style: curve|bars (full/light spectrum area:
 *                               curve default; bars = compact
 *                               horizontal B/G/R bars — the
 *                               strategy dashboard top card
 *                               uses bars when its graph panel
 *                               below already carries RAW)
 *   show_range_lines: true     (user-limit lines on the
 *                               in-card graph, default on;
 *                               false hides the lines only,
 *                               the alert strip/tile colours
 *                               still judge. The generated
 *                               dashboard sets it from the
 *                               range-lines pick)
 *   graph_style: raw|smooth    (history graph line: raw
 *                               default = square steps,
 *                               each reported value held
 *                               flat until the next report;
 *                               smooth = curved line through
 *                               the reported points only.
 *                               Outage gaps still break the
 *                               line either way)
 *   graph_fit_limits: false    (graph axis fits the limit
 *                               lines instead of only the
 *                               readings; the Fit toggle on
 *                               the graph switches live,
 *                               default fit-to-readings)
 *   show_bar_gauge: false      (linear bar gauge above
 *                               the history graph, below
 *                               the reading; same bands
 *                               as the gauges)
 *   show_stats: false          (Min / Avg / Max under the
 *                               history graph for the
 *                               displayed period, default
 *                               off; RAW RGB shows one
 *                               line per channel, the
 *                               current-only RAW Spectrum
 *                               curve has no period stats)
 *   hide_stats_unit: false     (drop the unit from the
 *                               Min / Avg / Max line, for
 *                               narrow cast dashboards)
 *   graph_span_hours: 24       (graph opens on this span:
 *                               6, 12, 24, 72, 168 or 336;
 *                               the range picker gains a
 *                               button for a custom span)
 *   hidden_graph_buttons: []   (graph control buttons to
 *                               hide, ticked in the editor:
 *                               hx, fit_limits, range_6,
 *                               range_12, range_24,
 *                               range_72, range_168,
 *                               range_336)
 *   Generic readings (keys Seneye reports that this card
 *   does not know) in the entity map render as plain tiles
 *   named from the key, no unit invented.
 *   A saved demo: true from an older version is ignored
 *   and dropped on the next editor save: there is no demo
 *   mode and no sample data. With no entities picked the
 *   card shows placeholders saying so.
 *   model: reef|home|pond      (strategy dashboard sets it;
 *                               Reef has PAR/Lux/Kelvin and
 *                               no Light, Home/Pond have
 *                               Light and no PAR, lux/kelvin
 *                               only when that tank reports
 *                               them — unsupported metrics are
 *                               never offered or shown)
 *   Customization (all optional, defaults clean):
 *   readings: [temperature, ph, o2]  pick + order of tiles;
 *                               readings: [] is honoured (no
 *                               tiles), never turned back on
 *   tile_size: small|medium|large    (default medium)
 *   look: tiles|rings|gauges         (default tiles, unchanged;
 *                                     rings = coloured ring per
 *                                     reading, gauges = value in
 *                                     the middle. Design inspired
 *                                     by Elwinmage's ha-reef-card
 *                                     (MIT), used with permission;
 *                                     this code is our own)
 *   accent: "#26a69a" | "theme"      (no accent key: neutral
 *                                     teal, or a chosen preset
 *                                     colour; "theme" follows
 *                                     the HA theme live — its
 *                                     primary colour only on
 *                                     selected buttons/chips/
 *                                     toggles, its card border
 *                                     colour for the card, top
 *                                     and graph borders and
 *                                     dividers, neutral theme
 *                                     surfaces elsewhere. A
 *                                     brand-new hand-made card
 *                                     starts on "theme"; saved
 *                                     cards keep their look)
 *   theme: auto|dark|light           (default auto = HA theme)
 *   preset: none|reef|freshwater|pond (default none: no
 *                                     preset label is shown for
 *                                     a tank nobody labelled)
 *   photo: https://.../tank.jpg      (header photo URL)
 *   layout: full|compact             (default full)
 *   feed_entity: button.feeder       (optional shortcut button;
 *                               only button/switch/input_boolean/
 *                               script/timer — anything else is
 *                               shown disabled with the reason,
 *                               never toggled on spec)
 *   feed_label: Feed                 (optional)
 *   heater_entity: climate.heater    (optional heater
 *                               controller row on the full /
 *                               readings / compact cards,
 *                               below the tiles/strip and
 *                               above the spectrum/buttons;
 *                               only a climate entity —
 *                               anything else is shown
 *                               disabled with the reason and
 *                               is never controlled. Mode
 *                               (Heat/Pause/Off) and target
 *                               steppers forward to that
 *                               entity through your existing
 *                               heater setup; the
 *                               controller's own safeties
 *                               stay in the controller.
 *                               Turning off asks first (the
 *                               confirm expires after 15s).
 *                               Heat/cool and Auto buttons
 *                               show when the entity reports
 *                               those modes; steppers use the
 *                               entity's own target_temp_step
 *                               and rapid taps accumulate.
 *                               Tapping the row outside the
 *                               controls opens its more-info.
 *                               An alarm/fault the climate
 *                               entity itself exposes is
 *                               shown as a plain warning)
 *   heater_switch_entity: switch.heater   (hand-mapped
 *   heater_probe_entity: sensor.probe     heater pieces,
 *   heater_target_entity: number.target   used only when
 *   heater_alarm_entity: binary_sensor.alarm  no climate
 *                               heater_entity is picked:
 *                               switch shown honestly as
 *                               On/Off, probe + target
 *                               temperatures, alarm on =
 *                               Heater alarm warning.
 *                               Switch On/Off (off asks
 *                               first) and a number target
 *                               stepper forward to those
 *                               pieces; a sensor target,
 *                               probe and alarm are display
 *                               only)
 *   show_buttons: true               (maintenance/activate/feed)
 *   hide_header: false               (hide name/photo/status
 *                               header row, all cards)
 *   hide_top_border: false           (hide accent top border)
 *   hide_buttons: false              (hide maintenance/
 *                               activate/feed buttons;
 *                               same as show_buttons: false)
 *   language: en|auto|es|fr|de|it|pt|nl|pl|ja|zh
 *                                     (default en; auto = HA language,
 *                                      English fallback)
 *   entities may also carry maintenance_switch + activate_slide.
 *   device_id: <HA device id>  (editor device picker; fills
 *                             entities from that device.
 *                             At render time a configured
 *                             entity that no longer exists
 *                             (renamed in HA) is re-resolved
 *                             from this device, so the card
 *                             keeps showing the tank)
 *   cleared_entities: [ph]   (pickers the user cleared on
 *                             purpose; auto-fill leaves them
 *                             empty, across editor reopens)
 *   seneye_generated: true (generated-dashboard card: the
 *                               editor never auto-fills or
 *                               rewrites it on open; dropped
 *                               on the first user change)
 *   reading: temperature   (graph card Parameter selector:
 *                               which reading to graph;
 *                               a picked reading that is missing
 *                               shows its own placeholder, a
 *                               different reading is never
 *                               substituted for it)
 *   hidden_readings: [ph, rgb]  (graph card only: chips to
 *                               hide — temperature/ph/nh3/
 *                               nh4/o2/par/lux/kelvin/light/
 *                               rgb/raw, plus generic keys;
 *                               default [] = every applicable
 *                               chip shown. If the Parameter
 *                               pick is hidden, the first
 *                               shown chip graphs instead;
 *                               hiding every chip shows a
 *                               note, no graph)
 *   hide_chip_row: false   (graph card only: hide the whole
 *                               chip row for a one-reading
 *                               panel; the Parameter selector
 *                               picks the one reading, even
 *                               if it is also in
 *                               hidden_readings)
 *   Tap a tile for its 24h graph in-card (user-limit lines;
 *   unconfirmed suggestions draw grey and judge nothing).
 *
 * Spectrum graph: a curve through Seneye's three reported
 * B/G/R percentages, ordered blue, green, red, each point
 * at exactly its reported %, anchored at 0 at the graph
 * edges at the blue/red values and shaded underneath.
 * Seneye sends no wavelength data; the curve only connects
 * those reported points and is not a measured wavelength
 * spectrum.
 */

const WATER = [
  ["temperature", "Temperature", "🌡"],
  ["ph", "pH", "🧪"],
  ["nh3", "Ammonia NH3", "☣"],
  ["nh4", "Ammonium NH4", "⚗"],
  ["o2", "Oxygen O2", "🫧"],
];
const LIGHT = [
  ["par", "PAR", "☀"],
  ["lux", "Lux", "💡"],
  ["kelvin", "Kelvin", "🎨"],
  ["light", "Light", "🔆"],
];
const PROBLEMS = [
  ["disconnected", "Disconnected"],
  ["out_of_water", "Out of water"],
  ["wrong_slide", "Wrong slide"],
  ["slide_expired", "Slide expired"],
  ["stale_readings", "Stale readings"],
];
// Reading -> user-limit entity keys. Warning (NH3/NH4
// only) is the amber zone between warning and max.
const RANGES = {
  temperature: { min: "temperature_safe_min",
    max: "temperature_safe_max" },
  ph: { min: "ph_safe_min", max: "ph_safe_max" },
  nh3: { warning: "nh3_warning", max: "nh3_safe_max" },
  nh4: { warning: "nh4_warning", max: "nh4_safe_max" },
  o2: { min: "o2_safe_min" },
  par: { min: "par_safe_min", max: "par_safe_max" },
  lux: { min: "lux_safe_min", max: "lux_safe_max" },
  kelvin: { min: "kelvin_safe_min", max: "kelvin_safe_max" },
};
// Readings whose breach raises the alert strip: water
// only. Light below min at night is lights-off, and a
// warning-zone NH3/NH4 is amber, not an alarm.
const ALERT_KEYS = ["temperature", "ph", "nh3", "nh4", "o2"];
const ALL_READINGS = [...WATER, ...LIGHT];
const PRESETS = {
  reef: { label: "Reef", icon: "🐠", accent: "#26a69a" },
  freshwater: { label: "Freshwater", icon: "🐟", accent: "#66bb6a" },
  pond: { label: "Pond", icon: "🦆", accent: "#42a5f5" },
};
// No preset picked: neutral icon/accent, no preset label.
// Never a Reef fallback on a tank nobody labelled.
const NO_PRESET = { label: null, icon: "💧", accent: "#26a69a" };
const TITLES = Object.fromEntries(
  [...WATER, ...LIGHT].map(([key, title]) => [key, title])
);

// Editor entity pickers: [config key, label, domains, name
// suffixes used to auto-fill from Seneye entities]. Every key
// a card reads gets a picker in that card's editor, so a
// hand-made card is usable from the UI alone, no YAML.
const ENTITY_FIELDS = {
  water: [
    ["temperature", "Temperature entity", ["sensor"], ["temperature"]],
    ["ph", "pH entity", ["sensor"], ["ph"]],
    ["nh3", "Ammonia NH3 entity", ["sensor"], ["nh3", "ammonia_nh3"]],
    ["nh4", "Ammonium NH4 entity", ["sensor"], ["nh4", "ammonium_nh4"]],
    ["o2", "Oxygen O2 entity", ["sensor"], ["o2", "oxygen_o2"]],
  ],
  light: [
    ["par", "PAR entity", ["sensor"], ["par"]],
    ["lux", "Lux entity", ["sensor"], ["lux"]],
    ["kelvin", "Kelvin entity", ["sensor"], ["kelvin"]],
    ["light", "Light entity", ["sensor"], ["light"]],
    ["light_red", "RAW Spectrum red entity (PAR or Lux, as reported)", ["sensor"], ["light_red"]],
    ["light_green", "RAW Spectrum green entity (PAR or Lux, as reported)", ["sensor"], ["light_green"]],
    ["light_blue", "RAW Spectrum blue entity (PAR or Lux, as reported)", ["sensor"], ["light_blue"]],
    ["lux_light_red", "RAW Spectrum (Lux) red entity", ["sensor"], ["lux_light_red"]],
    ["lux_light_green", "RAW Spectrum (Lux) green entity", ["sensor"], ["lux_light_green"]],
    ["lux_light_blue", "RAW Spectrum (Lux) blue entity", ["sensor"], ["lux_light_blue"]],
  ],
  // Limit suffixes include the real entity names: the
  // entities are named e.g. "PAR min limit", so their ids
  // end _par_min_limit (or _par_min_limit_unconfirmed when
  // created while unconfirmed), never _par_safe_min. The
  // *_safe_* forms stay for hand-renamed entities. Without
  // the name forms, limit entities added in a later version
  // never auto-filled on cards saved before they existed.
  ranges: [
    ["temperature_safe_min", "Temp min limit entity", ["sensor", "number"], ["temperature_safe_min", "temperature_safe_min_setting", "temp_min_limit", "temp_min_limit_unconfirmed", "temperature_min_limit", "temperature_min_limit_unconfirmed"]],
    ["temperature_safe_max", "Temp max limit entity", ["sensor", "number"], ["temperature_safe_max", "temperature_safe_max_setting", "temp_max_limit", "temp_max_limit_unconfirmed", "temperature_max_limit", "temperature_max_limit_unconfirmed"]],
    ["ph_safe_min", "pH min limit entity", ["sensor", "number"], ["ph_safe_min", "ph_safe_min_setting", "ph_min_limit", "ph_min_limit_unconfirmed"]],
    ["ph_safe_max", "pH max limit entity", ["sensor", "number"], ["ph_safe_max", "ph_safe_max_setting", "ph_max_limit", "ph_max_limit_unconfirmed"]],
    ["nh3_warning", "NH3 warning entity", ["sensor", "number"], ["nh3_warning", "nh3_warning_setting", "nh3_warning_unconfirmed"]],
    ["nh3_safe_max", "NH3 max limit entity", ["sensor", "number"], ["nh3_safe_max", "nh3_safe_max_setting", "nh3_max_limit", "nh3_max_limit_unconfirmed"]],
    ["nh4_warning", "NH4 warning entity", ["sensor", "number"], ["nh4_warning", "nh4_warning_setting", "nh4_warning_unconfirmed"]],
    ["nh4_safe_max", "NH4 max limit entity", ["sensor", "number"], ["nh4_safe_max", "nh4_safe_max_setting", "nh4_max_limit", "nh4_max_limit_unconfirmed"]],
    ["o2_safe_min", "O2 min limit entity", ["sensor", "number"], ["o2_safe_min", "o2_safe_min_setting", "o2_min_limit", "o2_min_limit_unconfirmed"]],
    ["par_safe_min", "PAR min limit entity", ["sensor", "number"], ["par_safe_min", "par_safe_min_setting", "par_min_limit", "par_min_limit_unconfirmed"]],
    ["par_safe_max", "PAR max limit entity", ["sensor", "number"], ["par_safe_max", "par_safe_max_setting", "par_max_limit", "par_max_limit_unconfirmed"]],
    ["lux_safe_min", "Lux min limit entity", ["sensor", "number"], ["lux_safe_min", "lux_safe_min_setting", "lux_min_limit", "lux_min_limit_unconfirmed"]],
    ["lux_safe_max", "Lux max limit entity", ["sensor", "number"], ["lux_safe_max", "lux_safe_max_setting", "lux_max_limit", "lux_max_limit_unconfirmed"]],
    ["kelvin_safe_min", "Kelvin min limit entity", ["sensor", "number"], ["kelvin_safe_min", "kelvin_safe_min_setting", "kelvin_min_limit", "kelvin_min_limit_unconfirmed"]],
    ["kelvin_safe_max", "Kelvin max limit entity", ["sensor", "number"], ["kelvin_safe_max", "kelvin_safe_max_setting", "kelvin_max_limit", "kelvin_max_limit_unconfirmed"]],
  ],
  status: [
    ["status", "Status entity", ["sensor"], ["status"]],
    ["slide_serial", "Slide serial entity", ["sensor"], ["slide_serial"]],
    ["slide_days_left", "Slide days left entity", ["sensor"], ["slide_days_left"]],
    ["slide_expires", "Slide expires entity", ["sensor"], ["slide_expires"]],
    ["last_reading", "Last reading entity", ["sensor"], ["last_reading"]],
    ["disconnected", "Disconnected problem entity", ["binary_sensor"], ["disconnected"]],
    ["out_of_water", "Out of water problem entity", ["binary_sensor"], ["out_of_water"]],
    ["wrong_slide", "Wrong slide problem entity", ["binary_sensor"], ["wrong_slide"]],
    ["slide_expired", "Slide expired problem entity", ["binary_sensor"], ["slide_expired"]],
    ["stale_readings", "Stale readings problem entity", ["binary_sensor"], ["stale_readings"]],
  ],
  buttons: [
    ["maintenance_switch", "Maintenance switch entity", ["switch"], ["maintenance", "maintenance_switch"]],
    ["activate_slide", "Activate slide entity", ["text"], ["activate_slide"]],
  ],
};
const ALL_ENTITY_FIELDS = Object.values(ENTITY_FIELDS).flat();
const ENTITY_FIELD_BY_KEY = Object.fromEntries(
  ALL_ENTITY_FIELDS.map((field) => [field[0], field]));
const groupKeys = (group) => ENTITY_FIELDS[group].map(([key]) => key);
// Exactly the entities each card kind renders — no picker for
// something that never shows (compact has no buttons, so no
// maintenance/activate pickers; it reads only the status
// entity for its pill), and no rendered entity without a
// picker. The editor also prunes saved entities to this set.
const EDITOR_ENTITY_KEYS = {
  full: [...groupKeys("water"), ...groupKeys("light"),
    ...groupKeys("ranges"), ...groupKeys("status"),
    ...groupKeys("buttons")],
  readings: [...groupKeys("water"), ...groupKeys("light"),
    ...groupKeys("ranges")],
  light: [...groupKeys("light"),
    "par_safe_min", "par_safe_max", "lux_safe_min",
    "lux_safe_max", "kelvin_safe_min", "kelvin_safe_max"],
  status: [...groupKeys("status"), ...groupKeys("buttons")],
  compact: [...groupKeys("water"), ...groupKeys("light"),
    ...groupKeys("ranges"), "status"],
  graph: [...groupKeys("water"), ...groupKeys("light"),
    ...groupKeys("ranges")],
};
// Keep in step with const.py VERSION / manifest.json. Shown
// in the editor footer so a stale cached card file (old
// editor, no entity pickers) is identifiable at a glance.
const SENEYE_CARD_VERSION = "0.5.60";

// Heater current-temperature arrow memory (reporter
// 2027-01-02, "Arrow looks unchanged"): the track must
// survive card-element recreation (HA restart for an
// update, dashboard reopen, a second card instance), so
// it lives at module level and in localStorage, keyed by
// probe entity + shown unit. First sighting is neutral
// ("–"), never a fabricated up arrow identical to the
// old hardcoded one; the compared value is rounded to
// the displayed 0.1 so invisible jitter cannot flip it.
const SENEYE_HEATER_ARROW_MEMORY = new Map();
function seneyeHeaterTempArrow(value, sourceId, unit) {
  const rounded = Math.round(Number(value) * 10) / 10;
  if (!Number.isFinite(rounded)) return "–";
  const key = `${sourceId || "seneye-temperature"}|` +
    `${String(unit || "").trim().toLowerCase()}`;
  const storageKey = `seneye-heater-temp-arrow:v1:${key}`;
  let track = SENEYE_HEATER_ARROW_MEMORY.get(key) || null;
  if (!track) {
    try {
      const raw = globalThis.localStorage
        ?.getItem(storageKey);
      const parsed = raw ? JSON.parse(raw) : null;
      if (parsed && Number.isFinite(Number(parsed.value)) &&
          ["▲", "▼", "–"].includes(parsed.arrow)) {
        track = { value: Number(parsed.value),
                  arrow: parsed.arrow };
      }
    } catch (err) { /* storage unavailable: memory only */ }
  }
  if (!track) {
    track = { value: rounded, arrow: "–" };
  } else if (rounded !== track.value) {
    track = { value: rounded,
              arrow: rounded > track.value ? "▲" : "▼" };
  }
  SENEYE_HEATER_ARROW_MEMORY.set(key, track);
  try {
    globalThis.localStorage?.setItem(
      storageKey, JSON.stringify(track));
  } catch (err) { /* storage unavailable: memory only */ }
  return track.arrow;
}
// Generic readings: entity-map keys this card does not know
// are readings Seneye reported under a new key. They render
// as plain tiles named from the key; no unit or limit is
// invented for them.
const KNOWN_ENTITY_KEYS = new Set([
  ...ALL_ENTITY_FIELDS.map(([key]) => key),
  "spectrum_curve", "lux_spectrum_curve",
]);
function seneyeGenericTitle(key) {
  const title = String(key).replace(/[_-]+/g, " ").trim()
    .replace(/\b\w/g, (c) => c.toUpperCase());
  return title || String(key);
}
function seneyeIsGenericKey(key) {
  // An absent pick is not a generic reading: without this
  // guard _graphReading() returned undefined for a graph
  // card with no reading in config, so no pill was active
  // and the panel sat on Loading forever.
  return typeof key === "string" && key !== "" &&
    !Object.hasOwn(TITLES, key) &&
    !KNOWN_ENTITY_KEYS.has(key);
}
function seneyeReadingRow(key) {
  return ALL_READINGS.find(([k]) => k === key) ||
    [key, seneyeGenericTitle(key), "📟"];
}
function seneyeGenericKeys(entities) {
  return Object.keys(entities || {})
    .filter((key) => seneyeIsGenericKey(key) && entities[key])
    .sort();
}
// Feed shortcut: only domains with one obvious safe service.
// Anything else from YAML (lock, alarm, cover, sensor, ...)
// is never toggled on spec — the button shows disabled with
// the reason. Script is turn_on (start it), not toggle
// (which could stop a running feed script).
const FEED_SERVICES = {
  button: "press",
  switch: "toggle",
  input_boolean: "toggle",
  script: "turn_on",
  timer: "start",
};
const FEED_DOMAINS = Object.keys(FEED_SERVICES);
// Hand-mapped heater pieces (no climate entity): config key,
// editor label, accepted domains. The climate pick wins
// when both are set.
const HEATER_PIECE_FIELDS = [
  ["heater_switch_entity",
    "Heater switch entity (optional, hand-mapped)",
    ["switch", "input_boolean"]],
  ["heater_probe_entity",
    "Heater probe temperature entity (optional, hand-mapped)",
    ["sensor"]],
  ["heater_target_entity",
    "Heater target low temperature entity (optional, hand-mapped)",
    ["sensor", "number", "input_number"]],
  ["heater_target_high_entity",
    "Heater target high temperature entity (optional, hand-mapped)",
    ["sensor", "number", "input_number"]],
  ["heater_alarm_entity",
    "Heater alarm entity (optional, hand-mapped)",
    ["binary_sensor"]],
  ["heater_heating_entity",
    "Heater actively heating entity (optional, hand-mapped)",
    ["binary_sensor", "switch", "input_boolean"]],
  ["heater_alarm_low_entity",
    "Heater alarm setpoint low entity (optional, hand-mapped)",
    ["sensor", "number", "input_number"]],
  ["heater_alarm_high_entity",
    "Heater alarm setpoint high entity (optional, hand-mapped)",
    ["sensor", "number", "input_number"]],
];

// Model metric sets (reporter-confirmed live): Reef reports
// PAR/Lux/Kelvin and has no Light reading; Home/Pond report
// Light and have no PAR. Lux/Kelvin on Home/Pond count only
// when that tank actually reports them, so they are never
// offered on spec: the standard hidden entities exist up
// front, and existence is not a report. Unknown model = no
// filter (a hand-made card with no device picked yet).
function seneyeModelKey(value) {
  const text = String(value ?? "").trim().toLowerCase();
  if (text === "3" || text.includes("reef")) return "reef";
  if (text === "2" || text.includes("pond")) return "pond";
  if (text === "1" || text.includes("home")) return "home";
  return null;
}

function seneyeSupportedKey(model, key, reported) {
  if (!model) return true;
  const has = (k) => !!reported?.has?.(k);
  if (model === "reef") return key !== "light";
  // Home/Pond: no PAR and no PUR, ever (PUR is a Reef light
  // reading; a generic pur tile/picker never shows here).
  // The light_red/green/blue spectrum entities on a
  // Home/Pond are its Lux spectrum (the primary spectrum
  // widget is LUX when PAR is absent), so they stay —
  // labelled Lux, never PAR (see _spectrum). The distinct
  // lux_light_* set is a second Lux spectrum beside a PAR
  // primary, so on Home/Pond it counts only when those
  // channels themselves were actually reported, never just
  // because Lux was.
  if (key === "par" || key === "pur") return false;
  if (key === "lux" || key === "kelvin") return has(key);
  if (key.startsWith("lux_light_")) return has(key);
  return true;
}

// Was this reading actually reported, from its real HA
// state/attributes? A standard entity created hidden up
// front sits unavailable (never reported) or unknown with
// no reading attributes; that existence proves nothing. A
// real value proves it, and so do the attributes only a
// reported reading carries (Kelvin in darkness is 0
// with its kelvin_note). The
// status entity's reported_readings attribute lists the
// keys Seneye's payload actually carried, so a reported
// Lux whose sensor is unavailable while the monitor is
// disconnected still counts as reported.
const SENEYE_REPORTED_ATTRS = [
  "trend", "avg", "max_value", "critical_in", "advises",
  "kelvin_note", "widget", "measured_at", "fetched_at",
  "kelvin_colour", "last_experiment", "reading_age_minutes",
];
function seneyeStateReported(state) {
  if (!state) return false;
  const raw = String(state.state ?? "").trim();
  if (raw && raw !== "unknown" && raw !== "unavailable") {
    return true;
  }
  const attrs = state.attributes || {};
  return SENEYE_REPORTED_ATTRS.some((key) => {
    const value = attrs[key];
    return value !== undefined && value !== null &&
      value !== "" &&
      !(Array.isArray(value) && !value.length);
  });
}
function seneyeReportedFromStates(hass, entityIds) {
  const reported = new Set();
  const states = hass?.states || {};
  for (const entityId of entityIds || []) {
    const list = states[entityId]?.attributes
      ?.reported_readings;
    if (Array.isArray(list)) {
      for (const key of list) {
        if (typeof key === "string" && key) {
          reported.add(key.trim().toLowerCase());
        }
      }
    }
  }
  return reported;
}

// Seneye devices from the entity/device registries HA hands
// the frontend (hass.entities: entity_id -> {platform,
// device_id}; hass.devices: device_id -> {name, name_by_user,
// model}). Picking a device fills every entity field from
// that device, so a two-tank setup picks the tank once
// instead of hunting through thirty entity pickers. No
// registry = no device list; the entity pickers below still
// work on their own. Duplicate device names get the device
// id appended in the picker label so tanks stay tellable
// apart; the raw name is kept for the card title.
function seneyeDevices(hass) {
  const entities = hass?.entities || {};
  const devices = hass?.devices || {};
  const byDevice = new Map();
  for (const [entityId, entry] of Object.entries(entities)) {
    if (!entry || entry.platform !== "seneye" ||
        !entry.device_id) continue;
    if (!byDevice.has(entry.device_id)) {
      byDevice.set(entry.device_id, []);
    }
    byDevice.get(entry.device_id).push(entityId);
  }
  const list = [...byDevice.entries()].map(([id, entityIds]) => ({
    id,
    name: devices[id]?.name_by_user || devices[id]?.name ||
      "Seneye",
    model: seneyeModelKey(devices[id]?.model),
    entityIds,
  }));
  const nameCounts = new Map();
  for (const device of list) {
    nameCounts.set(device.name,
      (nameCounts.get(device.name) || 0) + 1);
  }
  for (const device of list) {
    device.label = nameCounts.get(device.name) > 1
      ? `${device.name} (${device.id})` : device.name;
  }
  return list.sort((a, b) => a.label.localeCompare(b.label));
}

// The one Seneye device the already-picked entities belong
// to, or null when they prove nothing (none picked, none
// from the Seneye platform, or picks spanning two tanks —
// a cross-tank config anchors nothing).
function seneyeAnchorDeviceId(hass, existing) {
  const entities = hass?.entities || {};
  const ids = new Set();
  for (const entityId of Object.values(existing || {})) {
    const entry = typeof entityId === "string"
      ? entities[entityId] : null;
    if (entry?.platform === "seneye" && entry.device_id) {
      ids.add(entry.device_id);
    }
  }
  return ids.size === 1 ? [...ids][0] : null;
}

// Match entity fields against one device's own Seneye
// entities only. A field with two equally good candidates
// on that device fills nothing — a tie is never broken by
// iteration order. Domain order in the field definition is
// a preference (safe-range sensor line beats the number
// setting), then entity_id suffix beats friendly-name
// suffix. An entity whose id ends with a longer suffix
// belonging to another field is that field's entity, not
// this one's (lux_light_red is not light_red).
function seneyeMatchFields(hass, entityIds, model) {
  const states = hass?.states || {};
  const registry = hass?.entities || {};
  const matched = {};
  // Reported = actually reported state/attributes on this
  // device (its status entity lists the payload's keys),
  // never mere entity existence: standard Lux/Kelvin
  // entities sit hidden/unavailable on a Home/Pond that
  // never reported them.
  const reported = seneyeReportedFromStates(hass, entityIds);
  for (const [key, , domains, suffixes] of ALL_ENTITY_FIELDS) {
    const candidates = new Map();
    for (const entityId of entityIds) {
      const [domain, ...rest] = entityId.split(".");
      const domainIndex = domains.indexOf(domain);
      if (domainIndex < 0) continue;
      const objectId = rest.join(".");
      const friendly = String(
        registry[entityId]?.name ||
        states[entityId]?.attributes?.friendly_name || ""
      ).toLowerCase().replace(/[^a-z0-9]+/g, "_");
      let best = -1;
      for (const suffix of suffixes) {
        let score = -1;
        if (objectId === suffix ||
            objectId.endsWith(`_${suffix}`)) {
          const claimedByLonger = ALL_ENTITY_FIELDS.some(
            ([otherKey, , , otherSuffixes]) =>
              otherKey !== key && otherSuffixes.some(
                (other) => other.length > suffix.length &&
                  !suffixes.includes(other) &&
                  (objectId === other ||
                    objectId.endsWith(`_${other}`))));
          if (!claimedByLonger) score = 20;
        } else if (friendly === suffix ||
            friendly.endsWith(`_${suffix}`)) {
          score = 10;
        }
        if (score > best) best = score;
      }
      if (best < 0) continue;
      // A disabled entity (registry disabled_by) never
      // wins over a live one: it has no state to show.
      // Hidden is different — the standard Seneye set is
      // hidden up front and must still fill. A sole
      // disabled candidate still fills, so the card shows
      // it unavailable with the reason instead of
      // pretending nothing was picked.
      const disabled = registry[entityId]?.disabled_by
        ? 1000 : 0;
      candidates.set(entityId,
        (domains.length - domainIndex) * 100 + best - disabled);
    }
    if (!candidates.size) continue;
    if ([...candidates.keys()].some(
        (entityId) => seneyeStateReported(states[entityId]))) {
      reported.add(key);
    }
    const top = Math.max(...candidates.values());
    const winners = [...candidates.entries()]
      .filter(([, score]) => score === top)
      .map(([entityId]) => entityId);
    if (winners.length === 1) matched[key] = winners[0];
  }
  // Generic PUR: Seneye reports it under a key this card
  // does not know, so it has no field above — but a Reef
  // (or unknown-model) tank's PUR sensor still auto-fills
  // as the generic pur reading, like the generated
  // dashboard already includes it. Unambiguous sensor
  // suffix only, disabled loses to live, Home/Pond never
  // (PUR is a Reef light reading).
  if (model !== "home" && model !== "pond" &&
      !matched.pur) {
    const purCandidates = entityIds.filter((entityId) => {
      const [domain, ...rest] = entityId.split(".");
      const objectId = rest.join(".");
      return domain === "sensor" &&
        (objectId === "pur" || objectId.endsWith("_pur"));
    });
    const live = purCandidates.filter(
      (entityId) => !registry[entityId]?.disabled_by);
    const pool = live.length ? live : purCandidates;
    if (pool.length === 1) matched.pur = pool[0];
  }
  // Spectrum slots, one set only. Reef: the primary set is
  // the PAR spectrum and the duplicate distinct-Lux set is
  // never auto-filled (it is not created on a Reef; a saved
  // lux_light_* pick still draws as the fallback, it is
  // just never filled in new). Home/Pond: the primary set
  // IS the Lux spectrum — a distinct lux_light_* set beside
  // it is the same Lux spectrum twice, so it never fills
  // alongside the primary; when only the distinct set
  // exists, it fills the primary (Lux) slots instead of
  // leaving the tank with no spectrum pick at all.
  if (model === "reef") {
    for (const channel of ["red", "green", "blue"]) {
      delete matched[`lux_light_${channel}`];
    }
  } else if (model === "home" || model === "pond") {
    const hasPrimary = ["red", "green", "blue"].some(
      (channel) => matched[`light_${channel}`]);
    for (const channel of ["red", "green", "blue"]) {
      if (!hasPrimary && matched[`lux_light_${channel}`] &&
          !matched[`light_${channel}`]) {
        matched[`light_${channel}`] =
          matched[`lux_light_${channel}`];
      }
      delete matched[`lux_light_${channel}`];
    }
  }
  // Model filter last, with the device's own reported keys
  // known: a stale Light entity on a Reef (or PAR on a Home)
  // is never filled, and Home/Pond lux/kelvin fill only
  // because that device reports them.
  return Object.fromEntries(Object.entries(matched)
    .filter(([key]) => seneyeSupportedKey(model, key, reported)));
}

// Entity map for one device: that device's entities only.
function seneyeEntitiesForDevice(hass, deviceId) {
  const device = seneyeDevices(hass)
    .find((d) => d.id === deviceId);
  if (!device) return {};
  return seneyeMatchFields(hass, device.entityIds, device.model);
}

// Auto-fill: Seneye-platform entities from ONE device only.
// The device is the picked device_id, else the device the
// already-picked entities belong to, else — with nothing
// picked and exactly one Seneye device in HA — that device.
// Anything else (several tanks, unanchored manual picks,
// picks spanning tanks, no registry) fills nothing: the
// editor asks for the device instead of guessing a tank.
// Other platforms' entities never fill, whatever their
// entity_id ends with.
function seneyeDiscoverEntities(hass, existing, deviceId) {
  const devices = seneyeDevices(hass);
  if (!devices.length) return {};
  let anchor = null;
  if (deviceId && devices.some((d) => d.id === deviceId)) {
    anchor = deviceId;
  } else if (deviceId) {
    return {};
  } else {
    anchor = seneyeAnchorDeviceId(hass, existing);
    if (!anchor) {
      const picked = Object.values(existing || {}).some(Boolean);
      if (picked || devices.length !== 1) return {};
      anchor = devices[0].id;
    }
  }
  const found = seneyeEntitiesForDevice(hass, anchor);
  for (const key of Object.keys(existing || {})) {
    // A live pick wins; a dead pick (renamed entity_id,
    // gone from states and the registry) re-fills.
    if (existing[key] &&
        (hass?.states?.[existing[key]] ||
         hass?.entities?.[existing[key]])) {
      delete found[key];
    }
  }
  return found;
}

// The tank a brand-new card auto-picks (card-picker
// preview, reporter 2027-01-02: "Entity is not auto-picked
// for the card preview"): the one Seneye device, or --
// with several -- the one actually reporting live
// readings. An unused/disconnected tank (stale since long
// ago, readings unavailable) never wins over the live
// one; a tie between live tanks picks nothing rather
// than guessing. Suggested entity ids from HA's card
// picker anchor the pick when they belong to one tank.
function seneyeBestDevice(hass, suggested) {
  const devices = seneyeDevices(hass);
  if (!devices.length) return null;
  if (devices.length === 1) return devices[0];
  const anchor = seneyeAnchorDeviceId(hass,
    Object.fromEntries((suggested || [])
      .filter((id) => typeof id === "string")
      .map((id, i) => [i, id])));
  if (anchor) {
    return devices.find((d) => d.id === anchor) || null;
  }
  const scored = devices.map((device) => {
    const entities = seneyeEntitiesForDevice(hass, device.id);
    let score = 0;
    for (const key of ["temperature", "ph", "nh3", "nh4",
        "o2", "par", "lux", "kelvin", "light"]) {
      const state = hass?.states?.[entities[key]];
      if (state && state.state !== "unavailable" &&
          state.state !== "unknown" &&
          Number.isFinite(Number(state.state))) score += 2;
      else if (seneyeStateReported(state)) score += 1;
    }
    const status = hass?.states?.[entities.status];
    const attrs = status?.attributes || {};
    if (attrs.disconnected === true ||
        attrs.stale_readings === true) score -= 10;
    if (Array.isArray(attrs.reported_readings) &&
        attrs.reported_readings.length) score += 1;
    return { device, score };
  }).sort((a, b) => b.score - a.score);
  if (scored[0].score <= 0 ||
      scored[0].score === scored[1].score) return null;
  return scored[0].device;
}
function seneyeStubConfig(kind, stubExtra, hass, entities,
    entitiesFallback) {
  const config = { name: "Seneye", language: "en",
    accent: "theme", ...(stubExtra || {}) };
  const suggested = [...(entities || []),
    ...(entitiesFallback || [])];
  const device = seneyeBestDevice(hass, suggested);
  if (device) {
    const found = seneyeEntitiesForDevice(hass, device.id);
    const relevant = new Set(EDITOR_ENTITY_KEYS[kind] || []);
    const picked = Object.fromEntries(
      Object.entries(found)
        .filter(([key]) => relevant.has(key) ||
          key === "pur"));
    if (Object.keys(picked).length) {
      config.name = device.name;
      config.device_id = device.id;
      if (device.model) config.model = device.model;
      config.entities = picked;
    }
  }
  return config;
}

// Card labels. English is the fallback for anything missing;
// reading names use the terms aquarists use in each language.
const I18N = {
  en: { temperature: "Temperature", ph: "pH", nh3: "Ammonia NH3",
    nh4: "Ammonium NH4", o2: "Oxygen O2", par: "PAR", lux: "Lux",
    kelvin: "Kelvin", light: "Light", reef: "Reef",
    freshwater: "Freshwater", pond: "Pond",
    out_of_range: "Outside your user limits", low: "low", high: "high",
    safe_min: "your limit min", safe_max: "your limit max",
    par_spectrum: "RAW Spectrum (PAR)", lux_spectrum: "RAW Spectrum (Lux)",
    light_spectrum: "RAW Spectrum",
    no_spectrum_data: "No spectrum data yet",
    slide_life: "Slide life", days_left: "days left",
    day_left: "day left", maintenance: "Maintenance", on: "on", unknown: "unknown",
    off: "off", activate_slide: "Activate slide",
    slide_code: "Slide code", feed: "Feed",
    last_reading: "Last reading", 
    loading: "Loading graph…",
    no_history: "No history in this range yet.",
    history_error: "History could not be loaded.",
    more_info: "More info", history: "History", graph_info: "Graph info",
    measured: "Measured", calculated: "Calculated by Seneye",
    reported: "Reported by Seneye",
    recommended_ranges: "Recommended ranges",
    tropical: "Tropical", marine: "Marine",
    no_recommended_range: "No recommended range set",
    current_value: "Current", close: "Close",
    connected: "Connected",
    disconnected: "Disconnected", out_of_water: "Out of water",
    wrong_slide: "Wrong slide", slide_expired: "Slide expired",
    stale_readings: "Stale readings", unavailable: "unavailable",
    heater: "Heater", heating: "Heating", idle: "Idle",
    heater_off: "Off", heater_on: "On", paused: "Paused", probe: "Probe",
    target: "Target", alarm: "Alarm", vs_seneye: "vs Seneye",
    heater_alarm: "Heater alarm",
    hide_header: "Hide header", hide_top_border: "Hide top border", hide_buttons: "Hide buttons", parameter: "Parameter",
    heat: "Heat", heat_cool: "Heat/cool", auto: "Auto", pause: "Pause", turn_heater_off: "Turn heater off?", confirm: "Confirm", cancel: "Cancel", decrease_target: "Decrease heater target", increase_target: "Increase heater target",
    graph_buttons_shown: "Graph buttons shown", hide_chip_row: "Hide graph buttons", all_graph_hidden: "All graph readings are hidden — tick one in the card editor.", show_stats: "Show min, average and max", show_bar_gauge: "Show linear bar gauge above graph", accent_theme: "Use HA theme" },
  es: { unknown: "desconocido", unavailable: "no disponible", light_spectrum: "RAW Spectrum", no_spectrum_data: "Aún no hay datos de espectro", temperature: "Temperatura", nh3: "Amoníaco NH3",
    nh4: "Amonio NH4", o2: "Oxígeno O2", light: "Luz",
    reef: "Arrecife", freshwater: "Agua dulce", pond: "Estanque",
    out_of_range: "Fuera de tus límites", low: "bajo", high: "alto",
    safe_min: "tu límite mín.", safe_max: "tu límite máx.",
    par_spectrum: "RAW Spectrum (PAR)", lux_spectrum: "RAW Spectrum (Lux)",
    slide_life: "Vida de la lámina", days_left: "días restantes",
    day_left: "día restante", maintenance: "Mantenimiento",
    on: "activado", off: "desactivado",
    activate_slide: "Activar lámina", slide_code: "Código",
    feed: "Alimentar", last_reading: "Última lectura",
    loading: "Cargando gráfico…",
    no_history: "Aún no hay historial en este rango.",
    history_error: "No se pudo cargar el historial.",
    more_info: "Más información", history: "Historial", connected: "Conectado",
    disconnected: "Desconectado", out_of_water: "Fuera del agua",
    wrong_slide: "Lámina incorrecta", slide_expired: "Lámina caducada",
    stale_readings: "Lecturas antiguas", heater: "Calentador",
    heating: "Calentando", idle: "Inactivo", heater_off: "Apagado", heater_on: "Encendido",
    paused: "Pausado", probe: "sonda", target: "objetivo",
    vs_seneye: "frente a Seneye",
    heater_alarm: "Alarma del calentador",
    hide_header: "Ocultar encabezado", hide_top_border: "Ocultar borde superior", hide_buttons: "Ocultar botones", parameter: "Parámetro",
    heat: "Calentar", heat_cool: "Calentar/enfriar", auto: "Automático", pause: "Pausar", turn_heater_off: "¿Apagar el calentador?", confirm: "Confirmar", cancel: "Cancelar", decrease_target: "Reducir objetivo del calentador", increase_target: "Aumentar objetivo del calentador",
    ph: "pH", par: "PAR", lux: "Lux", kelvin: "Kelvin", graph_buttons_shown: "Botones del gráfico visibles", hide_chip_row: "Ocultar botones del gráfico", all_graph_hidden: "Todas las lecturas del gráfico están ocultas: marca una en el editor de la tarjeta.", show_stats: "Mostrar mínimo, promedio y máximo", accent_theme: "Usar tema de HA" },
  fr: { unknown: "inconnu", unavailable: "indisponible", light_spectrum: "RAW Spectrum", no_spectrum_data: "Pas encore de données de spectre", temperature: "Température", nh3: "Ammoniac NH3",
    nh4: "Ammonium NH4", o2: "Oxygène O2", light: "Lumière",
    reef: "Récifal", freshwater: "Eau douce", pond: "Bassin",
    out_of_range: "Hors de vos limites", low: "bas", high: "haut",
    safe_min: "votre limite min", safe_max: "votre limite max",
    par_spectrum: "RAW Spectrum (PAR)", lux_spectrum: "RAW Spectrum (Lux)",
    slide_life: "Durée de la lame", days_left: "jours restants",
    day_left: "jour restant", maintenance: "Maintenance",
    on: "activée", off: "désactivée",
    activate_slide: "Activer la lame", slide_code: "Code",
    feed: "Nourrir", last_reading: "Dernière mesure",
    loading: "Chargement du graphique…",
    no_history: "Pas encore d'historique sur cette période.",
    history_error: "Historique impossible à charger.",
    more_info: "Plus d'infos", history: "Historique", connected: "Connecté",
    disconnected: "Déconnecté", out_of_water: "Hors de l'eau",
    wrong_slide: "Mauvaise lame", slide_expired: "Lame expirée",
    stale_readings: "Mesures anciennes", heater: "Chauffage",
    heating: "En chauffe", idle: "En attente", heater_off: "Arrêté", heater_on: "Allumé",
    paused: "En pause", probe: "sonde", target: "consigne",
    vs_seneye: "par rapport à Seneye",
    heater_alarm: "Alarme du chauffage",
    hide_header: "Masquer l'en-tête", hide_top_border: "Masquer la bordure supérieure", hide_buttons: "Masquer les boutons", parameter: "Paramètre",
    heat: "Chauffer", heat_cool: "Chauffer/refroidir", auto: "Auto", pause: "Pause", turn_heater_off: "Arrêter le chauffage ?", confirm: "Confirmer", cancel: "Annuler", decrease_target: "Diminuer la consigne du chauffage", increase_target: "Augmenter la consigne du chauffage",
    ph: "pH", par: "PAR", lux: "Lux", kelvin: "Kelvin", graph_buttons_shown: "Boutons du graphique affichés", hide_chip_row: "Masquer les boutons du graphique", all_graph_hidden: "Toutes les mesures du graphique sont masquées — cochez-en une dans l'éditeur de la carte.", show_stats: "Afficher le minimum, la moyenne et le maximum", accent_theme: "Utiliser le thème HA" },
  de: { unknown: "unbekannt", unavailable: "nicht verfügbar", light_spectrum: "RAW Spectrum", no_spectrum_data: "Noch keine Spektrumdaten", temperature: "Temperatur", nh3: "Ammoniak NH3",
    nh4: "Ammonium NH4", o2: "Sauerstoff O2", light: "Licht",
    reef: "Riff", freshwater: "Süßwasser", pond: "Teich",
    out_of_range: "Außerhalb Ihrer Limits",
    low: "niedrig", high: "hoch",
    safe_min: "Ihr Limit Min.", safe_max: "Ihr Limit Max.",
    par_spectrum: "RAW Spectrum (PAR)", lux_spectrum: "RAW Spectrum (Lux)",
    slide_life: "Slide-Lebensdauer", days_left: "Tage übrig",
    day_left: "Tag übrig", maintenance: "Wartung",
    on: "an", off: "aus", activate_slide: "Slide aktivieren",
    slide_code: "Slide-Code", feed: "Füttern",
    last_reading: "Letzte Messung", 
    loading: "Diagramm wird geladen…",
    no_history: "Noch kein Verlauf in diesem Zeitraum.",
    history_error: "Verlauf konnte nicht geladen werden.",
    more_info: "Mehr Infos", history: "Verlauf", connected: "Verbunden",
    disconnected: "Getrennt", out_of_water: "Außerhalb des Wassers",
    wrong_slide: "Falscher Slide", slide_expired: "Slide abgelaufen",
    stale_readings: "Veraltete Messungen", heater: "Heizung",
    heating: "Heizt", idle: "Leerlauf", heater_off: "Aus", heater_on: "An",
    paused: "Pausiert", probe: "Sonde", target: "Ziel",
    vs_seneye: "gegenüber Seneye",
    heater_alarm: "Heizungsalarm",
    hide_header: "Kopfzeile ausblenden", hide_top_border: "Oberer Rand ausblenden", hide_buttons: "Schaltflächen ausblenden", parameter: "Parameter",
    heat: "Heizen", heat_cool: "Heizen/Kühlen", auto: "Auto", pause: "Pausieren", turn_heater_off: "Heizung ausschalten?", confirm: "Bestätigen", cancel: "Abbrechen", decrease_target: "Heizungsziel senken", increase_target: "Heizungsziel erhöhen",
    ph: "pH", par: "PAR", lux: "Lux", kelvin: "Kelvin", graph_buttons_shown: "Sichtbare Diagrammschaltflächen", hide_chip_row: "Diagrammschaltflächen ausblenden", all_graph_hidden: "Alle Diagrammmesswerte sind ausgeblendet – aktivieren Sie einen im Karten-Editor.", show_stats: "Minimum, Durchschnitt und Maximum anzeigen", accent_theme: "HA-Design verwenden" },
  it: { unknown: "sconosciuto", unavailable: "non disponibile", light_spectrum: "RAW Spectrum", no_spectrum_data: "Nessun dato spettrale ancora", temperature: "Temperatura", nh3: "Ammoniaca NH3",
    nh4: "Ammonio NH4", o2: "Ossigeno O2", light: "Luce",
    reef: "Barriera", freshwater: "Acqua dolce", pond: "Laghetto",
    out_of_range: "Fuori dai tuoi limiti",
    low: "basso", high: "alto",
    safe_min: "tuo limite min", safe_max: "tuo limite max",
    par_spectrum: "RAW Spectrum (PAR)", lux_spectrum: "RAW Spectrum (Lux)",
    slide_life: "Durata lamina", days_left: "giorni rimasti",
    day_left: "giorno rimasto", maintenance: "Manutenzione",
    on: "attiva", off: "disattiva",
    activate_slide: "Attiva lamina", slide_code: "Codice",
    feed: "Nutri", last_reading: "Ultima lettura",
    loading: "Caricamento grafico…",
    no_history: "Nessuno storico in questo intervallo.",
    history_error: "Impossibile caricare lo storico.",
    more_info: "Altre info", history: "Cronologia", connected: "Connesso",
    disconnected: "Disconnesso", out_of_water: "Fuori dall'acqua",
    wrong_slide: "Lamina errata", slide_expired: "Lamina scaduta",
    stale_readings: "Letture vecchie", heater: "Riscaldatore",
    heating: "In riscaldamento", idle: "In attesa",
    heater_off: "Spento", heater_on: "Acceso", paused: "In pausa", probe: "sonda",
    target: "obiettivo", vs_seneye: "rispetto a Seneye",
    heater_alarm: "Allarme riscaldatore",
    hide_header: "Nascondi intestazione", hide_top_border: "Nascondi bordo superiore", hide_buttons: "Nascondi pulsanti", parameter: "Parametro",
    heat: "Riscalda", heat_cool: "Riscalda/raffredda", auto: "Auto", pause: "Pausa", turn_heater_off: "Spegnere il riscaldatore?", confirm: "Conferma", cancel: "Annulla", decrease_target: "Riduci obiettivo riscaldatore", increase_target: "Aumenta obiettivo riscaldatore",
    ph: "pH", par: "PAR", lux: "Lux", kelvin: "Kelvin", graph_buttons_shown: "Pulsanti del grafico mostrati", hide_chip_row: "Nascondi pulsanti del grafico", all_graph_hidden: "Tutte le letture del grafico sono nascoste: selezionane una nell'editor della scheda.", show_stats: "Mostra minimo, media e massimo", accent_theme: "Usa tema HA" },
  pt: { unknown: "desconhecido", unavailable: "indisponível", light_spectrum: "RAW Spectrum", no_spectrum_data: "Ainda sem dados de espectro", temperature: "Temperatura", nh3: "Amônia NH3",
    nh4: "Amônio NH4", o2: "Oxigênio O2", light: "Luz",
    reef: "Recife", freshwater: "Água doce", pond: "Lago",
    out_of_range: "Fora dos seus limites", low: "baixo", high: "alto",
    safe_min: "seu limite mín.", safe_max: "seu limite máx.",
    par_spectrum: "RAW Spectrum (PAR)", lux_spectrum: "RAW Spectrum (Lux)",
    slide_life: "Vida da lâmina", days_left: "dias restantes",
    day_left: "dia restante", maintenance: "Manutenção",
    on: "ligado", off: "desligado",
    activate_slide: "Ativar lâmina", slide_code: "Código",
    feed: "Alimentar", last_reading: "Última leitura",
    loading: "Carregando gráfico…",
    no_history: "Ainda sem histórico neste período.",
    history_error: "Não foi possível carregar o histórico.",
    more_info: "Mais informações", history: "Histórico", connected: "Conectado",
    disconnected: "Desconectado", out_of_water: "Fora da água",
    wrong_slide: "Lâmina errada", slide_expired: "Lâmina vencida",
    stale_readings: "Leituras antigas", heater: "Aquecedor",
    heating: "Aquecendo", idle: "Em espera", heater_off: "Desligado", heater_on: "Ligado",
    paused: "Pausado", probe: "sonda", target: "alvo",
    vs_seneye: "em relação ao Seneye",
    heater_alarm: "Alarme do aquecedor",
    hide_header: "Ocultar cabeçalho", hide_top_border: "Ocultar borda superior", hide_buttons: "Ocultar botões", parameter: "Parâmetro",
    heat: "Aquecer", heat_cool: "Aquecer/resfriar", auto: "Automático", pause: "Pausar", turn_heater_off: "Desligar o aquecedor?", confirm: "Confirmar", cancel: "Cancelar", decrease_target: "Diminuir alvo do aquecedor", increase_target: "Aumentar alvo do aquecedor",
    ph: "pH", par: "PAR", lux: "Lux", kelvin: "Kelvin", graph_buttons_shown: "Botões do gráfico mostrados", hide_chip_row: "Ocultar botões do gráfico", all_graph_hidden: "Todas as leituras do gráfico estão ocultas — marque uma no editor do cartão.", show_stats: "Mostrar mínimo, média e máximo", accent_theme: "Usar tema do HA" },
  nl: { unknown: "onbekend", unavailable: "niet beschikbaar", light_spectrum: "RAW Spectrum", no_spectrum_data: "Nog geen spectrumgegevens", temperature: "Temperatuur", nh3: "Ammoniak NH3",
    nh4: "Ammonium NH4", o2: "Zuurstof O2", light: "Licht",
    reef: "Rif", freshwater: "Zoetwater", pond: "Vijver",
    out_of_range: "Buiten uw limieten", low: "laag", high: "hoog",
    safe_min: "uw limiet min.", safe_max: "uw limiet max.",
    par_spectrum: "RAW Spectrum (PAR)", lux_spectrum: "RAW Spectrum (Lux)",
    slide_life: "Slide-levensduur", days_left: "dagen over",
    day_left: "dag over", maintenance: "Onderhoud",
    on: "aan", off: "uit", activate_slide: "Slide activeren",
    slide_code: "Slidecode", feed: "Voeren",
    last_reading: "Laatste meting", 
    loading: "Grafiek laden…",
    no_history: "Nog geen geschiedenis in deze periode.",
    history_error: "Geschiedenis kon niet worden geladen.",
    more_info: "Meer info", history: "Geschiedenis", connected: "Verbonden",
    disconnected: "Niet verbonden", out_of_water: "Buiten het water",
    wrong_slide: "Verkeerde slide", slide_expired: "Slide verlopen",
    stale_readings: "Verouderde metingen", heater: "Verwarmer",
    heating: "Verwarmt", idle: "Stand-by", heater_off: "Uit", heater_on: "Aan",
    paused: "Gepauzeerd", probe: "sonde", target: "doel",
    vs_seneye: "t.o.v. Seneye",
    heater_alarm: "Verwarmeralarm",
    hide_header: "Koptekst verbergen", hide_top_border: "Bovenrand verbergen", hide_buttons: "Knoppen verbergen", parameter: "Parameter",
    heat: "Verwarmen", heat_cool: "Verwarmen/koelen", auto: "Auto", pause: "Pauzeren", turn_heater_off: "Verwarmer uitschakelen?", confirm: "Bevestigen", cancel: "Annuleren", decrease_target: "Verwarmerdoel verlagen", increase_target: "Verwarmerdoel verhogen",
    ph: "pH", par: "PAR", lux: "Lux", kelvin: "Kelvin", graph_buttons_shown: "Getoonde grafiekknoppen", hide_chip_row: "Grafiekknoppen verbergen", all_graph_hidden: "Alle grafiekmetingen zijn verborgen — vink er een aan in de kaarteditor.", show_stats: "Minimum, gemiddelde en maximum tonen", accent_theme: "HA-thema gebruiken" },
  pl: { unknown: "nieznane", unavailable: "niedostępne", light_spectrum: "RAW Spectrum", no_spectrum_data: "Brak danych widma", temperature: "Temperatura", nh3: "Amoniak NH3",
    nh4: "Amon NH4", o2: "Tlen O2", light: "Światło",
    reef: "Rafa", freshwater: "Słodkowodne", pond: "Staw",
    out_of_range: "Poza Twoimi limitami",
    low: "niski", high: "wysoki",
    safe_min: "Twój limit min.", safe_max: "Twój limit maks.",
    par_spectrum: "RAW Spectrum (PAR)", lux_spectrum: "RAW Spectrum (Lux)",
    slide_life: "Żywotność płytki", days_left: "dni pozostało",
    day_left: "dzień pozostał", maintenance: "Konserwacja",
    on: "wł.", off: "wył.", activate_slide: "Aktywuj płytkę",
    slide_code: "Kod płytki", feed: "Karmienie",
    last_reading: "Ostatni odczyt", 
    loading: "Ładowanie wykresu…",
    no_history: "Brak historii z tego zakresu.",
    history_error: "Nie udało się wczytać historii.",
    more_info: "Więcej informacji", history: "Historia", connected: "Połączono",
    disconnected: "Rozłączono", out_of_water: "Poza wodą",
    wrong_slide: "Zła płytka", slide_expired: "Płytka wygasła",
    stale_readings: "Nieaktualne odczyty", heater: "Grzałka",
    heating: "Grzeje", idle: "Oczekiwanie", heater_off: "Wyłączona", heater_on: "Włączona",
    paused: "Wstrzymana", probe: "sonda", target: "cel",
    vs_seneye: "względem Seneye",
    heater_alarm: "Alarm grzałki",
    hide_header: "Ukryj nagłówek", hide_top_border: "Ukryj górną ramkę", hide_buttons: "Ukryj przyciski", parameter: "Parametr",
    heat: "Grzej", heat_cool: "Grzanie/chłodzenie", auto: "Auto", pause: "Wstrzymaj", turn_heater_off: "Wyłączyć grzałkę?", confirm: "Potwierdź", cancel: "Anuluj", decrease_target: "Zmniejsz cel grzałki", increase_target: "Zwiększ cel grzałki",
    ph: "pH", par: "PAR", lux: "Lux", kelvin: "Kelvin", graph_buttons_shown: "Pokazane przyciski wykresu", hide_chip_row: "Ukryj przyciski wykresu", all_graph_hidden: "Wszystkie odczyty wykresu są ukryte — zaznacz jeden w edytorze karty.", show_stats: "Pokaż minimum, średnią i maksimum", accent_theme: "Użyj motywu HA" },
  ja: { unknown: "不明", unavailable: "利用不可", light_spectrum: "RAW Spectrum", no_spectrum_data: "スペクトルデータはまだありません", temperature: "水温", nh3: "アンモニア NH3",
    nh4: "アンモニウム NH4", o2: "酸素 O2", light: "ライト",
    reef: "リーフ", freshwater: "淡水", pond: "池",
    out_of_range: "ユーザーリミット外", low: "低い", high: "高い",
    safe_min: "リミット最小", safe_max: "リミット最大",
    par_spectrum: "RAW Spectrum (PAR)", lux_spectrum: "RAW Spectrum (Lux)",
    slide_life: "スライド寿命", days_left: "日残り",
    day_left: "日残り", maintenance: "メンテナンス",
    on: "オン", off: "オフ", activate_slide: "スライドを有効化",
    slide_code: "スライドコード", feed: "給餌",
    last_reading: "最終測定", 
    loading: "グラフを読み込み中…",
    no_history: "この期間の履歴はまだありません。",
    history_error: "履歴を読み込めませんでした。",
    more_info: "詳細", history: "履歴", connected: "接続中",
    disconnected: "切断", out_of_water: "水外",
    wrong_slide: "スライド違い", slide_expired: "スライド期限切れ",
    stale_readings: "古い測定値", heater: "ヒーター",
    heating: "加熱中", idle: "待機中", heater_off: "オフ", heater_on: "オン",
    paused: "一時停止中", probe: "プローブ", target: "目標",
    vs_seneye: "Seneye比",
    heater_alarm: "ヒーターアラーム",
    hide_header: "ヘッダーを隠す", hide_top_border: "上部ボーダーを隠す", hide_buttons: "ボタンを隠す", parameter: "パラメーター",
    heat: "暖房", heat_cool: "暖房/冷房", auto: "自動", pause: "一時停止", turn_heater_off: "ヒーターをオフにしますか？", confirm: "確認", cancel: "キャンセル", decrease_target: "ヒーター目標を下げる", increase_target: "ヒーター目標を上げる",
    ph: "pH", par: "PAR", lux: "Lux", kelvin: "Kelvin", graph_buttons_shown: "表示するグラフボタン", hide_chip_row: "グラフボタンを隠す", all_graph_hidden: "すべてのグラフ測定値が非表示です。カードエディターで1つ選択してください。", show_stats: "最小・平均・最大を表示", accent_theme: "HAテーマを使う" },
  zh: { unknown: "未知", unavailable: "不可用", light_spectrum: "RAW Spectrum", no_spectrum_data: "暂无光谱数据", temperature: "温度", nh3: "氨 NH3",
    nh4: "铵 NH4", o2: "氧气 O2", light: "光照",
    reef: "珊瑚礁", freshwater: "淡水", pond: "池塘",
    out_of_range: "超出用户限值", low: "过低", high: "过高",
    safe_min: "限值最小", safe_max: "限值最大",
    par_spectrum: "RAW Spectrum (PAR)", lux_spectrum: "RAW Spectrum (Lux)",
    slide_life: "测试片寿命", days_left: "天剩余",
    day_left: "天剩余", maintenance: "维护",
    on: "开", off: "关", activate_slide: "激活测试片",
    slide_code: "测试片代码", feed: "喂食",
    last_reading: "上次读数", 
    loading: "正在加载图表…",
    no_history: "此时间范围内暂无历史记录。",
    history_error: "无法加载历史记录。",
    more_info: "更多信息", history: "历史", connected: "已连接",
    disconnected: "已断开", out_of_water: "离开水面",
    wrong_slide: "测试片错误", slide_expired: "测试片已过期",
    stale_readings: "读数过期", heater: "加热器",
    heating: "加热中", idle: "待机", heater_off: "关闭", heater_on: "开启",
    paused: "已暂停", probe: "探头", target: "目标",
    vs_seneye: "与 Seneye 相比",
    heater_alarm: "加热器警报",
    hide_header: "隐藏标题", hide_top_border: "隐藏顶部边框", hide_buttons: "隐藏按钮", parameter: "参数",
    heat: "加热", heat_cool: "制热/制冷", auto: "自动", pause: "暂停", turn_heater_off: "关闭加热器？", confirm: "确认", cancel: "取消", decrease_target: "降低加热器目标", increase_target: "提高加热器目标",
    ph: "pH", par: "PAR", lux: "Lux", kelvin: "Kelvin", graph_buttons_shown: "显示的图表按钮", hide_chip_row: "隐藏图表按钮", all_graph_hidden: "所有图表读数均已隐藏 — 请在卡片编辑器中勾选一项。", show_stats: "显示最小值、平均值和最大值", accent_theme: "使用 HA 主题" },
};
const LANGUAGES = ["auto", ...Object.keys(I18N)];

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

// Coloured R/G/B dots for the RAW/RGB chips and headers:
// each dot carries its channel colour (never grey), in
// the order the label beside it reads — RGB chips/headers
// red-green-blue, RAW (curve order) blue-green-red.
const SENEYE_RGB_COLOURS = {
  red: "#ef5350", green: "#66bb6a", blue: "#42a5f5",
};
function seneyeRgbDots(order) {
  return `<span class="rgb-dots" aria-hidden="true">` +
    order.map((channel) =>
      `<span class="rgb-dot" data-rgb-dot="${channel}" ` +
      `style="background:${SENEYE_RGB_COLOURS[channel]}"></span>`
    ).join("") + `</span>`;
}
// One channel value in the RGB/RAW graph header second
// line, coloured by its channel (reporter ask v0.5.32):
// R value red, G green, B blue, in whichever order the
// header reads. CSS carries dark/light shades.
function seneyeRgbValue(channel, text) {
  return `<span class="rgb-value" ` +
    `data-rgb-value="${channel}">${text}</span>`;
}
// Graph info (v0.5.38, reporter ask): every graph gets
// the little "i" button the RAW graph had, and tapping it
// opens a modal instead of a mouseover title (tablets).
// Measured/calculated is honest per reading: temperature,
// pH, light and ammonia (NH3, reporter correction
// v0.5.41) are measured; NH4/O2 are calculated by Seneye; lux/PAR/Kelvin/RGB are Seneye-reported light
// values. Ranges mirror RANGE_PRESET_VALUES in const.py
// exactly (Marine = Reef preset, Tropical = Freshwater
// preset; the integration sets no Pond preset, so Pond
// says so instead of inventing numbers). Canonical units.
const SENEYE_READING_INFO = {
  temperature: { kind: "measured", unit: "°C",
    marine: [24, 27], tropical: [23, 26] },
  ph: { kind: "measured", unit: "pH",
    marine: [7.8, 8.5], tropical: [6.5, 7.5] },
  nh3: { kind: "measured", unit: "ppm",
    marine: [null, 0.02], tropical: [null, 0.02] },
  nh4: { kind: "calculated", unit: "ppm",
    marine: [null, 0.25], tropical: [null, 0.25] },
  o2: { kind: "calculated", unit: "ppm",
    marine: [6.5, null], tropical: [6, null] },
  light: { kind: "measured", unit: "%" },
  lux: { kind: "reported", unit: "lx",
    marine: [1200, 3000], tropical: [1000, 4000] },
  par: { kind: "reported", unit: "µmol/s·m²",
    marine: [30, 50], tropical: [20, 60] },
  kelvin: { kind: "reported", unit: "K",
    marine: [5000, 7500], tropical: [4500, 6500] },
  rgb: { kind: "reported", unit: "%" },
  raw: { kind: "reported", unit: "%" },
};
function seneyeGraphInfoButton(key, label) {
  return ` <button type="button" class="graph-info-btn" ` +
    `data-graph-info="${esc(key)}" ` +
    `aria-label="${esc(label || "Graph info")}">i</button>`;
}
function seneyeSpectrumInfo(disclaimer) {
  // Kept name for existing callers; now a real button
  // opening the RAW graph info modal, no mouseover title.
  return disclaimer ? seneyeGraphInfoButton("raw") : "";
}
// Nearest reported point to a timestamp (historic hover):
// null gaps never count, ties take the earlier point.
function seneyeNearestPoint(points, t) {
  let best = null;
  for (const point of points || []) {
    if (!point || point[1] === null ||
        !Number.isFinite(point[0]) ||
        !Number.isFinite(point[1])) continue;
    if (!best || Math.abs(point[0] - t) <
        Math.abs(best[0] - t)) best = point;
  }
  return best;
}

function spectrumCaption(rgb) {
  // Count-aware caption: never claim three points (or a
  // connecting curve) when channels are missing.
  const order = ["blue", "green", "red"];
  const present = order.filter(
    (c) => rgb[c] !== null && rgb[c] !== undefined);
  const connected = present.length === 3
    || (present.length === 2
      && Math.abs(order.indexOf(present[0])
        - order.indexOf(present[1])) === 1);
  const base = "Seneye reports only B/G/R %; ";
  const tail = "; points at representative wavelengths " +
    "(blue 450 nm, green 530 nm, red 660 nm), " +
    "not a measured wavelength spectrum";
  // Edge anchors sit at 0 at the graph extremities (the
  // reporter asked for anchor at 0), never extra measured
  // channels and never the blue/red values carried flat.
  const hasBlue = present.includes("blue");
  const hasRed = present.includes("red");
  const anchor = hasBlue && hasRed
    ? "; edges anchor at 0"
    : hasBlue
      ? "; left edge anchors at 0"
      : hasRed
        ? "; right edge anchors at 0"
        : "";
  if (present.length === 3) {
    return `${base}curve connects those three reported points${anchor}${tail}`;
  }
  if (present.length === 2 && connected) {
    return `${base}curve connects the two reported points${anchor}${tail}`;
  }
  if (present.length === 2) {
    return `${base}only the two reported points are shown, ` +
      `no curve across the missing channel${anchor}${tail}`;
  }
  if (present.length === 1) {
    return `${base}only the one reported point is shown${anchor}${tail}`;
  }
  return `${base}no reported points to show${tail}`;
}

function spectrumCurveSvg(rgb, title, note, labels, disclaimer,
    hideTitle = false) {
  // Curve through Seneye's reported percentages, ordered
  // blue, green, red: each point sits at exactly its
  // reported % (label and point always agree, no rounding,
  // no clamp — a value above 100 rescales the axis) and is
  // labelled B/G/R with the exact value. The curve only
  // connects reported points; Seneye sends no
  // wavelength data, so it is not a measured spectrum and
  // no reference/weighting shape is drawn. Two anchor
  // points at the graph extremities sit at 0, so the
  // curve rises from 0 to blue and falls from red to 0
  // (no anchor on a side whose channel was not
  // reported), and the area under
  // the curve is shaded with the same blue-green-red
  // gradient (violet-blue-green-yellow at 580 nm-red-
  // deep red). A channel Seneye did not report gets no
  // point, a "not reported" label, and no curve segment
  // across it.
  const w = 320, h = 160, left = 30, right = 8, top = 26, bottom = 36;
  const pw = w - left - right, ph = h - top - bottom;
  const present = ["blue", "green", "red"]
    .map((c) => rgb[c]).filter((v) => v !== null && v !== undefined);
  const lo = Math.min(0, ...present);
  const hi = Math.max(100, ...present);
  const py = (pct) => top + ((hi - pct) / (hi - lo)) * ph;
  const channels = [["blue", "B", "#42a5f5", 450],
    ["green", "G", "#66bb6a", 530], ["red", "R", "#ef5350", 660]];
  // Points sit at representative wavelengths on a
  // 400-700 nm scale (reporter asked for the wavelength
  // numbers to match the curve); Seneye reports no
  // wavelength, so the caption says representative.
  const pxNm = (nm) => left + ((nm - 400) / 300) * pw;
  const centres = channels.map(([, , , nm]) => pxNm(nm));
  // Smooth path through the points (Catmull-Rom to cubic
  // Bezier passes through every point; control points are
  // clamped to each segment's height range so the curve
  // never overshoots a reported value). Segments only
  // between neighbouring reported channels.
  const runs = [];
  let run = [];
  channels.forEach(([channel], i) => {
    const value = rgb[channel];
    if (value === null || value === undefined) {
      if (run.length > 1) runs.push(run);
      run = [];
    } else {
      // Anchor the extremities at 0.
      if (channel === "blue") run.push([left, py(0)]);
      run.push([centres[i], py(value)]);
      if (channel === "red") run.push([w - right, py(0)]);
    }
  });
  if (run.length > 1) runs.push(run);
  // Extreme anchors coloured per spectrum position:
  // violet at the 400 nm end, deep red at 700 nm.
  const anchors = [["blue", left, "#7e57c2"],
    ["red", w - right, "#b71c1c"]]
    .filter(([channel]) => rgb[channel] !== null
      && rgb[channel] !== undefined)
    .map(([channel, x, colour]) =>
      `<circle class="spectrum-anchor" cx="${x.toFixed(1)}" ` +
      `cy="${py(0).toFixed(1)}" r="3.5" ` +
      `fill="${colour}"/>`).join("");
  const baseline = py(Math.max(lo, 0));
  const curve = runs.map((points) => {
    let d = `M ${points[0][0].toFixed(1)} ${points[0][1].toFixed(1)}`;
    for (let i = 0; i < points.length - 1; i++) {
      const p0 = i ? points[i - 1] : points[i];
      const p1 = points[i], p2 = points[i + 1];
      const p3 = i + 2 < points.length ? points[i + 2] : p2;
      const loY = Math.min(p1[1], p2[1]), hiY = Math.max(p1[1], p2[1]);
      const clampY = (y) => Math.min(Math.max(y, loY), hiY);
      const c1 = [p1[0] + (p2[0] - p0[0]) / 6,
        clampY(p1[1] + (p2[1] - p0[1]) / 6)];
      const c2 = [p2[0] - (p3[0] - p1[0]) / 6,
        clampY(p2[1] - (p3[1] - p1[1]) / 6)];
      d += ` C ${c1[0].toFixed(1)} ${c1[1].toFixed(1)}, ` +
        `${c2[0].toFixed(1)} ${c2[1].toFixed(1)}, ` +
        `${p2[0].toFixed(1)} ${p2[1].toFixed(1)}`;
    }
    const shade = `${d} L ${points[points.length - 1][0].toFixed(1)} ` +
      `${baseline.toFixed(1)} L ${points[0][0].toFixed(1)} ` +
      `${baseline.toFixed(1)} Z`;
    return `<path class="spectrum-shade" d="${shade}" ` +
      `fill="url(#seneye-spectrum-gradient)" fill-opacity="0.28" ` +
      `stroke="none"/>` +
      `<path d="${d}" fill="none" stroke="url(#seneye-spectrum-gradient)"
      stroke-width="2.5" stroke-linecap="round"/>`;
  }).join("");
  const marks = channels.map(([channel, label, colour, nm], i) => {
    const centre = centres[i];
    const value = rgb[channel];
    // X-axis: colour word (in its channel colour) over
    // the representative wavelength, per tester ask.
    const word = channel[0].toUpperCase() + channel.slice(1);
    const foot = `<text x="${centre.toFixed(1)}" y="${h - 19}"
        fill="${colour}" font-size="11" font-weight="700"
        text-anchor="middle">${word}</text>` +
      `<text x="${centre.toFixed(1)}" y="${h - 6}" class="tick"
        text-anchor="middle">${nm} nm</text>`;
    if (value === null || value === undefined) {
      return `<text x="${centre.toFixed(1)}" y="${(py(0) - 6).toFixed(1)}"
        fill="${colour}" font-size="10" font-weight="700"
        text-anchor="middle">${label} not reported</text>${foot}`;
    }
    const shown = labels?.[channel] ?? String(value);
    const labelY = value >= 0 ? Math.max(py(value) - 10, 11)
      : Math.min(py(value) + 18, h - bottom);
    return `<circle cx="${centre.toFixed(1)}" cy="${py(value).toFixed(1)}"
        r="5" fill="${colour}"/>
      <text x="${centre.toFixed(1)}" y="${labelY}"
        fill="${colour}" font-size="11" font-weight="700"
        text-anchor="middle">${label} ${esc(shown)}%</text>${foot}`;
  }).join("");
  const grid = [...new Set([lo, 0, 50, 100, hi])]
    .filter((pct) => pct >= lo && pct <= hi).map((pct) =>
    `<line x1="${left}" y1="${py(pct)}" x2="${w - right}" y2="${py(pct)}" class="grid"/>
     <text x="${left - 4}" y="${py(pct) + 4}" class="tick" text-anchor="end">${pct}</text>`
  ).join("");
  // v0.5.41 (reporter ask): the RGB blurb lives in the
  // info modal only, not as text under the graph; the
  // bottom note carries age/mixed-widget facts only.
  const info = seneyeSpectrumInfo(disclaimer);
  return `<figure class="spectrum-curve">
    ${hideTitle ? "" : `<figcaption>${esc(title)}${seneyeRgbDots(["blue", "green", "red"])}${info}</figcaption>`}
    <svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(title)} blue green red percentages">
      <defs><linearGradient id="seneye-spectrum-gradient" x1="${left}" y1="0" x2="${w - right}" y2="0" gradientUnits="userSpaceOnUse"><stop offset="0" stop-color="#7e57c2"/><stop offset="0.167" stop-color="#42a5f5"/><stop offset="0.433" stop-color="#66bb6a"/><stop offset="0.6" stop-color="#fdd835"/><stop offset="0.867" stop-color="#ef5350"/><stop offset="1" stop-color="#b71c1c"/></linearGradient></defs>
      ${grid}${curve}${anchors}${marks}
    </svg>
    ${note ? `<p class="spectrum-note">${esc(note)}</p>` : ""}
    </figure>`;
}
// YAML config normalisation: hand-written YAML shapes are
// honoured instead of silently ignored — entities as a list
// of entity_ids (key inferred from the longest known
// suffix), a single entity_id, or {entity: id} values;
// booleans as "false"/"off"/"no" strings; capitalised
// theme/preset/language/tile/layout/look/model picks;
// readings as a comma string. Unknown shapes are dropped
// only where no honest reading exists.
function seneyeBool(value) {
  if (typeof value === "boolean") return value;
  if (typeof value === "number") return value !== 0;
  if (typeof value === "string") {
    const text = value.trim().toLowerCase();
    if (["true", "on", "yes", "1"].includes(text)) return true;
    if (["false", "off", "no", "0", ""].includes(text)) {
      return false;
    }
  }
  return value;
}
function seneyeEntityKeyFor(entityId) {
  const objectId = String(entityId).split(".").slice(1)
    .join(".").toLowerCase();
  const keys = [...KNOWN_ENTITY_KEYS, ...Object.keys(TITLES)]
    .sort((a, b) => b.length - a.length);
  return keys.find((key) => objectId === key ||
    objectId.endsWith(`_${key}`)) || null;
}
function seneyeNormalizeEntities(raw) {
  const entities = {};
  const put = (key, value) => {
    const entityId = typeof value === "string" ? value
      : value?.entity || value?.entity_id || null;
    if (key && typeof entityId === "string" && entityId) {
      entities[String(key).trim().toLowerCase()] = entityId;
    }
  };
  if (Array.isArray(raw)) {
    for (const item of raw) {
      if (typeof item === "string") {
        put(seneyeEntityKeyFor(item), item);
      } else if (item && typeof item === "object") {
        if (item.entity || item.entity_id) {
          put(item.key || seneyeEntityKeyFor(
            item.entity || item.entity_id), item);
        } else {
          for (const [key, value] of Object.entries(item)) {
            put(key, value);
          }
        }
      }
    }
  } else if (typeof raw === "string") {
    put(seneyeEntityKeyFor(raw), raw);
  } else if (raw && typeof raw === "object") {
    for (const [key, value] of Object.entries(raw)) {
      put(key, value);
    }
  }
  return entities;
}
const SENEYE_LANGUAGE_NAMES = {
  english: "en", spanish: "es", french: "fr", german: "de",
  italian: "it", portuguese: "pt", dutch: "nl", polish: "pl",
  japanese: "ja", chinese: "zh",
};
// Graph-card chip keys hidden_readings may name (generic
// reading keys pass through too). Aliases a hand-written
// YAML config might use map to the real chip key.
const SENEYE_HIDDEN_ALIASES = {
  temp: "temperature", spectrum: "raw",
  raw_spectrum: "raw", raw_rgb: "rgb",
};
function seneyeNormalizeHiddenReadings(raw) {
  const list = typeof raw === "string"
    ? raw.split(",") : Array.isArray(raw) ? raw : [];
  return [...new Set(list
    .map((key) => String(key).trim().toLowerCase())
    .map((key) => SENEYE_HIDDEN_ALIASES[key] || key)
    .filter(Boolean))];
}
const SENEYE_GRAPH_SPANS = [6, 12, 24, 72, 168, 336];
function seneyeGraphSpanHours(config) {
  const hours = Number(config?.graph_span_hours);
  return SENEYE_GRAPH_SPANS.includes(hours) ? hours : 24;
}
function seneyeGraphSpanLabel(hours) {
  return hours % 24 === 0 ? `${hours / 24}d` : `${hours}h`;
}
const SENEYE_GRAPH_BUTTON_ALIASES = {
  history: "hx", fit: "fit_limits",
  "6h": "range_6", "12h": "range_12", "24h": "range_24",
  "3d": "range_72", "7d": "range_168", "14d": "range_336",
};
function seneyeNormalizeHiddenGraphButtons(raw) {
  const list = typeof raw === "string"
    ? raw.split(",") : Array.isArray(raw) ? raw : [];
  const valid = new Set(["hx", "fit_limits",
    ...SENEYE_GRAPH_SPANS.map((h) => `range_${h}`)]);
  return [...new Set(list
    .map((key) => String(key).trim().toLowerCase())
    .map((key) => SENEYE_GRAPH_BUTTON_ALIASES[key] || key)
    .filter((key) => valid.has(key)))];
}
function seneyeNormalizeConfig(config) {
  const normalized = { ...config };
  if ("entities" in normalized) {
    normalized.entities =
      seneyeNormalizeEntities(normalized.entities);
  }
  // Legacy demo flag: no demo mode any more, and a saved
  // demo: true must never show sample readings.
  delete normalized.demo;
  for (const key of ["heater_entity",
    ...HEATER_PIECE_FIELDS.map(([key]) => key)]) {
    if (typeof normalized[key] === "string") {
      normalized[key] = normalized[key].trim();
    }
  }
  for (const key of ["show_alert", "show_status",
    "show_spectrum", "show_range_lines", "show_buttons",
    "show_stats", "graph_fit_limits", "show_bar_gauge",
    "hide_header", "hide_top_border", "hide_buttons",
    "hide_chip_row", "hide_stats_unit"]) {
    if (key in normalized) {
      normalized[key] = seneyeBool(normalized[key]);
    }
  }
  for (const key of ["theme", "preset", "tile_size",
    "layout", "look", "model", "reading",
    "spectrum_style", "graph_style"]) {
    if (typeof normalized[key] === "string") {
      normalized[key] = normalized[key].trim().toLowerCase();
    }
  }
  // Only the two graph styles exist; anything else is
  // dropped so the graph falls back to raw square steps.
  if ("graph_style" in normalized &&
      !["raw", "smooth"].includes(normalized.graph_style)) {
    delete normalized.graph_style;
  }
  if (typeof normalized.language === "string") {
    const text = normalized.language.trim().toLowerCase();
    normalized.language = SENEYE_LANGUAGE_NAMES[text] ||
      text.split("-")[0];
  }
  // Duplicate reading keys dedupe (first pick wins the
  // order): a hand-written readings list must not render
  // the same tile twice.
  if (typeof normalized.readings === "string") {
    normalized.readings = [...new Set(
      normalized.readings.split(",")
        .map((key) => key.trim().toLowerCase())
        .filter(Boolean))];
  } else if (Array.isArray(normalized.readings)) {
    normalized.readings = [...new Set(
      normalized.readings.map((key) =>
        String(key).trim().toLowerCase()).filter(Boolean))];
  }
  if ("graph_span_hours" in normalized) {
    normalized.graph_span_hours =
      seneyeGraphSpanHours(normalized);
  }
  if ("hidden_graph_buttons" in normalized) {
    normalized.hidden_graph_buttons =
      seneyeNormalizeHiddenGraphButtons(
        normalized.hidden_graph_buttons);
  }
  if ("hidden_readings" in normalized) {
    normalized.hidden_readings =
      seneyeNormalizeHiddenReadings(
        normalized.hidden_readings);
  }
  if (Array.isArray(normalized.cleared_entities)) {
    normalized.cleared_entities = [...new Set(
      normalized.cleared_entities.map((key) =>
        String(key).trim().toLowerCase()).filter(Boolean))];
  }
  return normalized;
}
// Axis time labels: time of day inside a day window;
// date + time on the 7d window, where three bare clock
// times would not say which day they belong to.
function seneyeAxisLabel(t, windowStart, windowEnd) {
  const date = new Date(t);
  if (windowEnd - windowStart > 36 * 3600000) {
    return date.toLocaleDateString(
      [], { month: "short", day: "numeric" }) + " " +
      date.toLocaleTimeString(
        [], { hour: "2-digit", minute: "2-digit" });
  }
  return date.toLocaleTimeString(
    [], { hour: "2-digit", minute: "2-digit" });
}
// One HA history response -> [timestamp, value|null]
// points. A reported 0 is a real reading (spectrum at 0
// with the lights off) and stays 0; unavailable, unknown,
// empty and non-numeric states are null gap breaks, never
// invented zeros. Rows sharing a timestamp collapse to
// the last one, so a same-instant pair cannot draw as a
// vertical bar.
function seneyeHistoryPoints(rows) {
  const byTime = new Map();
  for (const row of rows || []) {
    const t = Date.parse(row?.last_changed || row?.last_updated);
    if (!Number.isFinite(t)) continue;
    const raw = row?.state;
    let value = null;
    if (typeof raw === "number" && Number.isFinite(raw)) {
      value = raw;
    } else if (typeof raw === "string" && raw.trim() !== "" &&
        !["unavailable", "unknown"].includes(
          raw.trim().toLowerCase())) {
      const parsed = Number(raw);
      value = Number.isFinite(parsed) ? parsed : null;
    }
    byTime.set(t, [t, value]);
  }
  return [...byTime.values()].sort((a, b) => a[0] - b[0]);
}
// Split history points into drawable segments. A silent
// gap — no rows at all — is not missing data: Home
// Assistant history is change-only, so a stable reading
// writes no rows while the entity stays available, and
// silent gaps step-hold however long (v0.5.27/v0.5.29).
// An unavailable/unknown row is different, but a brief
// one is usually a Home Assistant restart, an integration
// reload, or expired login being re-authenticated — every
// graph then breaks at the same spot, each gap a different
// width because the next change-only row lands at a
// different time per reading (reporter, v0.5.30: hairline
// on temperature/pH, ~2.5h on NH3). So an unavailable
// stretch of up to 6 hours between reported points also
// step-holds the last reported value flat to the next
// reported point, like Node-RED/HA statistics do. A
// longer unavailable stretch still breaks — that is a
// real outage and the line never pretends through it —
// and if the entity is still unavailable/unknown at the
// window end the line stops at the last reported point
// instead of holding to now. (Kelvin in darkness now
// reports 0, so its line runs along the bottom overnight
// instead of ending at the last lit reading.) The soft
// threshold for adding a
// hold point follows the series' own sample spacing
// (2.5x the median spacing), floored and capped by the
// displayed period (window/96 to window/4). Real zeros
// are ordinary points and never break a segment. Hold
// points carry a third "hold" element so dot rendering
// can skip them; they are not reported points and never
// enter the Min/Avg/Max stats.
const SENEYE_UNAVAILABLE_BRIDGE_MS = 6 * 3600000;
function seneyeHistorySegments(points, windowStart, windowEnd) {
  const byTime = new Map();
  for (const point of points || []) {
    if (Number.isFinite(point?.[0])) byTime.set(point[0], point);
  }
  const sorted = [...byTime.values()]
    .sort((a, b) => a[0] - b[0]);
  const deltas = [];
  for (let i = 1; i < sorted.length; i++) {
    if (sorted[i][1] !== null && sorted[i - 1][1] !== null &&
        sorted[i][0] > sorted[i - 1][0]) {
      deltas.push(sorted[i][0] - sorted[i - 1][0]);
    }
  }
  deltas.sort((a, b) => a - b);
  const median = deltas.length
    ? deltas[Math.floor((deltas.length - 1) / 2)] : null;
  const windowMs = Number.isFinite(windowStart) &&
      Number.isFinite(windowEnd) && windowEnd > windowStart
    ? windowEnd - windowStart
    : sorted.length > 1
      ? Math.max(1, sorted[sorted.length - 1][0] - sorted[0][0])
      : 86400000;
  const softGapMs = median === null ? windowMs / 4
    : Math.min(windowMs / 4,
        Math.max(windowMs / 96, median * 2.5));
  const segments = [];
  let segment = [];
  let sawNull = false;
  for (const point of sorted) {
    if (point[1] === null) {
      if (segment.length) sawNull = true;
      continue;
    }
    if (segment.length) {
      const prev = segment[segment.length - 1];
      const gap = point[0] - prev[0];
      if (sawNull && gap > SENEYE_UNAVAILABLE_BRIDGE_MS) {
        segments.push(segment);
        segment = [];
      } else if (gap > softGapMs) {
        // Step-hold the held state flat to this point.
        segment.push([point[0], prev[1], "hold"]);
      }
    }
    sawNull = false;
    segment.push(point);
  }
  if (segment.length) {
    const lastPoint = segment[segment.length - 1];
    // Hold to the window end only while the entity is
    // still reporting that state; trailing unavailable/
    // unknown rows mean it is not, so the line stops at
    // the last reported point.
    if (!sawNull && Number.isFinite(windowEnd) &&
        windowEnd > lastPoint[0] &&
        windowEnd - lastPoint[0] > softGapMs) {
      segment.push([windowEnd, lastPoint[1], "hold"]);
    }
    segments.push(segment);
  }
  return segments;
}
// Min / Avg / Max of the reported points inside the
// displayed window (nulls never count, real zeros do),
// or null when the window holds no reported point — the
// stats line then shows nothing rather than invented
// values. Avg is the mean of the reported points.
// Kelvin is the one exception (excludeZero): its 0 is
// darkness, so Min/Avg/Max describe the lit readings
// only — otherwise Min is always 0 and Avg is dragged
// toward night. The graph itself still draws 0 at the
// bottom overnight (v0.5.31).
function seneyeHistoryStats(points, windowStart, windowEnd,
    excludeZero = false) {
  const values = (points || [])
    .filter(([t, v]) => v !== null && Number.isFinite(v) &&
      !(excludeZero && v === 0) &&
      (windowStart == null || t >= windowStart) &&
      (windowEnd == null || t <= windowEnd))
    .map(([, v]) => v);
  if (!values.length) return null;
  return {
    min: Math.min(...values),
    max: Math.max(...values),
    avg: values.reduce((sum, v) => sum + v, 0) / values.length,
    count: values.length,
  };
}
function seneyeFormatGraphValue(v) {
  return Math.abs(v) >= 100 ? String(Math.round(v))
    : Math.abs(v) >= 10 ? v.toFixed(1)
    : v.toFixed(3).replace(/0+$/, "").replace(/\.$/, "");
}
// Step-after path for a history segment: hold each
// reported value flat until the next reported point, then
// jump straight to it. Seneye readings are sampled and
// held between polls — oxygen only ever reports 7.8/7.7,
// lux/PAR/Kelvin/RGB are whole numbers, the rest are
// quantized too — so a diagonal between points invents
// in-between values that were never reported and turned
// oxygen steps into sloped notches (v0.5.37). This is
// how Home Assistant draws the same series.
function seneyeStepPath(seg, px, py) {
  let d = `M${px(seg[0][0]).toFixed(1)} ` +
    `${py(seg[0][1]).toFixed(1)}`;
  for (let i = 1; i < seg.length; i++) {
    d += ` L${px(seg[i][0]).toFixed(1)} ` +
      `${py(seg[i - 1][1]).toFixed(1)}` +
      ` L${px(seg[i][0]).toFixed(1)} ` +
      `${py(seg[i][1]).toFixed(1)}`;
  }
  return d;
}
// Smooth path for a history segment (v0.5.48, reporter
// option): a curved line through the reported points
// only. Monotone cubic (Fritsch-Carlson) in pixel space,
// so the curve passes through every reported point and
// never overshoots past a reported value — no invented
// peaks or dips between reports. Interior step-hold
// points are not reported points, so they are skipped;
// a trailing hold to the window end stays as the flat
// end point. Segment breaks (long outages) are decided
// before this, so gaps stay gaps either way.
function seneyeSmoothPath(seg, px, py) {
  const pts = seg.filter((point, i) =>
    !point[2] || i === seg.length - 1)
    .map((point) => [px(point[0]), py(point[1])]);
  if (pts.length < 3) {
    return pts.map(([x, y], i) =>
      `${i ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`)
      .join(" ");
  }
  const slopes = [];
  for (let i = 0; i < pts.length - 1; i++) {
    const dx = pts[i + 1][0] - pts[i][0];
    slopes.push(dx > 0 ? (pts[i + 1][1] - pts[i][1]) / dx : 0);
  }
  const tangents = pts.map((_, i) => {
    if (i === 0) return slopes[0];
    if (i === pts.length - 1) return slopes[slopes.length - 1];
    // Local peak/trough or flat either side: flat tangent,
    // so the curve cannot overshoot the reported point.
    if (slopes[i - 1] * slopes[i] <= 0) return 0;
    return (slopes[i - 1] + slopes[i]) / 2;
  });
  for (let i = 0; i < slopes.length; i++) {
    if (slopes[i] === 0) {
      tangents[i] = 0;
      tangents[i + 1] = 0;
    } else {
      const a = tangents[i] / slopes[i];
      const b = tangents[i + 1] / slopes[i];
      const mag = a * a + b * b;
      if (mag > 9) {
        const scale = 3 / Math.sqrt(mag);
        tangents[i] = scale * a * slopes[i];
        tangents[i + 1] = scale * b * slopes[i];
      }
    }
  }
  let d = `M${pts[0][0].toFixed(1)} ${pts[0][1].toFixed(1)}`;
  for (let i = 0; i < pts.length - 1; i++) {
    const dx = (pts[i + 1][0] - pts[i][0]) / 3;
    d += ` C${(pts[i][0] + dx).toFixed(1)} ` +
      `${(pts[i][1] + tangents[i] * dx).toFixed(1)} ` +
      `${(pts[i + 1][0] - dx).toFixed(1)} ` +
      `${(pts[i + 1][1] - tangents[i + 1] * dx).toFixed(1)} ` +
      `${pts[i + 1][0].toFixed(1)} ${pts[i + 1][1].toFixed(1)}`;
  }
  return d;
}
function seneyeGraphPath(seg, px, py, style) {
  return style === "smooth"
    ? seneyeSmoothPath(seg, px, py)
    : seneyeStepPath(seg, px, py);
}
function historySvg(points, min, max, accent,
    confirmed = true, windowStart = null, windowEnd = null,
    warning = null, fitLimits = false, graphStyle = "raw") {
  // Real timestamps on the axis (the actual 24h window, not
  // first/last point stretched to the edges), line segments
  // silent gaps and unavailable stretches up to 6h
  // step-hold flat — never a diagonal ramp — a longer
  // outage breaks, and an isolated point
  // draws as a dot.
  const w = 640, h = 230, left = 56, right = 14, top = 22,
    bottom = 28;
  const pw = w - left - right, ph = h - top - bottom;
  const numeric = points.filter((point) => point[1] !== null);
  const values = numeric.map((point) => point[1]);
  // Axis fits the data first (v0.5.37, reporter O2 graph):
  // forcing a far-away limit into the scale squashed a
  // 7.7-7.8 ppm oxygen series into a 5.8-8.0 axis, so its
  // 0.1 steps drew as shallow notches while Home Assistant
  // zoomed in and showed square steps. A limit joins the
  // axis only when it lies within twice the data span of
  // the data; a farther limit draws as a dashed edge line
  // labelled below/above the graph instead (rangeLine),
  // so it is still shown, just not at the cost of hiding
  // the readings. A near-flat series gets a minimum span
  // of 1% of its level so tiny noise is not a cliff.
  const dataLo = Math.min(...values);
  const dataHi = Math.max(...values);
  const mid = (dataLo + dataHi) / 2;
  const effSpan = Math.max(dataHi - dataLo,
    Math.abs(mid) * 0.01, 1e-9);
  const reach = effSpan * 2;
  let lo = mid - effSpan / 2, hi = mid + effSpan / 2;
  // Fit-to-limits (v0.5.46, reporter option): every limit
  // line joins the axis however far it lies, so how far
  // into the limits the readings sit is visible. Default
  // stays fit-to-readings above. No limits = same graph.
  for (const limit of [min, warning]) {
    if (limit !== null &&
        (fitLimits || limit >= dataLo - reach)) {
      lo = Math.min(lo, limit);
    }
  }
  if (max !== null && (fitLimits || max <= dataHi + reach)) {
    hi = Math.max(hi, max);
  }
  if (fitLimits) {
    for (const limit of [min, warning, max]) {
      if (limit !== null) {
        lo = Math.min(lo, limit);
        hi = Math.max(hi, limit);
      }
    }
  }
  const span = hi - lo || 1;
  const pad = span * 0.08;
  const y0 = lo - pad, y1 = hi + pad;
  const t1 = windowEnd ?? points[points.length - 1][0];
  const t0 = windowStart ?? (t1 - 86400000);
  const px = (t) => left +
    ((t - t0) / Math.max(1, t1 - t0)) * pw;
  const py = (v) => top + ((y1 - v) / (y1 - y0)) * ph;
  const segments = seneyeHistorySegments(points, t0, t1);
  // Shading is a smooth vertical gradient under the curve,
  // coloured by value against the user's limits (reporter:
  // above the limit red, below the limit dodger blue):
  // dodger blue below min, green inside the range, amber
  // at max, red above it. A warning line (NH3/NH4) makes
  // green below warning, amber warning-to-max, red above
  // max. One limit only colours its side;
  // no confirmed limits keeps the plain height gradient
  // (green low, through yellow, to orange/red high).
  // Never flat per-segment in/out columns: an excursion
  // must not paint the whole column under it one colour.
  const offsetOf = (v) => Math.min(1, Math.max(0,
    (v - y0) / (y1 - y0)));
  const gradientStops = (() => {
    const loLim = confirmed ? min : null;
    const hiLim = confirmed ? max : null;
    const warnLim = confirmed ? warning : null;
    // Whole axis on one side of a limit (far limit kept
    // off the axis, v0.5.37): solid judging colour, never
    // a gradient implying the limit is just off-screen.
    if (loLim !== null && y1 <= loLim) {
      return [[0, "#1e90ff"], [1, "#1e90ff"]];
    }
    if (hiLim !== null && y0 >= hiLim) {
      return [[0, "#e53935"], [1, "#e53935"]];
    }
    if (loLim === null && warnLim === null &&
        hiLim !== null && y1 <= hiLim) {
      return [[0, "#43a047"], [1, "#66bb6a"]];
    }
    if (warnLim !== null && hiLim !== null &&
        y1 <= warnLim) {
      return [[0, "#43a047"], [1, "#66bb6a"]];
    }
    if (warnLim !== null && hiLim !== null) {
      return [[0, "#43a047"], [offsetOf(warnLim), "#fb8c00"],
        [offsetOf((warnLim + hiLim) / 2), "#f57c00"],
        [offsetOf(hiLim), "#e53935"], [1, "#e53935"]];
    }
    if (loLim !== null && hiLim !== null) {
      return [[0, "#1e90ff"], [offsetOf(loLim), "#43a047"],
        [offsetOf((loLim + hiLim) / 2), "#9ccc65"],
        [offsetOf(hiLim), "#fb8c00"], [1, "#e53935"]];
    }
    if (hiLim !== null) {
      return [[0, "#43a047"], [offsetOf(hiLim), "#fb8c00"],
        [1, "#e53935"]];
    }
    if (loLim !== null) {
      return [[0, "#1e90ff"], [offsetOf(loLim), "#43a047"],
        [1, "#66bb6a"]];
    }
    return [[0, "#00897b"], [0.38, "#43a047"],
      [0.62, "#fdd835"], [0.82, "#fb8c00"], [1, "#e53935"]];
  })().map(([offset, colour]) =>
    `<stop offset="${offset.toFixed(3)}" stop-color="${colour}"/>`
  ).join("");
  const paths = segments.map((seg) => {
    if (seg.length === 1) {
      return `<circle class="history-isolated" cx="${px(seg[0][0]).toFixed(1)}" cy="${py(seg[0][1]).toFixed(1)}" r="5" fill="url(#seneye-history-gradient)"/>`;
    }
    const line = seneyeGraphPath(seg, px, py, graphStyle);
    // Shade only a segment wide enough to read as an area:
    // closing a near-vertical sliver to the baseline drew
    // as a solid vertical bar (reporter screenshot).
    const wide = px(seg[seg.length - 1][0]) - px(seg[0][0]) >= 12;
    const shade = !wide ? "" :
      `<path class="history-shade" d="${line} ` +
      `L${px(seg[seg.length - 1][0]).toFixed(1)} ` +
      `${py(y0).toFixed(1)} L${px(seg[0][0]).toFixed(1)} ` +
      `${py(y0).toFixed(1)} Z" ` +
      `fill="url(#seneye-history-gradient)" opacity=".38"/>`;
    return shade +
      `<path class="history-line" d="${line}" fill="none" ` +
      `stroke="url(#seneye-history-gradient)" stroke-width="3.5" ` +
      `stroke-linejoin="round" stroke-linecap="round"/>`;
  }).join("");
  const fmt = seneyeFormatGraphValue;
  const grid = [y0, (y0 + y1) / 2, y1].map((v) =>
    `<line x1="${left}" y1="${py(v)}" x2="${w - right}" y2="${py(v)}" class="grid"/>
     <text x="${left - 6}" y="${py(v) + 5}" class="tick" text-anchor="end">${fmt(v)}</text>`
  ).join("");
  // Limit line colours (reporter ask): min line green,
  // max line red, warning line orange. Unconfirmed
  // limits stay grey — they judge nothing. The value
  // shading above is separate and unchanged.
  const rangeLine = (v, label) => {
    if (v === null) return "";
    const isWarning = label === "warning";
    const stroke = !confirmed ? "#9e9e9e"
      : label === "max" ? "#e53935"
      : isWarning ? "#fb8c00" : "#43a047";
    const text = !confirmed ? "#bdbdbd"
      : label === "max" ? "#ef5350"
      : isWarning ? "#ffb74d" : "#66bb6a";
    const name = isWarning
      ? (confirmed ? "Your warning" : "Unconfirmed warning")
      : (confirmed
        ? `Your limit ${label}` : `Unconfirmed limit ${label}`);
    // Far limit kept off the axis (v0.5.37): dashed line
    // on the nearer edge, labelled which way it lies, so
    // the limit is still shown without squashing the data.
    const off = v < y0 ? "below" : v > y1 ? "above" : null;
    const lineY = off === "below" ? top + ph
      : off === "above" ? top : py(v);
    const labelY = off === "above" ? lineY + 16 : lineY - 5;
    return `<line x1="${left}" y1="${lineY}" x2="${w - right}" y2="${lineY}"
       stroke="${stroke}" stroke-width="2" stroke-dasharray="7 5"/>
     <text x="${left + 6}" y="${labelY}" fill="${text}" font-size="13"
       font-weight="700" text-anchor="start">${name} ${v}${off ? ` (${off} graph)` : ""}</text>`;
  };
  const last = numeric[numeric.length - 1];
  const timeLabel = (t) => seneyeAxisLabel(t, t0, t1);
  return `<svg class="history-graph" data-history-svg="reading" data-graph-style="${graphStyle === "smooth" ? "smooth" : "raw"}" data-t0="${t0}" data-t1="${t1}" data-y0="${y0}" data-y1="${y1}" data-left="${left}" data-pw="${pw}" data-top="${top}" data-ph="${ph}" viewBox="0 0 ${w} ${h}" role="img" aria-label="history graph">
    <defs><linearGradient id="seneye-history-gradient" x1="0" y1="${py(y0).toFixed(1)}" x2="0" y2="${py(y1).toFixed(1)}" gradientUnits="userSpaceOnUse">${gradientStops}</linearGradient></defs>
    ${grid}
    ${rangeLine(min, "min")}${rangeLine(warning, "warning")}${rangeLine(max, "max")}
    ${paths}
    <circle cx="${px(last[0])}" cy="${py(last[1])}" r="5" style="fill:${esc(accent)}"/>
    <text x="${px(last[0]) - 8}" y="${Math.max(py(last[1]) - 10, 15)}" class="tick"
      font-weight="700" text-anchor="end">${last[1]}</text>
    <text x="${left}" y="${h - 8}" class="tick">${esc(timeLabel(t0))}</text>
    <text x="${left + pw / 2}" y="${h - 8}" class="tick" text-anchor="middle">${esc(timeLabel(t0 + (t1 - t0) / 2))}</text>
    <text x="${w - right}" y="${h - 8}" class="tick" text-anchor="end">${esc(timeLabel(t1))}</text>
    <g class="history-hover" hidden><line class="history-hover-line" y1="${top}" y2="${top + ph}"/><circle class="history-hover-dot" r="6"/><text class="history-hover-text" text-anchor="middle"></text></g>
  </svg>`;
}
function rgbHistorySvg(series, windowStart, windowEnd,
    graphStyle = "raw") {
  // RAW RGB history: the three reported spectrum sensors
  // as three lines (red/green/blue), each with a faint
  // fill of its own colour. Spectrum points are sparse, so
  // short gaps join (dots kept on the reported points);
  // silent stretches and unavailable stretches up to 6h
  // step-hold; a longer outage breaks the line. A channel with no points is named in
  // the legend as no data, never drawn as zero.
  const w = 640, h = 230, left = 56, right = 14, top = 22,
    bottom = 28;
  const pw = w - left - right, ph = h - top - bottom;
  const channels = [["red", "R", "#ef5350"],
    ["green", "G", "#66bb6a"], ["blue", "B", "#42a5f5"]];
  const values = channels.flatMap(([c]) =>
    (series[c] || []).filter(([, v]) => v !== null)
      .map(([, v]) => v));
  const lo = Math.min(0, ...values), hi = Math.max(100, ...values);
  const px = (t) => left +
    ((t - windowStart) / Math.max(1, windowEnd - windowStart)) * pw;
  const py = (v) => top + ((hi - v) / (hi - lo || 1)) * ph;
  // Same rule as every history series: silent gaps and
  // unavailable stretches up to 6h step-hold the held
  // value flat, a longer outage breaks; a reported 0
  // (lights off)
  // is a real point and joins like any other.
  const paths = channels.map(([channel, , colour]) => {
    const segments = seneyeHistorySegments(
      series[channel] || [], windowStart, windowEnd);
    if (!segments.length) return "";
    return segments.map((seg) => {
      const dots = seg.filter((point) => !point[2])
        .map(([t, v]) =>
        `<circle class="rgb-point" cx="${px(t).toFixed(1)}" cy="${py(v).toFixed(1)}" ` +
        `r="3.5" fill="${colour}"/>`).join("");
      if (seg.length === 1) return dots;
      const line = seneyeGraphPath(seg, px, py, graphStyle);
      // No shade on a near-vertical sliver: closing it to
      // the baseline drew as a solid vertical bar.
      const wide = px(seg[seg.length - 1][0]) - px(seg[0][0]) >= 12;
      const shade = !wide ? "" :
        `<path class="rgb-shade" d="${line} ` +
        `L${px(seg[seg.length - 1][0]).toFixed(1)} ` +
        `${py(lo).toFixed(1)} L${px(seg[0][0]).toFixed(1)} ` +
        `${py(lo).toFixed(1)} Z" fill="${colour}" opacity=".16"/>`;
      return shade +
        `<path class="rgb-line" d="${line}" fill="none" stroke="${colour}" ` +
        `stroke-width="3" stroke-linejoin="round" stroke-linecap="round"/>` +
        dots;
    }).join("");
  }).join("");
  const legend = channels.map(([channel, label, colour], i) => {
    const has = (series[channel] || []).some(([, v]) => v !== null);
    return `<circle class="rgb-legend-dot" cx="${left + i * 110 + 5}" cy="10" r="5" fill="${colour}"/>` +
      `<text x="${left + i * 110 + 15}" y="14" fill="${colour}" ` +
      `font-size="13" font-weight="700">${label} ${channel}` +
      `${has ? "" : " (no data)"}</text>`;
  }).join("");
  const grid = [lo, (lo + hi) / 2, hi].map((v) =>
    `<line x1="${left}" y1="${py(v)}" x2="${w - right}" y2="${py(v)}" class="grid"/>
     <text x="${left - 6}" y="${py(v) + 5}" class="tick" text-anchor="end">${Math.round(v)}</text>`
  ).join("");
  const timeLabel = (t) =>
    seneyeAxisLabel(t, windowStart, windowEnd);
  return `<svg class="history-graph" data-history-svg="rgb" data-graph-style="${graphStyle === "smooth" ? "smooth" : "raw"}" data-t0="${windowStart}" data-t1="${windowEnd}" data-y0="${lo}" data-y1="${hi}" data-left="${left}" data-pw="${pw}" data-top="${top}" data-ph="${ph}" viewBox="0 0 ${w} ${h}" role="img" aria-label="RAW RGB history graph">
    ${legend}${grid}${paths}
    <text x="${left}" y="${h - 8}" class="tick">${esc(timeLabel(windowStart))}</text>
    <text x="${left + pw / 2}" y="${h - 8}" class="tick" text-anchor="middle">${esc(timeLabel(windowStart + (windowEnd - windowStart) / 2))}</text>
    <text x="${w - right}" y="${h - 8}" class="tick" text-anchor="end">${esc(timeLabel(windowEnd))}</text>
    <g class="history-hover" hidden><line class="history-hover-line" y1="${top}" y2="${top + ph}"/><circle class="history-hover-dot" r="6"/><text class="history-hover-text" text-anchor="middle"></text></g>
  </svg>`;
}
class SeneyeBaseCard extends HTMLElement {
  kind = "full";
  setConfig(config) {
    if (!config || typeof config !== "object") {
      throw new Error("seneye-card: config must be a map");
    }
    this._config = seneyeNormalizeConfig(config);
    const span = seneyeGraphSpanHours(this._config);
    if (this._configSpan !== span) {
      this._configSpan = span;
      this._historyHours = undefined;
      if (this._historyKey) this._history = null;
    }
    this._render();
  }

  _graphHours() {
    return this._historyHours ||
      seneyeGraphSpanHours(this._config);
  }

  _hiddenGraphButtons() {
    return new Set(seneyeNormalizeHiddenGraphButtons(
      this._config?.hidden_graph_buttons));
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
    // Graph card: a default reading is selected and its
    // history loads as soon as Home Assistant data arrives,
    // with no tap needed. A load attempted before hass (or
    // before the entity existed) is retried here instead of
    // leaving the panel stuck on Loading/error.
    if (this.kind === "graph") {
      const key = this._graphReading();
      // Only pre-hass / entity-appeared errors retry; a
      // real history API failure must not retry on every
      // hass update (5-min stale refresh covers recovery).
      const retryable = this._history?.retryable &&
        this._entities()[key] && hass?.callApi;
      if (key && (this._historyKey !== key || retryable)) {
        this._loadHistory(key);
      }
    }
    // An open history graph refreshes itself when stale
    // (5 min), instead of showing old points as current.
    if (this._historyKey && !this._history?.loading &&
        Date.now() - (this._historyLoadedAt || 0) > 300000) {
      this._historyLoadedAt = Date.now();
      this._loadHistory(this._historyKey);
    }
  }

  getCardSize() {
    return { full: 8, readings: 4, light: 6, status: 4,
      compact: 2, graph: 7 }[this.kind] || 8;
  }

  getGridOptions() {
    // Hand-added cards default to a full section column
    // (12 units) with a 6-unit floor, so a graph card
    // dropped into a sections view is never squeezed
    // into a narrow strip with wrapping titles.
    return { columns: 12, min_columns: 6 };
  }

  // Which readings this card shows by default (no pick made).
  _defaultRows() {
    if (this.kind === "readings") return WATER;
    if (this.kind === "light") return LIGHT;
    if (this.kind === "compact") {
      return ["temperature", "ph", "nh3", "o2"]
        .map((key) => ALL_READINGS.find(([k]) => k === key));
    }
    return [];
  }

  // Entity map as rendered. With a picked device_id, a
  // configured entity that no longer exists in HA (renamed
  // entity_id) is re-resolved from that device's current
  // entities at render time; a configured entity that
  // still exists (a deliberate manual pick) always wins,
  // and a picker the user cleared stays cleared. The
  // saved config is never mutated here.
  _entities() {
    const configured = this._config?.entities || {};
    const deviceId = this._config?.device_id;
    if (!this._hass) return configured;
    if (this._entitiesCache?.hass === this._hass &&
        this._entitiesCache.config === this._config &&
        this._entitiesCache.states === this._hass.states &&
        this._entitiesCache.registry === this._hass.entities &&
        this._entitiesCache.devices === this._hass.devices) {
      return this._entitiesCache.entities;
    }
    const cleared = new Set(
      Array.isArray(this._config.cleared_entities)
        ? this._config.cleared_entities : []);
    const entities = { ...configured };
    // Nothing picked at all (card-picker preview whose
    // stub HA built without hass, or a bare YAML card):
    // auto-pick the live tank for display. The saved
    // config is never mutated; a card with any pick, a
    // device_id, or cleared pickers is left exactly as
    // configured.
    if (!deviceId && !cleared.size &&
        !Object.values(configured).some(Boolean)) {
      const device = seneyeBestDevice(this._hass);
      if (device) {
        Object.assign(entities,
          seneyeEntitiesForDevice(this._hass, device.id));
      }
    }
    const exists = (entityId) => !!(entityId &&
      (this._hass.states?.[entityId] ||
       this._hass.entities?.[entityId]));
    if (deviceId) {
      const found = seneyeEntitiesForDevice(
        this._hass, deviceId);
      for (const [key, entityId] of Object.entries(found)) {
        if (cleared.has(key)) continue;
        if (!exists(configured[key])) entities[key] = entityId;
      }
    } else {
      // Older/copied card configs predate newer entities:
      // they carry the reading entities but no spectrum
      // entities (RAW chip) and/or no newer limit entities,
      // and no device_id, so those never showed until the
      // card was rebuilt in the editor. Fill ONLY the
      // missing spectrum/limit keys, from the one Seneye
      // device the configured entities belong to; failing
      // that (no registry), from sibling entity ids sharing
      // the configured entities' prefix
      // (sensor.reef_temperature -> sensor.reef_light_red,
      // sensor.reef_par_min_limit) when those siblings
      // actually exist. An explicit show_spectrum: false
      // blocks only the spectrum keys; a picker the user
      // cleared stays cleared; entities that exist nowhere
      // fill nothing (no dead chip, no invented line).
      const spectrumKeys = this._config?.show_spectrum ===
          false ? [] : ["light_red", "light_green",
        "light_blue", "lux_light_red", "lux_light_green",
        "lux_light_blue"];
      const limitKeys = Object.values(RANGES).flatMap(
        (range) => Object.values(range));
      // Late Lux/Kelvin: a tank that starts reporting them
      // after the card was saved gets them resolved the
      // same way; _supported still requires an actual
      // report, so an unreported standard entity filling
      // here stays hidden.
      const lateKeys = ["lux", "kelvin"];
      const anchor = seneyeAnchorDeviceId(
        this._hass, configured);
      const found = anchor
        ? seneyeEntitiesForDevice(this._hass, anchor) : {};
      // Renamed entities: a configured pick that no longer
      // exists in HA re-resolves from the one device the
      // surviving picks belong to, for every key — not
      // only spectrum/limits. A pick that still exists
      // (deliberate manual pick) always wins, and a picker
      // cleared on purpose stays cleared.
      for (const [key, entityId] of Object.entries(found)) {
        if (cleared.has(key)) continue;
        if (configured[key] && !exists(configured[key])) {
          entities[key] = entityId;
        }
      }
      for (const key of [...spectrumKeys, ...limitKeys,
          ...lateKeys]) {
        if (cleared.has(key) || exists(configured[key])) {
          continue;
        }
        if (found[key]) {
          entities[key] = found[key];
          continue;
        }
        // Late Lux/Kelvin fill only from the anchored
        // device's own entities, never a sibling-prefix
        // guess: existence of a same-prefix lux entity is
        // not proof this tank reports Lux.
        if (lateKeys.includes(key)) continue;
        // Sibling-prefix fallback, unambiguous only: every
        // configured entity that yields a prefix must agree
        // on the same candidate.
        const candidates = new Set();
        for (const [otherKey, entityId] of
            Object.entries(configured)) {
          const field = ENTITY_FIELD_BY_KEY[otherKey];
          if (!field || typeof entityId !== "string") {
            continue;
          }
          const [domain, ...rest] = entityId.split(".");
          const objectId = rest.join(".");
          for (const suffix of field[3]) {
            if (objectId === suffix ||
                objectId.endsWith(`_${suffix}`)) {
              const prefix = objectId.slice(
                0, objectId.length - suffix.length);
              // Candidate ids use the field's known name
              // suffixes (par_min_limit, not just the config
              // key par_safe_min), sensor domain: the line
              // sensor is what graphs/judging read.
              const wanted = ENTITY_FIELD_BY_KEY[key]?.[3] ||
                [key];
              for (const want of wanted) {
                const candidate =
                  `sensor.${prefix}${want}`;
                if (this._hass.states?.[candidate]) {
                  candidates.add(candidate);
                }
              }
            }
          }
        }
        if (candidates.size === 1) {
          entities[key] = [...candidates][0];
        }
      }
    }
    this._entitiesCache = {
      hass: this._hass, config: this._config, entities,
      states: this._hass.states,
      registry: this._hass.entities,
      devices: this._hass.devices };
    return entities;
  }

  _genericKeys() {
    return seneyeGenericKeys(this._entities());
  }

  _hiddenReadings() {
    return new Set(seneyeNormalizeHiddenReadings(
      this._config?.hidden_readings));
  }

  // Every chip this graph card could show, before the
  // hidden_readings pick: configured supported readings,
  // RGB/RAW while spectrum is on, generic readings, and a
  // picked reading even when missing (marked, never
  // swapped for a different reading).
  _graphChipCandidates() {
    const picked = [this._graphPick, this._config?.reading];
    const keys = [...ALL_READINGS.map(([key]) => key),
      ...(this._showRgbChip() ? ["rgb"] : []),
      ...(this._showRawChip() ? ["raw"] : []),
      ...this._genericKeys()].filter((key) =>
        key === "raw" ? this._showRawChip()
        : key === "rgb" ? this._showRgbChip()
        : picked.includes(key) ||
          (this._supported(key) && this._entities()[key]));
    // Nothing picked or configured yet: the temperature
    // chip is the honest placeholder, as before.
    return keys.length ? keys : ["temperature"];
  }

  _visibleGraphKeys() {
    const hidden = this._hiddenReadings();
    return this._graphChipCandidates()
      .filter((key) => !hidden.has(key));
  }

  _graphReading() {
    // A picked reading stays picked even when its entity is
    // missing/unavailable/unsupported on this model: its own
    // placeholder shows, a different reading is never
    // substituted. Only with nothing picked does the first
    // configured reading (then temperature) apply.
    // hidden_readings is the one exception: a hidden pick
    // falls back to the first shown chip, and hiding every
    // chip graphs nothing (a note shows instead).
    // hide_chip_row is the one-reading panel: the Parameter
    // selector's pick graphs even if it is also listed in
    // hidden_readings, because there is no chip row to
    // pick from.
    const valid = (key) => (key === "rgb" || key === "raw")
      ? this._config?.show_spectrum !== false
      : typeof key === "string" &&
        (Object.hasOwn(TITLES, key) ||
         seneyeIsGenericKey(key));
    if (this._config?.hide_chip_row === true) {
      if (valid(this._config?.reading)) {
        return this._config.reading;
      }
      if (valid(this._graphPick)) return this._graphPick;
      const first = this._graphChipCandidates().find((key) =>
        key === "rgb" || key === "raw" ||
        (this._supported(key) && this._entities()[key]));
      return first || "temperature";
    }
    const visible = this._visibleGraphKeys();
    if (!visible.length &&
        this._hiddenReadings().size) {
      return null;
    }
    if (valid(this._graphPick) &&
        visible.includes(this._graphPick)) {
      return this._graphPick;
    }
    if (valid(this._config?.reading) &&
        visible.includes(this._config.reading)) {
      return this._config.reading;
    }
    // Hidden (or unpicked) Parameter: first shown chip
    // with a real entity, else the first shown chip.
    const first = visible.find((key) =>
      key === "rgb" || key === "raw" ||
      (this._supported(key) && this._entities()[key]));
    if (first) return first;
    if (visible.length) return visible[0];
    const anyFirst = [...ALL_READINGS.map(([key]) => key),
      ...this._genericKeys()].find((key) =>
      this._supported(key) && this._entities()[key]);
    return anyFirst || "temperature";
  }

  // Why a configured/picked thing cannot show a real value,
  // or null when it can. The real reason, never a silent
  // vanish and never a guessed value in its place.
  _missingReason(key) {
    const entityId = this._entities()[key];
    if (!entityId) return "entity not picked";
    if (!this._hass) return "waiting for Home Assistant";
    const state = this._hass.states?.[entityId];
    if (!state) return `entity not found (${entityId})`;
    if (state.state === "unavailable") return "unavailable";
    if (state.state === "unknown") return "unknown";
    return null;
  }

  _showStatus() {
    return this._config?.show_status !== false;
  }

  // Tank model: strategy dashboard writes it, else the
  // picked device, else the device the entities belong to.
  _model() {
    const cacheKey = `${this._config?.model || ""}|` +
      `${this._config?.device_id || ""}|` +
      Object.values(this._config?.entities || {}).join(",");
    if (this._modelCache?.key === cacheKey &&
        this._modelCache.hass === this._hass &&
        this._modelCache.registry === this._hass?.entities &&
        this._modelCache.devices === this._hass?.devices) {
      return this._modelCache.model;
    }
    let model = seneyeModelKey(this._config?.model);
    if (!model) {
      const deviceId = this._config?.device_id ||
        seneyeAnchorDeviceId(this._hass, this._config?.entities);
      model = deviceId ? seneyeDevices(this._hass)
        .find((d) => d.id === deviceId)?.model || null : null;
    }
    this._modelCache = { key: cacheKey, hass: this._hass,
      registry: this._hass?.entities,
      devices: this._hass?.devices, model };
    return model;
  }

  _supported(key) {
    // Reported keys come from the live entities, never
    // from the config alone: a Lux/Kelvin entity that
    // registers (or starts reporting) after the card was
    // saved must count on the next hass update, not stay
    // hidden behind a cache keyed only on the config.
    // The cache is keyed on the live states/registries,
    // so any hass change recomputes it.
    const cache = this._reportedCache;
    if (!cache || cache.config !== this._config ||
        cache.hass !== this._hass ||
        cache.states !== this._hass?.states ||
        cache.registry !== this._hass?.entities) {
      const entities = this._entities();
      // A deliberate config pick counts as reported (its
      // tile placeholders when unavailable); an entity the
      // card merely resolved at render time does not —
      // Lux/Kelvin still need an actual report below.
      const reported = new Set(Object.entries(
        this._config?.entities || {})
        .filter(([, value]) => value).map(([k]) => k));
      for (const reportedKey of seneyeReportedFromStates(
          this._hass, Object.values(entities))) {
        reported.add(reportedKey);
      }
      for (const [entityKey, entityId] of
          Object.entries(entities)) {
        if (entityId && seneyeStateReported(
            this._hass?.states?.[entityId])) {
          reported.add(entityKey);
        }
      }
      // Late-registered spectrum/limit siblings the card
      // resolved at render time are in `entities` above;
      // a device pick also proves its device's reported
      // keys even before every pick is filled.
      if (this._config?.device_id) {
        const device = seneyeDevices(this._hass)
          .find((d) => d.id === this._config.device_id);
        for (const reportedKey of seneyeReportedFromStates(
            this._hass, device?.entityIds)) {
          reported.add(reportedKey);
        }
      }
      this._reportedCache = {
        config: this._config, hass: this._hass,
        states: this._hass?.states,
        registry: this._hass?.entities, reported };
    }
    return seneyeSupportedKey(
      this._model(), key, this._reportedCache.reported);
  }

  _state(key) {
    const entityId = this._entities()[key];
    if (!entityId || !this._hass) return null;
    const state = this._hass.states[entityId];
    if (!state) return null;
    if (["unavailable", "unknown"].includes(state.state)) {
      // Attributes still carry real flags (disconnected /
      // stale / age) even when the state itself is unknown.
      return { value: null, unit: "", raw: state.state,
        live: state.attributes?.live,
        maintenanceActive:
          state.attributes?.maintenance_active,
        attributes: state.attributes || {} };
    }
    const value = Number(state.state);
    const trend = Number(state.attributes?.trend);
    return {
      value: Number.isFinite(value) ? value : null,
      unit: state.attributes?.unit_of_measurement || "",
      raw: state.state,
      // Spectrum provenance: which widget supplied the
      // point and when it was measured. The curve is titled
      // from this, never from a model guess.
      widget: state.attributes?.widget || null,
      measuredAt: state.attributes?.measured_at || null,
      unchangedSince: state.attributes?.values_unchanged_since || null,
      fetchedAt: state.attributes?.fetched_at || null,
      // Seneye trend attribute (temperature/NH3/pH/light):
      // >0 rising, <0 falling, 0 steady. Absent = no arrow.
      trend: state.attributes?.trend === undefined ||
        !Number.isFinite(trend) ? null : trend,
      // Judgement gate from the backend: live === false
      // means stale/disconnected — the value is the last
      // one, not current data, and must never banner or
      // judge as live. Absent (hand-made/older entity)
      // judges as before. maintenance_active suppresses
      // card alerts while maintenance is on.
      live: state.attributes?.live,
      maintenanceActive:
        state.attributes?.maintenance_active,
      attributes: state.attributes || {},
    };
  }

  _rangeState(key) {
    // Limit judgement needs a real number; unavailable limit
    // entities mean "no judgement", never a false alarm.
    const state = this._state(key);
    return state && state.value !== null ? state.value : null;
  }

  // User-limit bounds for a reading: which bounds the limit
  // definition has, their real values, whether each bound is
  // confirmed (the integration's limit entities carry
  // confirmed=false until the user confirms a preset in
  // Safety ranges; an entity with no such attribute is the
  // user's own pick and counts as their limit), and why any
  // bound cannot be judged. The original water bounds are
  // always required; NH4/light bounds and the warning bound
  // are required only once configured, so a hand-made card
  // from before those limits existed stays plain instead
  // of turning "not checked".
  _rangeInfo(key) {
    const def = RANGES[key] || {};
    const entities = this._entities();
    const anyConfigured = Object.values(def)
      .some((boundKey) => entities[boundKey]);
    const bound = (boundKey, required) => {
      if (!boundKey) return { defined: false, value: null,
        confirmed: true, configured: false, required: false };
      const state = this._state(boundKey);
      const value = state && state.value !== null
        ? state.value : null;
      const confirmed =
        state?.attributes?.confirmed !== false;
      return { defined: true, value, confirmed,
        configured: Boolean(entities[boundKey]),
        required: Boolean(required),
        reason: value === null
          ? (this._missingReason(boundKey) || "not a number")
          : !confirmed
            ? "user limits unconfirmed — not judged; " +
              "confirm in Configure → Safety ranges"
            : null };
    };
    const alwaysRequired = ["temperature", "ph", "nh3", "o2"]
      .includes(key);
    const min = bound(def.min, alwaysRequired || anyConfigured);
    const max = bound(def.max, alwaysRequired || anyConfigured);
    const warning = bound(def.warning,
      Boolean(def.warning && entities[def.warning]));
    const bounds = [min, max, warning]
      .filter((b) => b.defined);
    const required = bounds.filter((b) => b.required);
    return { min, max, warning, anyConfigured,
      unconfirmed: bounds.some(
        (b) => b.configured && b.value !== null && !b.confirmed),
      complete: required.length > 0 &&
        required.every((b) => b.value !== null && b.confirmed) };
  }

  // "bad" only on a real confirmed min/max crossed; "warn"
  // in the NH3/NH4 warning zone; "good" only when every
  // required bound is real, confirmed and the value is
  // inside; anything else is "unknown" — never an implied
  // in-range, and never judged against an unconfirmed
  // preset suggestion. Light/NH4 with no limit entities
  // configured at all stay plain (no judgement invented).
  _judge(key, value) {
    if (!RANGES[key]) return "";
    // Lines and warning both turned off: no judgement
    // presentation at all, rather than a grey not-checked
    // colour for a check the user switched off.
    if (this._config?.show_range_lines === false &&
        this._config?.show_alert === false) return "";
    const { min, max, warning, complete, anyConfigured } =
      this._rangeInfo(key);
    if (!anyConfigured &&
        !["temperature", "ph", "nh3", "o2"].includes(key)) {
      return "";
    }
    if (value === null || value === undefined) return "unknown";
    // A light reading at 0 is lights-off darkness, not a
    // below-min breach: neutral, never coloured as an
    // alarm (Kelvin 0 at night, v0.5.31; PAR/Lux/Light
    // the same). Light never banners either (ALERT_KEYS).
    if (["par", "lux", "kelvin", "light"].includes(key) &&
        value === 0) return "";
    // Stale/disconnected reading: not judged as live.
    if (this._state(key)?.live === false) return "unknown";
    if ((min.confirmed && min.value !== null &&
          value < min.value) ||
        (max.confirmed && max.value !== null &&
          value > max.value)) return "bad";
    if (warning.confirmed && warning.value !== null &&
        value >= warning.value) return "warn";
    return complete ? "good" : "unknown";
  }

  _judgeReason(key) {
    if (this._state(key)?.live === false) {
      return "stale readings — not judged as live";
    }
    return this._rangeInfo(key).unconfirmed
      ? "limits unconfirmed — not judged"
      : "user limits not checked";
  }

  // Maintenance on, from any real source: the status or a
  // reading entity's maintenance_active attribute, or the
  // maintenance switch itself. Unknown/absent never counts
  // as on, so alerts are only suppressed on a real signal.
  _maintenanceActive() {
    if (this._state("status")?.maintenanceActive === true) {
      return true;
    }
    if (this._state("maintenance_switch")?.raw === "on") {
      return true;
    }
    return ALERT_KEYS.some(
      (key) => this._state(key)?.maintenanceActive === true);
  }

  // Readings the alert strip is responsible for: the water
  // readings (never light, never the warning zone) whose
  // reading or limit entity is configured, plus any in the
  // tile pick. NH4 joins only once its max limit is
  // configured. Unticking a tile/graph never silences its
  // warning -- the strategy dashboard hands the warning
  // entities over even for unticked readings. With nothing
  // configured at all the default water readings
  // placeholder as not checked, never an implied all-clear.
  _alertKeys() {
    const entities = this._entities();
    const picked = Array.isArray(this._config?.readings)
      ? this._config.readings : [];
    const keys = ALERT_KEYS.filter((key) => {
      if (!this._supported(key)) return false;
      if (key === "nh4") {
        return Boolean(entities[RANGES.nh4.max]);
      }
      return Boolean(entities[key] ||
        Object.values(RANGES[key])
          .some((bound) => entities[bound]) ||
        picked.includes(key));
    });
    if (keys.length) return keys;
    return ["temperature", "ph", "nh3", "o2"].filter((key) =>
      this._supported(key));
  }

  _alertInfo() {
    // Maintenance suppresses card alerts: readings move
    // around during tank work, and Seneye's own alert
    // suppression is on. One plain note says alerts are
    // paused — never a silent all-clear, and never the
    // out-of-limits banner itself.
    if (this._maintenanceActive()) {
      return { alerts: [], alertKinds: [], unknown: [
        "Maintenance on — out-of-limits alerts paused " +
        "until maintenance is off"] };
    }
    const alerts = [];
    const alertKinds = [];
    const unknown = [];
    // Unknowns are consolidated: one unconfirmed line and
    // one not-checked line naming every affected reading,
    // never the same note repeated per reading, and never
    // a second strip duplicating an alerted reading.
    const unconfirmedKeys = [];
    const unchecked = [];
    for (const key of this._alertKeys()) {
      const state = this._state(key);
      const { min, max, complete, unconfirmed } =
        this._rangeInfo(key);
      if (!state || state.value === null) {
        unchecked.push(`${this._title(key)} ` +
          `(${this._missingReason(key) || "not a number"})`);
        continue;
      }
      if (state.live === false) {
        // Stale/disconnected: the last value must not
        // banner as a live out-of-limits alert.
        unchecked.push(`${this._title(key)} ` +
          "(stale readings — not judged as live)");
        continue;
      }
      let alerted = false;
      if (min.confirmed && min.value !== null &&
          state.value < min.value) {
        alertKinds.push("low");
        alerts.push(`${this._title(key)} ${this._t("low")}: ${state.raw} ${state.unit} (${this._t("safe_min")} ${min.value}${state.unit ? ` ${state.unit}` : ""})`);
        alerted = true;
      } else if (max.confirmed && max.value !== null &&
          state.value > max.value) {
        alertKinds.push("high");
        alerts.push(`${this._title(key)} ${this._t("high")}: ${state.raw} ${state.unit} (${this._t("safe_max")} ${max.value}${state.unit ? ` ${state.unit}` : ""})`);
        alerted = true;
      }
      if (!complete) {
        if (unconfirmed) {
          unconfirmedKeys.push(this._title(key));
        } else if (alerted) {
          alerts[alerts.length - 1] +=
            " (other bound not checked)";
        } else {
          const { warning } = this._rangeInfo(key);
          const reasons = [min, max, warning]
            .filter((bound) => bound.required &&
              bound.value === null)
            .map((bound) => bound.reason);
          unchecked.push(`${this._title(key)} ` +
            `(${reasons.length ? reasons.join(", ") : "not set up"})`);
        }
      }
    }
    if (unconfirmedKeys.length) {
      unknown.push(`${unconfirmedKeys.join(", ")}: user ` +
        "limits unconfirmed — not judged; confirm in " +
        "Configure → Safety ranges");
    }
    if (unchecked.length) {
      unknown.push(`${unchecked.join(", ")} — user limits ` +
        "not checked, not shown as in range");
    }
    return { alerts, unknown, alertKinds };
  }

  _alerts() {
    return this._alertInfo().alerts;
  }

  // Placeholder tile with the real reason: a picked/default
  // reading never silently vanishes from any card kind.
  _placeholderTile([key, title, icon], look) {
    const reason = this._missingReason(key) || "no data";
    const tag = "button";
    const dial = look && look !== "tiles";
    return `<${tag} class="tile unavailable${dial ? ` dial ${look}` : ""}"
        data-key="${esc(key)}" data-missing="${esc(reason)}"
        aria-label="${esc(this._title(key))} ${esc(reason)}">
      ${dial ? "" : `<span class="tile-icon" aria-hidden="true">${icon}</span>`}
      <span class="tile-value unavailable-value">${esc(reason)}</span>
      <span class="tile-title">${esc(this._title(key))}</span>
    </${tag}>`;
  }

  _tile([key, title, icon]) {
    if (!this._supported(key)) return "";
    const state = this._state(key);
    if (!state) return this._placeholderTile([key, title, icon]);
    const judgement = this._judge(key, state.value);
    const reason = state.value === null
      ? (this._missingReason(key) || "not a number") : null;
    const shown = esc(state.raw);
    const tag = "button";
    return `<${tag} class="tile ${judgement}" data-key="${esc(key)}"
        ${reason ? `data-missing="${esc(reason)}"` : ""}
        aria-label="${esc(this._title(key))} ${shown} ${esc(state.unit)}${reason ? ` ${esc(reason)}` : ""}">
      <span class="tile-icon" aria-hidden="true">${icon}</span>
      <span class="tile-value">${shown}<small>${esc(state.unit)}</small></span>
      <span class="tile-title">${esc(this._title(key))}</span>
      ${reason ? `<span class="tile-reason">${esc(reason)}</span>` : ""}
      ${!reason && judgement === "unknown"
        ? `<span class="tile-reason">${esc(this._judgeReason(key))}</span>` : ""}
    </${tag}>`;
  }

  _look() {
    return ["rings", "gauges"].includes(this._config?.look)
      ? this._config.look : "tiles";
  }

  // Ring/gauge fill, 0..1, on a disclosed scale only:
  // confirmed user limits (position between min/max, or
  // fraction of a single limit), Light's real 0-100%, or
  // no fill at all. No invented full-scales: colour and
  // fill come from the user's bounds only, via _judge
  // (amber in the NH3/NH4 warning zone). Zero is empty.
  _dialFraction(key, value) {
    if (value === null || value === undefined) return 0;
    const clamp = (f) => Math.max(0, Math.min(1, f));
    if (key === "light") return clamp(value / 100);
    if (!RANGES[key]) return 0;
    const { min, max } = this._rangeInfo(key);
    const minOk = min.confirmed && min.value !== null;
    const maxOk = max.confirmed && max.value !== null;
    if (minOk && maxOk && max.value > min.value) {
      return clamp((value - min.value) /
        (max.value - min.value));
    }
    if (maxOk && max.value > 0) return clamp(value / max.value);
    if (minOk && min.value > 0) return clamp(value / min.value);
    return 0;
  }

  _dialScaleLabel(key) {
    if (key === "light") return "ring fill: percent of 100%";
    if (!RANGES[key]) {
      return "ring has no fill scale for this reading";
    }
    const { min, max, unconfirmed } = this._rangeInfo(key);
    if (unconfirmed) {
      return "limits unconfirmed — not judged, ring not filled";
    }
    if (min.defined && max.defined) {
      return "ring fill: position between your limit " +
        "min and max";
    }
    return max.defined
      ? "ring fill: fraction of your limit max"
      : "ring fill: fraction of your limit min";
  }


  // Gauge coloured bands on a disclosed axis (same axis
  // padding as dashboard gauges): dodger blue below the
  // limit min like the graphs (v0.5.50 reporter), red
  // above max, green inside, amber in warning zone. Only
  // confirmed bounds draw bands; unconfirmed/none = track
  // only, never invented zones.
  _gaugeBands(key) {
    if (!RANGES[key]) return null;
    const { min, max, warning } = this._rangeInfo(key);
    const ok = (b) => b.defined && b.confirmed && b.value !== null;
    if (ok(min) && ok(max)) {
      const span = Math.max(max.value - min.value, 1);
      // Non-negative readings (Lux/PAR at night read a
      // true 0): axis starts at 0, never below it, so a
      // zero reading puts the needle at the true start
      // of the scale (v0.5.46 reporter: lux/PAR zero but
      // the indicator was not zero — padding below zero
      // pushed it up the arc).
      const nonNegative = ["lux", "par", "kelvin",
        "light", "nh3", "nh4", "o2", "ph"].includes(key);
      const axisMin = nonNegative
        ? Math.max(0, Math.min(min.value,
            min.value - span * 0.6))
        : min.value - span * 0.6;
      const axisMax = Math.max(max.value, min.value) + span * 0.6;
      return { axisMin, axisMax, segments: [
        { from: axisMin, to: min.value, cls: "low" },
        { from: min.value, to: max.value, cls: "good" },
        { from: max.value, to: axisMax, cls: "bad" },
      ] };
    }
    if (ok(max)) {
      const axisMax = Math.max(max.value * 2, 0.01);
      const segments = [];
      if (ok(warning) && warning.value < max.value) {
        segments.push(
          { from: 0, to: warning.value, cls: "good" },
          { from: warning.value, to: max.value, cls: "warn" });
      } else {
        segments.push({ from: 0, to: max.value, cls: "good" });
      }
      segments.push({ from: max.value, to: axisMax, cls: "bad" });
      return { axisMin: 0, axisMax, segments };
    }
    if (ok(min)) {
      const axisMax = Math.max(min.value * 1.6, 1);
      return { axisMin: 0, axisMax, segments: [
        { from: 0, to: min.value, cls: "low" },
        { from: min.value, to: axisMax, cls: "good" },
      ] };
    }
    return null;
  }

  _gaugeFraction(key, value) {
    const bands = this._gaugeBands(key);
    if (!bands || value === null || value === undefined) {
      return this._dialFraction(key, value);
    }
    const f = (value - bands.axisMin) /
      (bands.axisMax - bands.axisMin);
    return Math.max(0, Math.min(1, f));
  }

  // Linear bar gauge (show_bar_gauge, v0.5.50 reporter):
  // same confirmed-limit bands as rings/gauges, drawn as
  // a straight bar above the history graph, below the
  // reading, needle at the current value. No bands (no
  // confirmed limits) = no bar, never invented zones.
  _barGaugeHtml(key) {
    if (this._config?.show_bar_gauge !== true) return "";
    if (!key || key === "rgb" || key === "raw") return "";
    const bands = this._gaugeBands(key);
    const state = this._state(key);
    if (!bands || !state || state.value === null) return "";
    const span = bands.axisMax - bands.axisMin;
    if (!(span > 0)) return "";
    const pct = (v) => Math.max(0, Math.min(100,
      (v - bands.axisMin) / span * 100));
    const segs = bands.segments.map((seg) =>
      `<span class="bar-gauge-seg ${seg.cls}" style="left:${pct(seg.from).toFixed(1)}%;width:${Math.max(0, pct(seg.to) - pct(seg.from)).toFixed(1)}%"></span>`).join("");
    return `<div class="bar-gauge" role="img" aria-label="${esc(this._title(key))} bar gauge"><span class="bar-gauge-track">${segs}<span class="bar-gauge-needle" style="left:${pct(state.value).toFixed(1)}%"></span></span></div>`;
  }

  // Heater gauge current-temperature arrow (reporter
  // 2027-01-02): up when the temperature is higher than
  // the last temperature, down when lower, neutral until
  // a change has actually been seen. The track persists
  // across card recreation/reload (see
  // seneyeHeaterTempArrow), so an update + restart does
  // not reset it to a fabricated up arrow.
  _heaterTempArrow(value, sourceId, unit) {
    return seneyeHeaterTempArrow(value, sourceId, unit);
  }

  _trendArrow(state) {
    if (!state || state.trend === null ||
        state.trend === undefined) return "";
    return state.trend > 0 ? " ↗" : state.trend < 0 ? " ↘" : " ≈";
  }

  // One reading as a ring (full circle) or gauge (270° arc,
  // value in the middle). Still a .tile button: tap opens
  // the same 24h graph as tiles.
  _dial([key, title, icon], look) {
    if (!this._supported(key)) return "";
    const state = this._state(key);
    if (!state) return this._placeholderTile([key, title, icon], look);
    const judgement = this._judge(key, state.value);
    const gauge = look === "gauges";
    // Rings and gauges share one scale (v0.5.46 reporter:
    // rings same as gauges): coloured bands from confirmed
    // limits, needle dot at the reading, no icon, unit and
    // name under the reading. Ring trend is larger,
    // centred underneath the ring in reserved space so it
    // never overlaps the unit/name (v0.5.47 reporter);
    // gauge trend is larger in the bottom of the horseshoe.
    const fraction = this._gaugeFraction(key, state.value);
    const r = 34, c = 2 * Math.PI * r;
    const arc = gauge ? 0.75 : 1;
    const start = gauge ? 135 : -90;
    const shown = esc(state.raw);
    const tag = "button";
    const bands = this._gaugeBands(key);
    const bandSvg = bands ? bands.segments.map((seg) => {
      const from = Math.max(0, Math.min(1,
        (seg.from - bands.axisMin) /
        (bands.axisMax - bands.axisMin)));
      const to = Math.max(0, Math.min(1,
        (seg.to - bands.axisMin) /
        (bands.axisMax - bands.axisMin)));
      const len = Math.max(0, (to - from) * arc * c);
      return `<circle class="dial-band ${seg.cls}" cx="42" cy="42" r="${r}"
          stroke-dasharray="${len.toFixed(1)} ${c.toFixed(1)}"
          stroke-dashoffset="${(-from * arc * c).toFixed(1)}"
          transform="rotate(${start} 42 42)"/>`;
    }).join("") : "";
    // Needle dot at the value position: gauge 270° sweep
    // from bottom-left, ring full circle from the top.
    // A zero on a non-negative scale is fraction 0, so
    // the needle sits at the true start.
    const angle = (start + fraction * arc * 360) *
      Math.PI / 180;
    const needle = state.value !== null
      ? `<circle class="dial-needle" r="4"
          cx="${(42 + r * Math.cos(angle)).toFixed(1)}"
          cy="${(42 + r * Math.sin(angle)).toFixed(1)}"/>`
      : "";
    const trend = this._trendArrow(state).trim();
    return `<${tag} class="tile dial ${look} ${judgement}" data-key="${esc(key)}"
        title="${esc(this._dialScaleLabel(key))}"
        aria-label="${esc(this._title(key))} ${shown} ${esc(state.unit)}; ${esc(this._dialScaleLabel(key))}">
      <svg viewBox="0 0 84 84" aria-hidden="true">
        <circle class="dial-track" cx="42" cy="42" r="${r}"
          stroke-dasharray="${(c * arc).toFixed(1)} ${c.toFixed(1)}"
          transform="rotate(${start} 42 42)"/>
        ${bandSvg}
        ${bands ? "" : `<circle class="dial-value" cx="42" cy="42" r="${r}"
          stroke-dasharray="${(c * arc * fraction).toFixed(1)} ${c.toFixed(1)}"
          transform="rotate(${start} 42 42)"/>`}
        ${needle}
      </svg>
      ${trend
        ? `<span class="dial-trend ${gauge ? "gauge" : "ring"}" aria-hidden="true">${esc(trend)}</span>` : ""}
      <span class="dial-centre">
        <span class="tile-value">${shown}</span>
        <span class="dial-unit">${esc(state.unit)}</span>
        <span class="tile-title">${esc(this._title(key))}</span>
        ${state.value === null
          ? `<span class="tile-reason">${esc(this._missingReason(key) || "not a number")}</span>`
          : judgement === "unknown"
            ? `<span class="tile-reason">${esc(this._judgeReason(key))}</span>` : ""}
      </span>
    </${tag}>`;
  }

  // Slide life ring/bar colour, one scheme everywhere
  // (card ring, card bar, dashboard countdown gauge):
  // red at 0/expired, yellow 1-7 days, green 8+. The
  // 30-day full scale is an assumed slide life — Seneye
  // reports days left/expiry, not a start date — and is
  // labelled as assumed wherever the fill shows.
  _slideClass(slideDays) {
    if (slideDays === null || slideDays === undefined) return "";
    return slideDays <= 0 ? "bad"
      : slideDays <= 7 ? "warn" : "good";
  }


  // Widgets that supplied the present channels. A
  // hand-configured set can mix widgets (red from PAR,
  // green from Lux): that is not one spectrum, so it is
  // never titled by whichever channel came first.
  _spectrumWidgets(states) {
    return [...new Set(states
      .map((state) => state?.widget)
      .filter((widget) => widget === "par" ||
        widget === "lux"))];
  }

  // Title for a spectrum graph from the widget that
  // supplied the point (the sensor's widget attribute):
  // PAR curve only from the PAR widget, Lux curve only from
  // the LUX widget. Mixed widgets get the neutral title
  // plus a mixed-widget note (see _spectrum). No attribute
  // (old/hand-made entity) is the neutral Light spectrum,
  // never a guessed PAR.
  _spectrumTitle(states) {
    const widgets = this._spectrumWidgets(states);
    if (widgets.length > 1) return this._t("light_spectrum");
    if (widgets[0] === "par") return this._t("par_spectrum");
    if (widgets[0] === "lux") return this._t("lux_spectrum");
    // Home/Pond spectrum is Lux by model, widget or not.
    const model = this._model();
    if (model === "home" || model === "pond") {
      return this._t("lux_spectrum");
    }
    return this._t("light_spectrum");
  }

  _spectrumAgeNote(states, rgb) {
    const measuredAts = [...new Set(states
      .map((state) => state?.measuredAt).filter(Boolean))];
    // The disclaimer itself lives in the little "i" beside
    // the RAW Spectrum title; this note is age only.
    // Channels measured at different times have no single
    // honest age; say so instead of ageing them all by
    // the first channel.
    if (measuredAts.length > 1) {
      return "channels measured at different times";
    }
    const measuredAt = measuredAts[0];
    if (!measuredAt) return "";
    const ageMs = Date.now() - Date.parse(measuredAt);
    if (!Number.isFinite(ageMs)) return "";
    const minutes = Math.floor(ageMs / 60000);
    const age = minutes < 1 ? "measured just now"
      : minutes < 60 ? `measured ${minutes} min ago`
      : `measured ${Math.floor(minutes / 60)}h ` +
        `${minutes % 60}min ago`;
    let note = age;
    const unchanged = states.map((s) => s?.unchangedSince)
      .filter(Boolean).sort()[0];
    if (unchanged) {
      const mins = Math.floor(
        (Date.now() - Date.parse(unchanged)) / 60000);
      if (Number.isFinite(mins) && mins >= 30) {
        note += ` · values unchanged for ${mins} min` +
          " (seneye.me may be static)";
      }
    }
    return note;
  }

  _spectrum(prefix, hideTitle = false) {
    const configured =
      ["red", "green", "blue"].some(
        (channel) => this._entities()[`${prefix}${channel}`]);
    if (!configured) {
      // No spectrum entities on this card at all: the
      // section must not silently vanish while spectrum is
      // shown — say so with the reason. The distinct-Lux
      // set is the one exception (it only exists when both
      // widgets supplied data), as are pickers the user
      // cleared on purpose.
      const cleared = new Set(Array.isArray(
        this._config?.cleared_entities)
        ? this._config.cleared_entities : []);
      const allCleared = ["red", "green", "blue"].every(
        (channel) => cleared.has(`${prefix}${channel}`));
      if (prefix !== "light_" || allCleared) return "";
      const title = this._spectrumTitle([]);
      return `<figure class="spectrum-curve">${hideTitle ? "" : `<figcaption>${esc(title)}${seneyeGraphInfoButton("raw", this._t("graph_info"))}</figcaption>`}
             <p class="spectrum-empty">${esc(this._t("no_spectrum_data"))} — spectrum entities are not set up for this tank yet. Check RAW Spectrum is on in Configure → Readings and the spectrum sensors on the device page; diagnostics show why.</p>
             </figure>`;
    }
    const rgb = {};
    const labels = {};
    const states = [];
    const presentStates = [];
    for (const channel of ["red", "green", "blue"]) {
      const state = this._state(`${prefix}${channel}`);
      states.push(state);
      if (!state || state.value === null) {
        // One missing channel never hides the real others.
        rgb[channel] = null;
        continue;
      }
      rgb[channel] = state.value;
      labels[channel] = state.raw;
      presentStates.push(state);
    }
    const title = this._spectrumTitle(
      presentStates.length ? presentStates : states);
    if (!presentStates.length) {
      // Spectrum entities are set up but have no current
      // data (website fetch pending, board not matched by
      // identity, stale point): say so in place, with the
      // reason the sensors carry, instead of the graph
      // silently vanishing.
      const reason = states
        .map((state) => state?.attributes?.spectrum_status)
        .find((value) => value && value !== "ok");
      return `<figure class="spectrum-curve">${hideTitle ? "" : `<figcaption>${esc(title)}${seneyeGraphInfoButton("raw", this._t("graph_info"))}</figcaption>`}
             <p class="spectrum-empty">${esc(this._t("no_spectrum_data"))}${reason ? ` — ${esc(reason)}` : ""}</p>
             </figure>`;
    }
    const widgets = this._spectrumWidgets(presentStates);
    const mixed = widgets.length > 1
      ? "channels from mixed widgets (PAR + Lux), " +
        "not one spectrum"
      : "";
    const note = [this._spectrumAgeNote(presentStates, rgb),
      mixed].filter(Boolean).join(" · ");
    return spectrumCurveSvg(rgb, title, note, labels,
      spectrumCaption(rgb), hideTitle);
  }

  // Which spectrum graph this tank gets, titled by source
  // widget. One graph only: when both widgets supplied data
  // the PAR spectrum is shown and the identical Lux copy is
  // not drawn again (on a Reef the duplicate lux_light_*
  // sensors are not created at all since v0.5.19; a saved
  // lux_light_* config key is still accepted and only ever
  // drawn as this fallback). A Lux-only tank keeps its Lux
  // graph; an unknown/mixed primary keeps the neutral title.
  // Home/Pond: Lux only — a PAR-widget point is never shown
  // for them.
  // Which spectrum set this tank draws: { prefix } or
  // { parOnly: true } for a Lux-only model whose only
  // spectrum data came from the PAR widget.
  _spectrumPrefix() {
    const model = this._model();
    const presentStates = (prefix) => ["red", "green", "blue"]
      .map((channel) => this._state(`${prefix}${channel}`))
      .filter((state) => state && state.value !== null);
    const widgetsOf = (prefix) =>
      this._spectrumWidgets(presentStates(prefix));
    if (model === "home" || model === "pond") {
      const hasLux = ["red", "green", "blue"].some((channel) =>
        this._entities()[`lux_light_${channel}`]);
      // A configured-but-unreported distinct Lux set must
      // not hide the primary Lux spectrum that did report.
      const prefix = hasLux &&
          (presentStates("lux_light_").length ||
           !presentStates("light_").length)
        ? "lux_light_" : "light_";
      const widgets = widgetsOf(prefix);
      if (widgets.length === 1 && widgets[0] === "par") {
        return { parOnly: true };
      }
      return { prefix };
    }
    // Primary (PAR on a Reef) wins when it has data; the
    // distinct Lux graph only shows when the primary has
    // none, so the same B/G/R values never draw twice.
    if (presentStates("light_").length) {
      return { prefix: "light_" };
    }
    if (presentStates("lux_light_").length) {
      return { prefix: "lux_light_" };
    }
    return { prefix: "light_" };
  }

  // Compact horizontal B/G/R bars instead of the curve
  // (spectrum_style: bars). The strategy dashboard top
  // card uses these when the graph panel below already
  // carries the RAW graph, so the curve is not duplicated
  // in the top card (reporter ask); a hand full/light card
  // can pick bars in the editor too. Same data, same
  // disclaimer, missing channel named, never invented.
  _spectrumBars() {
    const { prefix, parOnly } = this._spectrumPrefix();
    if (parOnly) {
      return `<figure class="spectrum-curve spectrum-bars"><figcaption>${esc(this._t("lux_spectrum"))}${seneyeGraphInfoButton("raw", this._t("graph_info"))}</figcaption>
             <p class="spectrum-empty">${esc(this._t("no_spectrum_data"))}</p></figure>`;
    }
    const configured = ["red", "green", "blue"].some(
      (channel) => this._entities()[`${prefix}${channel}`]);
    if (!configured) return this._spectrum(prefix);
    const rows = [["blue", "Blue", "#42a5f5"],
      ["green", "Green", "#66bb6a"],
      ["red", "Red", "#ef5350"]].map(([channel, label, colour]) => {
      const state = this._state(`${prefix}${channel}`);
      const value = state && state.value !== null
        ? state.value : null;
      const pct = value === null ? 0
        : Math.max(0, Math.min(100, value));
      return `<div class="spectrum-bar-row" data-spectrum-bar="${channel}">
        <span class="spectrum-bar-label" style="color:${colour}">${label}</span>
        <span class="spectrum-bar-track"><span class="spectrum-bar-fill" style="width:${pct}%;background:${colour}"></span></span>
        <span class="spectrum-bar-value">${value === null ? "no data" : `${esc(state.raw)}%`}</span>
      </div>`;
    }).join("");
    const states = ["red", "green", "blue"]
      .map((channel) => this._state(`${prefix}${channel}`));
    const present = states.filter(
      (state) => state && state.value !== null);
    const rgb = {};
    for (const channel of ["red", "green", "blue"]) {
      const state = this._state(`${prefix}${channel}`);
      rgb[channel] = state && state.value !== null
        ? state.value : null;
    }
    const note = present.length
      ? this._spectrumAgeNote(present, rgb) : "";
    return `<figure class="spectrum-curve spectrum-bars"><figcaption>${esc(this._spectrumTitle(present.length ? present : states))}${seneyeGraphInfoButton("raw", this._t("graph_info"))}</figcaption>
      ${rows}${note ? `<p class="spectrum-note">${esc(note)}</p>` : ""}</figure>`;
  }

  _spectrumGraphs(hideTitle = false) {
    const { prefix, parOnly } = this._spectrumPrefix();
    if (parOnly) {
      // Only PAR data exists for a Lux-only model: no
      // spectrum graph, and never a PAR curve relabelled
      // Lux. (Mixed PAR+Lux hand-config falls through to
      // the neutral mixed-widget title in _spectrum.)
      return `<figure class="spectrum-curve">${hideTitle ? "" : `<figcaption>${esc(this._t("lux_spectrum"))}${seneyeGraphInfoButton("raw", this._t("graph_info"))}</figcaption>`}
             <p class="spectrum-empty">${esc(this._t("no_spectrum_data"))}</p>
             </figure>`;
    }
    return this._spectrum(prefix, hideTitle);
  }

  // RAW chip on the graph card: the spectrum curve as a
  // chart type beside the readings. Only with spectrum
  // entities picked and the spectrum tick on — never a
  // dead chip on a hand-made card without them.
  _hasSpectrumEntities() {
    const entities = this._entities();
    return ["light_", "lux_light_"].some((prefix) =>
      ["red", "green", "blue"].some((channel) =>
        entities[`${prefix}${channel}`]));
  }

  _showRawChip() {
    return this._config?.show_spectrum !== false &&
      this._hasSpectrumEntities();
  }

  // RGB chip/history read the same spectrum set the curve
  // draws (primary, or the distinct Lux set when that is
  // the tank's spectrum): a Lux-only tank gets its RGB
  // chip too, not only tanks with a primary set. The
  // spectrum tick hides RAW and RGB together.
  _rgbPrefix() {
    const { prefix, parOnly } = this._spectrumPrefix();
    if (parOnly || !prefix) return null;
    const entities = this._entities();
    return ["red", "green", "blue"].some(
      (channel) => entities[`${prefix}${channel}`])
      ? prefix : null;
  }

  _showRgbChip() {
    return this._config?.show_spectrum !== false &&
      !!this._rgbPrefix();
  }

  // Full RAW name for the graph header / chip label, from
  // the same source logic that titles the curve itself.
  _rawTitle() {
    const { prefix, parOnly } = this._spectrumPrefix();
    if (parOnly) return this._t("lux_spectrum");
    const states = ["red", "green", "blue"]
      .map((channel) => this._state(`${prefix}${channel}`));
    const present = states.filter(
      (state) => state && state.value !== null);
    return this._spectrumTitle(present.length ? present : states);
  }

  _rawNow() {
    const { prefix } = this._spectrumPrefix();
    return ["blue", "green", "red"].map((channel) => {
      const state = prefix
        ? this._state(`${prefix}${channel}`) : null;
      return seneyeRgbValue(channel,
        `${channel[0].toUpperCase()} ${state &&
          state.value !== null
          ? `${esc(state.raw)}%` : "no data"}`);
    }).join(" · ");
  }


  // Slide life from every real source: days-left entity,
  // expiry entity, and the status entity's slide attributes.
  // Days are derived in-card from the expiry date when the
  // days entity is missing/unavailable; negative days stay
  // negative (expired by N days), never clamped to 0. No
  // source at all = a placeholder with the real reason.
  _slideInfo() {
    const serialState = this._state("slide_serial");
    const serialRaw = serialState?.raw ??
      this._state("status")?.attributes?.slide_serial;
    const serial = serialRaw && !["unavailable", "unknown"]
      .includes(String(serialRaw)) ? String(serialRaw) : null;
    const daysState = this._state("slide_days_left");
    const expiresState = this._state("slide_expires");
    const statusAttrs = this._state("status")?.attributes || {};
    let expires = null;
    let expiresRaw = null;
    for (const candidate of [expiresState?.raw,
        statusAttrs.slide_expires]) {
      if (candidate && !["unavailable", "unknown"]
          .includes(String(candidate))) {
        const parsed = Date.parse(candidate);
        if (Number.isFinite(parsed)) {
          expires = parsed;
          expiresRaw = String(candidate);
          break;
        }
      }
    }
    let days = null;
    let derived = false;
    if (daysState && daysState.value !== null) {
      days = daysState.value;
    } else if (Number.isFinite(Number(statusAttrs.slide_days_left)) &&
        statusAttrs.slide_days_left !== null &&
        statusAttrs.slide_days_left !== undefined &&
        statusAttrs.slide_days_left !== "") {
      days = Number(statusAttrs.slide_days_left);
    } else if (expires !== null) {
      const diff = expires - Date.now();
      // Partial days left round up (23h left = 1, as the
      // sensor does); whole days past expiry count down
      // (25h past = expired by 1 day, 1h past = 0 with the
      // expiry date beside it saying it has passed).
      days = diff > 0 ? Math.ceil(diff / 86400000)
        : -Math.floor(-diff / 86400000);
      derived = true;
    }
    if (days === null && expires === null) {
      const reasons = [];
      for (const key of ["slide_days_left", "slide_expires"]) {
        const reason = this._missingReason(key);
        if (reason) reasons.push(`${key}: ${reason}`);
      }
      return { days: null, expires: null, serial, derived: false,
        reason: reasons.length ? reasons.join("; ")
          : "no slide data reported", note: null };
    }
    const note = derived
      ? `days derived from expiry date (${this._missingReason("slide_days_left") || "days entity not reported"})`
      : daysState && daysState.value === null
        ? `days entity ${this._missingReason("slide_days_left") || "not a number"}`
        : null;
    return { days, expires, expiresRaw, serial, derived,
      reason: null, note };
  }

  _slideText(info) {
    const parts = [];
    if (info.days !== null && info.days !== undefined) {
      if (info.days < 0) {
        parts.push(`expired by ${Math.abs(info.days)} ` +
          `${Math.abs(info.days) === 1 ? "day" : "days"}`);
      } else if (info.days === 0) {
        parts.push(info.expires !== null &&
            info.expires <= Date.now()
          ? "expired" : "0 days left");
      } else {
        parts.push(`${info.days} ` +
          this._t(info.days === 1 ? "day_left" : "days_left"));
      }
    }
    if (info.serial) parts.push(`slide ${info.serial}`);
    if (info.expires !== null && info.expires !== undefined) {
      const date = new Date(info.expires).toISOString().slice(0, 10);
      parts.push(`${info.expires <= Date.now() ? "expired" : "expires"} ${date}`);
    }
    return parts.join(" · ");
  }

  // Status pill: green only for the exact reported
  // "Connected" with no known disconnected/stale flag.
  // Anything else — unknown, unavailable, missing entity,
  // any other text, stale/disconnected attributes, unknown
  // freshness — is warn/bad with the real state shown.
  _statusPill() {
    if (!this._showStatus() ||
        !["full", "status", "compact"].includes(this.kind)) {
      return "";
    }
    const reason = this._missingReason("status");
    const status = this._state("status");
    if (!status) {
      return `<span class="pill warn" data-status="missing">○ Status: ${esc(reason || "not set up")}</span>`;
    }
    const attrs = status.attributes || {};
    const age = Number(attrs.reading_age_minutes);
    const ageText = Number.isFinite(age)
      ? `reading age ${age} min` : null;
    const flags = [];
    if (attrs.out_of_water === true) {
      flags.push(this._t("out_of_water"));
    }
    if (attrs.wrong_slide === true) {
      flags.push(this._t("wrong_slide"));
    }
    const slide = this._slideInfo();
    if ((slide.days !== null && slide.days <= 0) ||
        (slide.expires !== null && slide.expires <= Date.now())) {
      flags.push(this._t("slide_expired"));
    }
    const suffix = flags.length ? ` · ${flags.join(" · ")}` : "";
    if (attrs.disconnected === true || status.raw === "Disconnected") {
      return `<span class="pill bad" data-status="disconnected">○ ${esc(this._t("disconnected"))}${esc(suffix)}</span>`;
    }
    if (status.raw === "Connected") {
      if (attrs.stale === true) {
        return `<span class="pill warn" data-status="stale">○ ${esc(this._t("connected"))} · ${esc(this._t("stale_readings"))}${ageText ? ` (${esc(ageText)})` : ""}${esc(suffix)}</span>`;
      }
      const freshnessUnknown =
        ("stale" in attrs && attrs.stale === null) ||
        ("disconnected" in attrs && attrs.disconnected === null);
      if (freshnessUnknown || flags.length) {
        const why = flags.length ? suffix.slice(3)
          : `freshness unknown${ageText ? ` (${ageText})` : ""}`;
        return `<span class="pill warn" data-status="unknown-freshness">○ ${esc(this._t("connected"))} · ${esc(why)}</span>`;
      }
      return `<span class="pill good" data-status="connected">● ${esc(this._t("connected"))}</span>`;
    }
    // unavailable / unknown / any other reported text:
    // shown as-is, never painted green.
    const shown = reason && ["unavailable", "unknown"].includes(status.raw)
      ? `Status: ${status.raw}` : status.raw;
    const staleNote = attrs.stale === true
      ? ` · ${this._t("stale_readings")}${ageText ? ` (${ageText})` : ""}` : "";
    return `<span class="pill warn" data-status="unknown">○ ${esc(shown)}${esc(staleNote)}${esc(suffix)}</span>`;
  }

  // Problem pills: on = bad, off = no pill (real all-clear
  // for that flag), unavailable/unknown/missing/not picked
  // = warn pill saying so — never a silent all-clear.
  // Status attributes add flags the problem entities missed.
  _problemPills() {
    if (!this._showStatus() ||
        !["full", "status"].includes(this.kind)) return "";
    const pills = [];
    const shownOn = new Set();
    const notPicked = [];
    for (const [key] of PROBLEMS) {
      if (!this._entities()[key]) {
        notPicked.push(this._t(key));
        continue;
      }
      const state = this._state(key);
      if (state && state.raw === "on") {
        shownOn.add(key);
        pills.push(`<span class="pill bad" data-problem="${esc(key)}">⚠️ ${esc(this._t(key))}</span>`);
      } else if (state && state.raw === "off") {
        // Real reported no-problem: no pill.
      } else {
        const reason = this._missingReason(key) ||
          `unexpected state ${state?.raw ?? ""}`;
        pills.push(`<span class="pill warn" data-problem="${esc(key)}" data-missing="${esc(reason)}">? ${esc(this._t(key))}: ${esc(reason)}</span>`);
      }
    }
    if (notPicked.length) {
      pills.push(`<span class="pill warn" data-problem="not-set-up">? Problem sensors not set up: ${esc(notPicked.join(", "))}</span>`);
    }
    const attrs = this._state("status")?.attributes || {};
    const attrFlags = [
      ["disconnected", attrs.disconnected],
      ["out_of_water", attrs.out_of_water],
      ["wrong_slide", attrs.wrong_slide],
      ["stale_readings", attrs.stale],
    ];
    const slide = this._slideInfo();
    if (((slide.days !== null && slide.days <= 0) ||
        (slide.expires !== null && slide.expires <= Date.now())) &&
        !shownOn.has("slide_expired")) {
      pills.push(`<span class="pill bad" data-problem="slide_expired" data-source="slide-expiry">⚠️ ${esc(this._t("slide_expired"))}</span>`);
    }
    for (const [key, value] of attrFlags) {
      if (value === true && !shownOn.has(key)) {
        const age = Number(attrs.reading_age_minutes);
        const ageText = key === "stale_readings" &&
            Number.isFinite(age) ? ` (reading age ${age} min)` : "";
        pills.push(`<span class="pill bad" data-problem="${esc(key)}" data-source="status-attributes">⚠️ ${esc(this._t(key))}${esc(ageText)}</span>`);
      }
    }
    return pills.length
      ? `<div class="problems">${pills.join("")}</div>` : "";
  }

  _language() {
    const picked = typeof this._config?.language === "string"
      ? this._config.language.trim().toLowerCase().split("-")[0]
      : this._config?.language;
    if (picked && picked !== "auto" && I18N[picked]) return picked;
    if (picked !== "auto") return "en";
    const ha = this._hass?.language || this._hass?.locale?.language || "en";
    const base = String(ha).toLowerCase().split("-")[0];
    return I18N[base] ? base : "en";
  }

  _t(key) {
    return I18N[this._language()]?.[key] || I18N.en[key] || key;
  }

  _title(key) {
    if (key === "rgb") return "RAW RGB";
    if (key === "raw") return this._rawTitle();
    return this._t(key) !== key ? this._t(key)
      : (TITLES[key] || seneyeGenericTitle(key));
  }

  // Short chip labels; the graph header still shows the
  // full name once a chip is picked.
  _chipLabel(key) {
    if (key === "temperature") {
      // Display unit from the reading itself (HA converts
      // the canonical °C state once to the picked unit);
      // the limit entity carries the same display unit
      // when the reading is missing. The card never
      // converts a temperature value itself.
      return this._state(key)?.unit ||
        this._state("temperature_safe_min")?.unit || "°C";
    }
    return { ph: "pH", nh3: "NH3", nh4: "NH4", o2: "O2",
      par: "PAR", lux: "Lux", kelvin: "Kelvin",
      rgb: "RGB", raw: "RAW", light: "Light" }[key] || this._title(key);
  }

  _presetKey() {
    const preset = typeof this._config.preset === "string"
      ? this._config.preset.trim().toLowerCase() : null;
    return preset in PRESETS ? preset : null;
  }

  _preset() {
    const key = this._presetKey();
    return key ? PRESETS[key] : NO_PRESET;
  }

  _accent() {
    const accent = this._config.accent;
    // "theme" follows the Home Assistant theme accent
    // live (var() re-resolves on theme change, no
    // re-render needed); teal fallback if a theme does
    // not define it.
    if (accent === "theme") {
      return "var(--primary-color, #26a69a)";
    }
    return /^#[0-9a-f]{6}$/i.test(accent || "")
      ? accent : this._preset().accent;
  }

  async _toggleHistory(key) {
    if (this._historyKey === key && this.kind !== "graph") {
      this._historyKey = null;
      this._history = null;
      this._render();
      return;
    }
    return this._loadHistory(key);
  }

  async _loadHistory(key) {
    this._historyKey = key;
    if (key === "raw") {
      // Current spectrum only, no history fetch: the
      // curve re-renders from live states on every hass
      // update, and there is no range picker to offer.
      this._history = { raw: true };
      this._historyLoadedAt = Date.now();
      this._render();
      return;
    }
    if (key === "rgb") return this._loadRgbHistory();
    if (!this._supported(key)) {
      this._history = { error:
        `${this._title(key)} is not a ${this._model() || ""} ` +
        "reading on this tank — no graph substituted." };
      this._render();
      return;
    }
    const entityId = this._entities()[key];
    if (!entityId) {
      this._history = { retryable: true, error:
        `${this._title(key)}: entity not picked — ` +
        "no history to load, no other reading substituted." };
      this._render();
      return;
    }
    if (!this._hass?.callApi) {
      this._history = { retryable: true,
        error: this._t("history_error") };
      this._render();
      return;
    }
    this._history = { loading: true };
    this._render();
    try {
      let points;
      const windowEnd = Date.now();
      const windowStart = windowEnd - this._graphHours() * 3600000;
      {
        const start = new Date(windowStart).toISOString();
        // end_time must be sent: Home Assistant defaults it
        // to one day after the start, so a 7d start without
        // it only fetched the oldest day (usually before
        // the integration existed) and showed no data.
        const end = encodeURIComponent(
          new Date(windowEnd).toISOString());
        const result = await this._hass.callApi(
          "GET",
          `history/period/${start}?filter_entity_id=${entityId}` +
            `&end_time=${end}&minimal_response&no_attributes` +
            `&significant_changes_only=0`
        );
        // significant_changes_only=0: Home Assistant's
        // history API defaults to significant changes
        // only, which silently drops small reported
        // changes (RAW RGB sat as sparse dots, small
        // temperature swings vanished). Every reported
        // change is fetched. Unavailable/unknown rows
        // stay as [t, null] for the segment rule. A
        // reported 0 stays 0. A single numeric
        // point is real history and draws as a dot, not
        // "no history".
        points = seneyeHistoryPoints(result?.[0]);
      }
      if (this._historyKey === key) {
        const numeric = points.filter(([, v]) => v !== null);
        this._history = numeric.length >= 1
          ? { points, windowStart, windowEnd }
          : { error: this._t("no_history") };
        this._historyLoadedAt = Date.now();
      }
    } catch (err) {
      if (this._historyKey === key) {
        this._history = { error: this._t("history_error") };
      }
    }
    this._render();
  }

  async _loadRgbHistory() {
    // RAW RGB graph: history of the three RAW Spectrum
    // sensors, one request each (end_time and
    // significant_changes_only=0 sent, as the
    // single-reading graph does — the API default drops
    // small channel changes and left sparse dots). A channel with no entity
    // or no points stays empty and is named no data in
    // the legend; only all three empty is an error.
    const entities = this._entities();
    const channels = ["red", "green", "blue"];
    const prefix = this._rgbPrefix();
    if (!prefix) {
      this._history = { retryable: true, error:
        "RAW RGB: spectrum entities not picked — " +
        "no history to load." };
      this._render();
      return;
    }
    if (!this._hass?.callApi) {
      this._history = { retryable: true,
        error: this._t("history_error") };
      this._render();
      return;
    }
    this._history = { loading: true };
    this._render();
    try {
      const windowEnd = Date.now();
      const windowStart = windowEnd -
        this._graphHours() * 3600000;
      const start = new Date(windowStart).toISOString();
      const end = encodeURIComponent(
        new Date(windowEnd).toISOString());
      const series = {};
      await Promise.all(channels.map(async (channel) => {
        const entityId = entities[`${prefix}${channel}`];
        if (!entityId) { series[channel] = []; return; }
        const result = await this._hass.callApi(
          "GET",
          `history/period/${start}?filter_entity_id=${entityId}` +
            `&end_time=${end}&minimal_response&no_attributes` +
            `&significant_changes_only=0`
        );
        series[channel] = seneyeHistoryPoints(result?.[0]);
      }));
      if (this._historyKey === "rgb") {
        const any = channels.some((c) =>
          series[c].some(([, v]) => v !== null));
        this._history = any
          ? { series, windowStart, windowEnd }
          : { error: this._t("no_history") };
        this._historyLoadedAt = Date.now();
      }
    } catch (err) {
      if (this._historyKey === "rgb") {
        this._history = { error: this._t("history_error") };
      }
    }
    this._render();
  }

  // Min / Avg / Max under the graph (show_stats, default
  // off), from the same history the graph draws and for
  // the displayed period — switching 24h/7d reloads the
  // history, so the stats recompute with it and never
  // show the other period's numbers while loading. RAW
  // RGB gets one compact span per channel; a channel with
  // no reported point in the window shows —, and no data
  // at all shows no stats line. The RAW Spectrum curve is
  // current-only, so it has no period stats.
  _historyStatsHtml(key) {
    if (this._config?.show_stats !== true) return "";
    const { windowStart, windowEnd } = this._history || {};
    // Min left, Avg centre, Max right (reporter ask); no
    // period text in the footer — the selected 24h/7d
    // button already says which period these are for.
    const row = (stat, shown, prefix = "") =>
      `<p class="history-stats"><span class="history-stat history-stat-min">${prefix}Min ${shown(stat.min)}</span><span class="history-stat history-stat-avg">Avg ${shown(stat.avg)}</span><span class="history-stat history-stat-max">Max ${shown(stat.max)}</span></p>`;
    if (this._history?.series) {
      const channels = [["red", "R"], ["green", "G"],
        ["blue", "B"]];
      const stats = channels.map(([channel]) =>
        seneyeHistoryStats(this._history.series[channel],
          windowStart, windowEnd));
      if (!stats.some(Boolean)) return "";
      const rows = channels.map(([channel, label], i) => {
        const dot = `<span class="rgb-dot" data-rgb-dot="${channel}" style="background:${SENEYE_RGB_COLOURS[channel]}"></span>`;
        const stat = stats[i];
        if (!stat) {
          return `<p class="history-stats"><span class="history-stat history-stat-min">${dot}${label} —</span><span class="history-stat history-stat-avg"></span><span class="history-stat history-stat-max"></span></p>`;
        }
        return row(stat,
          (v) => `${seneyeFormatGraphValue(v)}` +
            (this._config?.hide_stats_unit === true
              ? "" : "%"),
          `${dot}${label} `);
      }).join("");
      return `<div data-history-stats="rgb">${rows}</div>`;
    }
    if (this._history?.points) {
      const stat = seneyeHistoryStats(this._history.points,
        windowStart, windowEnd, key === "kelvin");
      if (!stat) return "";
      const unit = this._state(key)?.unit ||
        (key === "temperature"
          ? this._state("temperature_safe_min")?.unit || ""
          : "");
      const shown = (v) => `${seneyeFormatGraphValue(v)}` +
        (unit && this._config?.hide_stats_unit !== true
          ? ` ${esc(unit)}` : "");
      return `<div data-history-stats="${esc(key)}">${row(stat, shown)}</div>`;
    }
    return "";
  }

  // Graph info modal (v0.5.38): tap the i on any graph.
  // Historic hover/touch (v0.5.38, reporter ask): moving
  // over or touching a history graph shows the nearest
  // reported point (marker + value/time) and the graph
  // header reading changes to that point in time; leaving
  // restores the current reading. Pointer events cover
  // mouse and touch; no re-render while scrubbing.
  _bindHistoryHover() {
    const key = this._historyKey;
    if (!key || key === "raw") return;
    this.shadowRoot.querySelectorAll("[data-history-svg]")
      .forEach((svg) => {
        const marker = svg.querySelector(".history-hover");
        const line = svg.querySelector(".history-hover-line");
        const dot = svg.querySelector(".history-hover-dot");
        const text = svg.querySelector(".history-hover-text");
        const header = this.shadowRoot
          .querySelector(".graph-now-value");
        const headValue = this.shadowRoot
          .querySelector("[data-history-value]");
        const savedHeader = header ? header.innerHTML : null;
        const savedHead = headValue
          ? headValue.innerHTML : null;
        const savedHeaderClass = header
          ? header.className : null;
        const savedHeadClass = headValue
          ? headValue.className : null;
        const num = (name) => Number(svg.dataset[name]);
        const restore = () => {
          if (marker) marker.hidden = true;
          if (header && savedHeader !== null) {
            header.innerHTML = savedHeader;
          }
          if (headValue && savedHead !== null) {
            headValue.innerHTML = savedHead;
          }
          if (header && savedHeaderClass !== null) {
            header.className = savedHeaderClass;
          }
          if (headValue && savedHeadClass !== null) {
            headValue.className = savedHeadClass;
          }
        };
        const show = (event) => {
          const rect = svg.getBoundingClientRect?.();
          if (!rect || !rect.width) return;
          const viewW = 640;
          const x = (event.clientX - rect.left) /
            rect.width * viewW;
          const left = num("left"), pw = num("pw");
          const t0 = num("t0"), t1 = num("t1");
          const t = t0 + Math.min(1, Math.max(0,
            (x - left) / pw)) * (t1 - t0);
          let point = null;
          let label = "";
          if (key === "rgb") {
            const series = this._history?.series || {};
            const parts = [];
            for (const channel of ["red", "green", "blue"]) {
              const p = seneyeNearestPoint(series[channel], t);
              if (p) {
                parts.push(`${channel[0].toUpperCase()} ${seneyeFormatGraphValue(p[1])}%`);
                if (!point || Math.abs(p[0] - t) <
                    Math.abs(point[0] - t)) point = p;
              }
            }
            if (!point) return;
            label = parts.join(" · ");
          } else {
            point = seneyeNearestPoint(
              this._history?.points, t);
            if (!point) return;
            const unit = this._state(key)?.unit || "";
            label = `${seneyeFormatGraphValue(point[1])}` +
              (unit ? ` ${unit}` : "");
          }
          const px = left + (point[0] - t0) /
            Math.max(1, t1 - t0) * pw;
          const y0 = num("y0"), y1 = num("y1");
          const top = num("top"), ph = num("ph");
          const py = top + (y1 - point[1]) /
            Math.max(1e-9, y1 - y0) * ph;
          if (marker) marker.hidden = false;
          line?.setAttribute("x1", px.toFixed(1));
          line?.setAttribute("x2", px.toFixed(1));
          dot?.setAttribute("cx", px.toFixed(1));
          dot?.setAttribute("cy", py.toFixed(1));
          if (text) {
            text.setAttribute("x",
              Math.min(600, Math.max(70, px)).toFixed(1));
            text.setAttribute("y",
              Math.max(14, py - 12).toFixed(1));
            text.textContent =
              `${label} · ${seneyeAxisLabel(point[0], t0, t1)}`;
          }
          const shown = `${esc(label)} <small>${esc(seneyeAxisLabel(point[0], t0, t1))}</small>`;
          // Historic point coloured by its own warning
          // level at that time, not the current one.
          const historicClass = key === "rgb"
            ? "unknown"
            : this._graphValueClass(key, point[1]);
          if (header) {
            header.innerHTML = shown;
            header.className =
              `graph-now-value ${historicClass}`;
          }
          if (headValue) {
            headValue.innerHTML = shown;
            headValue.className =
              `history-head-value ${historicClass}`;
          }
          const dotColours = { good: "#43a047",
            warn: "#fb8c00", bad: "#e53935",
            below: "#42a5f5", unknown: "" };
          if (dot) {
            dot.style.fill =
              dotColours[historicClass] || "";
          }
        };
        svg.addEventListener("pointermove", show);
        svg.addEventListener("pointerdown", show);
        svg.addEventListener("pointerleave", restore);
        svg.addEventListener("pointercancel", restore);
        svg.addEventListener("pointerup", (e) => {
          if (e.pointerType === "touch") restore();
        });
      });
  }

  _graphInfoRangeText(key, range) {
    if (!range) return this._t("no_recommended_range");
    const info = SENEYE_READING_INFO[key] || {};
    let [lo, hi] = range;
    let unit = info.unit || "";
    // Show ranges in the unit the reading displays in.
    const shownUnit = this._state(key)?.unit || "";
    if (key === "temperature" && shownUnit === "°F") {
      lo = lo === null ? null : lo * 9 / 5 + 32;
      hi = hi === null ? null : hi * 9 / 5 + 32;
      unit = "°F";
    }
    if (key === "nh4" && shownUnit === "ppb") {
      lo = lo === null ? null : lo * 1000;
      hi = hi === null ? null : hi * 1000;
      unit = "ppb";
    }
    const fmt = (v) => seneyeFormatGraphValue(v)
      .replace(/\.0$/, "");
    const text = lo !== null && hi !== null
      ? `${fmt(lo)}–${fmt(hi)}`
      : hi !== null ? `≤ ${fmt(hi)}` : `≥ ${fmt(lo)}`;
    return unit ? `${text} ${unit}` : text;
  }

  _graphInfoModal() {
    const key = this._graphInfoKey;
    if (!key) return "";
    const info = SENEYE_READING_INFO[key] || {};
    const kindText = info.kind === "measured"
      ? this._t("measured")
      : info.kind === "calculated"
        ? this._t("calculated")
        : info.kind === "reported"
          ? this._t("reported")
          : this._t("reported");
    let current = "";
    if (key === "rgb") current = this._rgbNowText();
    else if (key === "raw") {
      current = this._rawNowText();
    } else {
      const state = this._state(key);
      current = state && state.value !== null
        ? `${state.raw}${state.unit ? ` ${state.unit}` : ""}`
        : (this._missingReason(key) || "no data");
    }
    const note = (key === "rgb" || key === "raw")
      ? `<p class="graph-info-note">${esc(spectrumCaption(this._rgbValues()))}</p>`
      : key === "kelvin"
        ? `<p class="graph-info-note">0 means darkness (lights off), not a measured colour temperature.</p>`
        : "";
    const rows = [["tropical", info.tropical],
      ["pond", null], ["marine", info.marine]]
      .map(([name, range]) =>
        `<div class="graph-info-row"><span>${esc(this._t(name))}</span><strong>${esc(this._graphInfoRangeText(key, range))}</strong></div>`)
      .join("");
    return `<div class="graph-info-backdrop" data-graph-info-backdrop>
      <div class="graph-info-modal" role="dialog" aria-modal="true" aria-label="${esc(this._title(key))} ${esc(this._t("graph_info"))}" tabindex="-1">
        <div class="graph-info-head"><h3>${esc(this._title(key))}</h3>
        <button type="button" class="graph-info-close" data-graph-info-close aria-label="${esc(this._t("close"))}">✕</button></div>
        <p class="graph-info-kind">${esc(kindText)}</p>
        <p class="graph-info-current">${esc(this._t("current_value"))}: <strong>${esc(current)}</strong></p>
        ${note}
        <h4>${esc(this._t("recommended_ranges"))}</h4>
        ${rows}
      </div></div>`;
  }

  _rgbValues() {
    const prefix = this._rgbPrefix();
    const values = {};
    for (const channel of ["red", "green", "blue"]) {
      const state = prefix
        ? this._state(`${prefix}${channel}`) : null;
      values[channel] = state && state.value !== null
        ? state.value : null;
    }
    return values;
  }

  _rgbNowText() {
    const values = this._rgbValues();
    return ["red", "green", "blue"].map((c) =>
      `${c[0].toUpperCase()} ${values[c] === null ? "no data" : `${values[c]}%`}`)
      .join(" · ");
  }

  _rawNowText() {
    const { prefix } = this._spectrumPrefix();
    return ["blue", "green", "red"].map((channel) => {
      const state = prefix
        ? this._state(`${prefix}${channel}`) : null;
      return `${channel[0].toUpperCase()} ${state && state.value !== null ? `${state.raw}%` : "no data"}`;
    }).join(" · ");
  }

  // Graph axis fit: live Fit toggle wins once tapped,
  // else the card config (default fit-to-readings).
  _graphFitLimits() {
    if (this._graphFit !== undefined) return this._graphFit;
    return this._config?.graph_fit_limits === true;
  }

  // History graph line style: raw square steps unless
  // the card settings pick smooth (v0.5.48).
  _graphStyle() {
    return this._config?.graph_style === "smooth"
      ? "smooth" : "raw";
  }

  // Colour class for a graph reading value against the
  // confirmed limits: blue below min, red above max,
  // amber warning zone, green in range, neutral when
  // unchecked/darkness. Used for the current header and,
  // while browsing history, for that historic point
  // (v0.5.46: colour by that point in time, not by the
  // current warning level).
  _graphValueClass(key, value) {
    if (!key || key === "rgb" || key === "raw" ||
        value === null || value === undefined) {
      return "unknown";
    }
    if (["par", "lux", "kelvin", "light"].includes(key) &&
        value === 0) return "unknown";
    const { min, max, warning, complete } =
      this._rangeInfo(key);
    if (min.confirmed && min.value !== null &&
        value < min.value) return "below";
    if (max.confirmed && max.value !== null &&
        value > max.value) return "bad";
    if (warning.confirmed && warning.value !== null &&
        value >= warning.value) return "warn";
    return complete ? "good" : "unknown";
  }

  _historyPanel() {
    const key = this._historyKey;
    if (!key) return "";
    if (key === "raw") {
      // The spectrum curve itself, title carried by the
      // graph header above it; no 24h/7d picker (the
      // curve is the current point, not a history).
      return `<div class="history raw-history">${this._spectrumGraphs(true)}</div>`;
    }
    const showLines = this._config?.show_range_lines !== false;
    const def = RANGES[key] || {};
    const min = showLines && def.min
      ? this._rangeState(def.min) : null;
    const max = showLines && def.max
      ? this._rangeState(def.max) : null;
    const warning = showLines && def.warning
      ? this._rangeState(def.warning) : null;
    let body;
    if (this._history?.loading) body = `<p>${esc(this._t("loading"))}</p>`;
    else if (this._history?.error) body = `<p>${esc(this._history.error)}</p>`;
    else if (this._history?.series) {
      body = rgbHistorySvg(this._history.series,
        this._history.windowStart, this._history.windowEnd,
        this._graphStyle());
    } else if (this._history?.points) {
      body = historySvg(this._history.points, min, max,
        this._config.accent === "theme"
          ? "var(--secondary-text-color, #9e9e9e)"
          : this._accent(),
        !this._rangeInfo(key).unconfirmed,
        this._history.windowStart, this._history.windowEnd,
        warning, this._graphFitLimits(), this._graphStyle());
    } else body = `<p>${esc(this._t("loading"))}</p>`;
    const entityId = this._entities()[key];
    const rangeNote = showLines && RANGES[key] &&
        this._history?.points
      ? (() => {
          const { complete, min, max, warning, unconfirmed } =
            this._rangeInfo(key);
          if (complete) return "";
          if (unconfirmed) {
            return `<p class="history-note">User limits ` +
              `unconfirmed — grey suggestion lines only, ` +
              `graph is not judged. Confirm in Configure ` +
              `→ Safety ranges.</p>`;
          }
          const reasons = [min, max, warning]
            .filter((b) => b.required && b.value === null)
            .map((b) => b.reason);
          return `<p class="history-note">User limits ` +
            `${esc(reasons.join(", ") || "not set up")} — ` +
            `limit lines not shown, graph is not judged ` +
            `in range.</p>`;
        })()
      : "";
    const hours = this._graphHours();
    const headState = key !== "rgb" ? this._state(key) : null;
    const headTrend = headState
      ? this._trendArrow(headState).trim() : "";
    const headValue = key === "rgb"
      ? esc(this._rgbNowText())
      : headState && headState.value !== null
        ? `${esc(headState.raw)}${headState.unit ? ` ${esc(headState.unit)}` : ""}${headTrend ? ` <span class="graph-trend" aria-hidden="true">${esc(headTrend)}</span>` : ""}`
        : "";
    const headClass = headState && headState.value !== null &&
        headState.live !== false
      ? this._graphValueClass(key, headState.value)
      : "unknown";
    const fitLimits = this._graphFitLimits();
    const hasLimits = [min, max, warning]
      .some((v) => v !== null);
    // v0.5.39 (reporter ask): on a graph card the outer
    // heading already shows name, value and the info
    // button, so the graph itself carries controls only —
    // no duplicate heading inside the graph. Hover still
    // updates that outer value. Other card kinds have no
    // outer graph heading, so their panel keeps its single
    // title/value heading.
    // v0.5.40 (reporter ask): the shortcut that opens
    // the entity history/more-info is labelled Hx, so it
    // is not mixed up with the graph-info i button.
    const duplicateHeading = this.kind === "graph";
    const hiddenButtons = this._hiddenGraphButtons();
    const rangeHours = [...new Set(
      [24, 168, seneyeGraphSpanHours(this._config)])]
      .sort((a, b) => a - b)
      .filter((h) => !hiddenButtons.has(`range_${h}`));
    const rangePicker = rangeHours.length
      ? `<span class="range-picker" role="group" aria-label="Graph range">${rangeHours.map((h) =>
          `<button class="action range ${hours === h ? "active" : ""}" data-history-hours="${h}" aria-pressed="${hours === h}">${seneyeGraphSpanLabel(h)}</button>`).join("")}</span>`
      : "";
    return `<div class="history">
      <div class="history-head${duplicateHeading ? " history-head-controls" : ""}">${duplicateHeading ? "" : `<span class="history-head-title">${esc(this._title(key))}${seneyeGraphInfoButton(key, this._t("graph_info"))} <span class="history-head-value ${headClass}" data-history-value>${headValue}</span></span>`}<span class="history-controls"><span class="history-controls-left">${entityId && !hiddenButtons.has("hx") ? `<button class="action history-shortcut" data-more-info="${esc(entityId)}" aria-label="${esc(this._t("history"))}" title="${esc(this._t("history"))}">Hx</button>` : ""}${this.kind === "graph" ? "" :
            `<button class="action" data-close-history aria-label="Close graph">✕</button>`}</span><span class="history-controls-right">${hasLimits && key !== "rgb" && !hiddenButtons.has("fit_limits") ? `<button class="action fit-toggle ${fitLimits ? "active" : ""}" data-graph-fit aria-pressed="${fitLimits}" title="Fit graph to limit lines">Fit limits</button>` : ""}${rangePicker}</span></span></span></div>
      ${this._barGaugeHtml(key)}${body}${this._historyStatsHtml(key)}${rangeNote}</div>`;
  }

  // Call a service and surface failure in the card: a
  // rejected promise or a sync throw becomes a visible
  // error, never a click that silently does nothing.
  async _callService(domain, service, data, label) {
    const hadError = !!this._serviceError;
    this._serviceError = null;
    try {
      const result = this._hass.callService(domain, service, data);
      if (result && typeof result.then === "function") {
        await result;
      }
      if (hadError) this._render();
      return true;
    } catch (err) {
      const message = err?.message || String(err);
      this._serviceError = `${label} failed: ${message}`;
      this._render();
      return false;
    }
  }

  // Why a button cannot act, or null when it can. Unknown
  // is normal for these two and never disables them: the
  // activate-slide text entity is write-only (native value
  // None, so HA state is "unknown" until a code is set,
  // and the code is never echoed back), and maintenance is
  // unknown until Seneye reports it or the switch is used.
  // Only not picked / not found / unavailable (or waiting
  // for HA) disables them.
  _buttonReason(key) {
    const reason = this._missingReason(key);
    return reason === "unknown" ? null : reason;
  }

  // Heater controller row (full/readings/compact only): a
  // configured climate entity's live state under the
  // tiles/strip, with Heat/Pause/Off and target steppers
  // forwarding to that entity through the user's existing
  // heater setup. The controller's own safeties stay in
  // the controller. Tapping the row outside the controls
  // opens the entity's own more-info page. Unset/empty hides the
  // row completely; a non-climate pick or a missing entity
  // shows disabled with the reason, like the feed shortcut,
  // and is never acted on. "Heating" is claimed only when
  // hvac_action says so: a heat/heat_cool/auto mode with no
  // hvac_action shows that mode's own label, never an
  // invented heating state. fan_only always reads Paused
  // and off always reads Off, whatever hvac_action claims.


  // Heater controls forward to the picked entities only:
  // Seneye never talks to the heater itself, and the
  // controller's own safeties stay in the controller.
  // Turning off asks first (inline confirm, no call until
  // confirmed); every action re-reads the live state and
  // does nothing when the entity is missing/unavailable.
  _heaterNum(value) {
    if (typeof value === "number") {
      return Number.isFinite(value) ? value : null;
    }
    if (typeof value === "string" && value.trim() !== "") {
      const parsed = Number(value);
      return Number.isFinite(parsed) ? parsed : null;
    }
    return null;
  }

  _heaterRound(value, step) {
    const text = String(step);
    const decimals = text.includes(".")
      ? text.split(".")[1].length : 0;
    const factor = 10 ** Math.max(decimals, 1);
    return Math.round(value * factor) / factor;
  }

  // Off-confirm and pending-target lifetime: a confirm
  // left sitting must disappear instead of turning the
  // heater off on a stale tap minutes later, and a
  // pending stepper target the entity never reflected
  // stops being the stepper base.
  _heaterConfirmFresh() {
    return !!this._heaterConfirmOff &&
      Date.now() - (this._heaterConfirmAt || 0) < 15000;
  }

  _heaterAskOff(entityId) {
    this._heaterConfirmOff = entityId;
    this._heaterConfirmAt = Date.now();
    if (this._heaterConfirmTimer) {
      clearTimeout(this._heaterConfirmTimer);
    }
    // Re-render at expiry so the stale confirm visibly
    // disappears even with no hass update in between.
    const timer = setTimeout(() => {
      if (!this._heaterConfirmFresh()) {
        this._heaterConfirmOff = null;
        this._render();
      }
    }, 15000);
    timer?.unref?.();
    this._heaterConfirmTimer = timer;
    this._render();
  }

  _heaterClearConfirm() {
    this._heaterConfirmOff = null;
    this._heaterConfirmAt = null;
    if (this._heaterConfirmTimer) {
      clearTimeout(this._heaterConfirmTimer);
      this._heaterConfirmTimer = null;
    }
  }

  // Pending stepper target: rapid taps accumulate from
  // the last target sent, not from a live state that has
  // not caught up yet (double-tap used to send the same
  // one-step target twice). Cleared when the entity
  // reflects it, on a failed call, on a mode/switch
  // change, or after the freshness window.
  _heaterPendingFor(entityId) {
    const pending = this._heaterPending;
    if (!pending || pending.entityId !== entityId ||
        Date.now() - pending.at >= 15000) {
      return null;
    }
    return pending;
  }

  _heaterSetPending(pending, call) {
    this._heaterPending = { ...pending, at: Date.now() };
    Promise.resolve(call).then((ok) => {
      if (ok === false &&
          this._heaterPending?.at === this._heaterPendingAt) {
        this._heaterPending = null;
      }
    }).catch(() => { this._heaterPending = null; });
    this._heaterPendingAt = this._heaterPending.at;
  }

  _heaterConfirmHtml(entityId) {
    if (!entityId || this._heaterConfirmOff !== entityId ||
        !this._heaterConfirmFresh()) {
      return "";
    }
    return `<span class="heater-confirm" role="alert">
      <span>${esc(this._t("turn_heater_off"))}</span>
      <button class="heater-control heater-confirm-yes"
        data-heater-confirm-off>${esc(this._t("confirm"))}</button>
      <button class="heater-control"
        data-heater-cancel-off>${esc(this._t("cancel"))}</button>
    </span>`;
  }

  _heaterSteppers(attr) {
    return `<button class="heater-control heater-step"
        ${attr}="-1"
        aria-label="${esc(this._t("decrease_target"))}"
        title="${esc(this._t("decrease_target"))}">−</button>
      <button class="heater-control heater-step"
        ${attr}="1"
        aria-label="${esc(this._t("increase_target"))}"
        title="${esc(this._t("increase_target"))}">+</button>`;
  }

  _heaterClimateControls(entityId, rawState, attrs, hasTarget) {
    let modes = Array.isArray(attrs.hvac_modes)
      ? attrs.hvac_modes.map((m) =>
          String(m).trim().toLowerCase()).filter(Boolean)
      : [];
    if (!modes.length) {
      // No hvac_modes reported: Heat/Off are the safe
      // standard pair; Pause is offered only when the
      // entity says it supports fan_only (or is in it).
      modes = rawState === "fan_only"
        ? ["heat", "fan_only", "off"] : ["heat", "off"];
    }
    const buttons = [];
    // Heat/cool and Auto are turn-on modes too: an entity
    // offering only off + heat_cool (or auto) must still
    // be turnable-on from the row. They are offered only
    // when the entity reports them in hvac_modes (or is
    // already in that mode), never on spec.
    for (const [mode, labelKey] of [["heat", "heat"],
        ["heat_cool", "heat_cool"], ["auto", "auto"],
        ["fan_only", "pause"], ["off", "heater_off"]]) {
      if ((mode === "heat_cool" || mode === "auto") &&
          !modes.includes(mode) && rawState !== mode) {
        continue;
      }
      if (!modes.includes(mode)) continue;
      const active = rawState === mode;
      buttons.push(`<button class="heater-control` +
        `${active ? " active" : ""}" data-heater-mode="${mode}"
        aria-pressed="${active}">${esc(this._t(labelKey))}</button>`);
    }
    if (hasTarget) {
      buttons.push(this._heaterSteppers(
        "data-heater-target-step"));
    }
    if (!buttons.length) return "";
    return `<span class="heater-controls">${buttons.join("")}` +
      `${this._heaterConfirmHtml(entityId)}</span>`;
  }

  _heaterPiecesControls(byKey) {
    const buttons = [];
    const switchPiece = byKey.heater_switch_entity;
    if (switchPiece &&
        ["on", "off"].includes(switchPiece.raw)) {
      for (const desired of ["on", "off"]) {
        // Highlight matches the switch itself (v0.5.54
        // reporter: "Buttons now do not match the state
        // of my switch" -- his plug stays on while the
        // element is off, and the Off button was lit).
        // The state word and border still follow the
        // actively-heating entity; the buttons control
        // the switch, so they show the switch.
        const active = switchPiece.raw === desired;
        buttons.push(`<button class="heater-control` +
          `${active ? " active" : ""}"
          data-heater-switch="${desired}"
          aria-pressed="${active}">` +
          `${esc(this._t(desired === "on"
            ? "heater_on" : "heater_off"))}</button>`);
      }
    }
    const targetPiece = byKey.heater_target_entity;
    if (targetPiece &&
        ["number", "input_number"].includes(
          targetPiece.id.split(".")[0]) &&
        this._heaterNum(targetPiece.state.state) !== null) {
      buttons.push(this._heaterSteppers(
        "data-heater-piece-target-step"));
    }
    if (!buttons.length) return "";
    return `<span class="heater-controls">${buttons.join("")}` +
      `${this._heaterConfirmHtml(switchPiece?.id)}</span>`;
  }

  _heaterClimateLive() {
    const rawId = this._config?.heater_entity;
    const entityId = typeof rawId === "string"
      ? rawId.trim() : "";
    if (!entityId || entityId.split(".")[0] !== "climate" ||
        !this._hass) return null;
    const state = this._hass.states?.[entityId];
    if (!state) return null;
    const rawState = String(state.state ?? "")
      .trim().toLowerCase();
    if (rawState === "unavailable" || rawState === "unknown") {
      return null;
    }
    const attrs = state.attributes &&
      typeof state.attributes === "object"
      ? state.attributes : {};
    return { entityId, state, rawState, attrs };
  }

  _heaterPieceLive(key, domains) {
    // Pieces act only when no climate entity is picked.
    const climateId = typeof this._config?.heater_entity ===
        "string" ? this._config.heater_entity.trim() : "";
    if (climateId || !this._hass) return null;
    const rawId = this._config?.[key];
    const entityId = typeof rawId === "string"
      ? rawId.trim() : "";
    if (!entityId ||
        !domains.includes(entityId.split(".")[0])) return null;
    const state = this._hass.states?.[entityId];
    if (!state) return null;
    const rawState = String(state.state ?? "")
      .trim().toLowerCase();
    if (rawState === "unavailable" || rawState === "unknown") {
      return null;
    }
    const attrs = state.attributes &&
      typeof state.attributes === "object"
      ? state.attributes : {};
    return { entityId, state, rawState, attrs };
  }

  _heaterSetMode(mode) {
    const live = this._heaterClimateLive();
    if (!live || !["heat", "heat_cool", "auto",
        "fan_only", "off"].includes(mode)) {
      return;
    }
    const modes = Array.isArray(live.attrs.hvac_modes)
      ? live.attrs.hvac_modes.map((m) =>
          String(m).trim().toLowerCase()) : [];
    if (modes.length && !modes.includes(mode)) return;
    if (mode === "fan_only" && !modes.includes("fan_only") &&
        live.rawState !== "fan_only") return;
    if (live.rawState === mode) return;
    if (mode === "off") {
      this._heaterAskOff(live.entityId);
      return;
    }
    this._heaterClearConfirm();
    this._heaterPending = null;
    this._callService("climate", "set_hvac_mode",
      { entity_id: live.entityId, hvac_mode: mode },
      this._t("heater"));
  }

  _heaterStepTarget(direction) {
    const live = this._heaterClimateLive();
    if (!live || ![1, -1].includes(direction)) return;
    // The entity's own step, whatever it is (0.1, 0.25,
    // 1, 2...); 0.5 only when it reports none.
    const attrStep = this._heaterNum(
      live.attrs.target_temp_step);
    const step = attrStep !== null && attrStep > 0
      ? attrStep : 0.5;
    const min = this._heaterNum(live.attrs.min_temp);
    const max = this._heaterNum(live.attrs.max_temp);
    const clamp = (value) => {
      let next = value;
      if (min !== null) next = Math.max(min, next);
      if (max !== null) next = Math.min(max, next);
      next = this._heaterRound(next, step);
      // Rounding must never push past a limit.
      if (min !== null) next = Math.max(min, next);
      if (max !== null) next = Math.min(max, next);
      return next;
    };
    const pending = this._heaterPendingFor(live.entityId);
    const low = pending?.low !== undefined &&
        pending.low !== this._heaterNum(
          live.attrs.target_temp_low)
      ? pending.low
      : this._heaterNum(live.attrs.target_temp_low);
    const high = pending?.high !== undefined &&
        pending.high !== this._heaterNum(
          live.attrs.target_temp_high)
      ? pending.high
      : this._heaterNum(live.attrs.target_temp_high);
    if (low !== null && high !== null) {
      // Step both together, preserving the range width;
      // at a limit the whole range stops, never squashes
      // (unless the width itself exceeds min..max).
      let nextLow = low + direction * step;
      let nextHigh = high + direction * step;
      if (min !== null && nextLow < min) {
        nextHigh += min - nextLow;
        nextLow = min;
      }
      if (max !== null && nextHigh > max) {
        nextLow -= nextHigh - max;
        nextHigh = max;
      }
      if (min !== null && nextLow < min) nextLow = min;
      nextLow = this._heaterRound(nextLow, step);
      nextHigh = this._heaterRound(nextHigh, step);
      if (min !== null) nextLow = Math.max(min, nextLow);
      if (max !== null) nextHigh = Math.min(max, nextHigh);
      if (nextLow === low && nextHigh === high) return;
      this._heaterSetPending(
        { entityId: live.entityId,
          low: nextLow, high: nextHigh },
        this._callService("climate", "set_temperature",
          { entity_id: live.entityId,
            target_temp_low: nextLow,
            target_temp_high: nextHigh },
          this._t("heater")));
      this._render();
      return;
    }
    if ((low === null) !== (high === null)) {
      const key = low !== null
        ? "target_temp_low" : "target_temp_high";
      const current = low !== null ? low : high;
      const pendingEnd = pending?.[key] !== undefined &&
          pending[key] !== current ? pending[key] : current;
      const next = clamp(pendingEnd + direction * step);
      if (next === pendingEnd) return;
      this._heaterSetPending(
        { entityId: live.entityId, [key]: next },
        this._callService("climate", "set_temperature",
          { entity_id: live.entityId, [key]: next },
          this._t("heater")));
      this._render();
      return;
    }
    const liveSingle = this._heaterNum(live.attrs.temperature);
    const single = pending?.temperature !== undefined &&
        pending.temperature !== liveSingle
      ? pending.temperature : liveSingle;
    if (single === null) return;
    const next = clamp(single + direction * step);
    if (next === single) return;
    this._heaterSetPending(
      { entityId: live.entityId, temperature: next },
      this._callService("climate", "set_temperature",
        { entity_id: live.entityId, temperature: next },
        this._t("heater")));
    this._render();
  }

  _heaterSetSwitch(desired) {
    const live = this._heaterPieceLive(
      "heater_switch_entity", ["switch", "input_boolean"]);
    if (!live || !["on", "off"].includes(desired) ||
        live.rawState === desired) return;
    if (desired === "off") {
      this._heaterAskOff(live.entityId);
      return;
    }
    this._heaterClearConfirm();
    this._heaterPending = null;
    this._callService(live.entityId.split(".")[0], "turn_on",
      { entity_id: live.entityId }, this._t("heater"));
  }

  _heaterStepPieceTarget(direction) {
    const live = this._heaterPieceLive(
      "heater_target_entity", ["number", "input_number"]);
    if (!live || ![1, -1].includes(direction)) return;
    const liveValue = this._heaterNum(live.state.state);
    const pending = this._heaterPendingFor(live.entityId);
    const value = pending?.value !== undefined &&
        pending.value !== liveValue
      ? pending.value : liveValue;
    if (value === null) return;
    const attrStep = this._heaterNum(live.attrs.step);
    const step = attrStep !== null && attrStep > 0
      ? attrStep : 0.5;
    const min = this._heaterNum(live.attrs.min);
    const max = this._heaterNum(live.attrs.max);
    let next = value + direction * step;
    if (min !== null) next = Math.max(min, next);
    if (max !== null) next = Math.min(max, next);
    next = this._heaterRound(next, step);
    if (min !== null) next = Math.max(min, next);
    if (max !== null) next = Math.min(max, next);
    if (next === value) return;
    const delta = next - value;
    this._heaterSetPending(
      { entityId: live.entityId, value: next },
      this._callService(live.entityId.split(".")[0],
        "set_value",
        { entity_id: live.entityId, value: next },
        this._t("heater")));
    // Range target as separate pieces: move the high end
    // by the same delta, preserving the width.
    const high = this._heaterPieceLive(
      "heater_target_high_entity",
      ["number", "input_number"]);
    if (high) {
      const highValue = this._heaterNum(high.state.state);
      if (highValue !== null) {
        let nextHigh = this._heaterRound(highValue + delta, step);
        const hMin = this._heaterNum(high.attrs.min);
        const hMax = this._heaterNum(high.attrs.max);
        if (hMin !== null) nextHigh = Math.max(hMin, nextHigh);
        if (hMax !== null) nextHigh = Math.min(hMax, nextHigh);
        if (nextHigh !== highValue) {
          this._callService(high.entityId.split(".")[0],
            "set_value",
            { entity_id: high.entityId, value: nextHigh },
            this._t("heater"));
        }
      }
    }
    this._render();
  }

  _heaterConfirmOffAction() {
    const entityId = this._heaterConfirmOff;
    const fresh = this._heaterConfirmFresh();
    this._heaterClearConfirm();
    this._heaterPending = null;
    // A stale confirm never turns anything off.
    if (!entityId || !fresh) {
      this._render();
      return;
    }
    const climate = this._heaterClimateLive();
    if (climate && climate.entityId === entityId) {
      if (climate.rawState !== "off") {
        this._callService("climate", "set_hvac_mode",
          { entity_id: entityId, hvac_mode: "off" },
          this._t("heater"));
      }
      this._render();
      return;
    }
    const piece = this._heaterPieceLive(
      "heater_switch_entity", ["switch", "input_boolean"]);
    if (piece && piece.entityId === entityId &&
        piece.rawState !== "off") {
      this._callService(entityId.split(".")[0], "turn_off",
        { entity_id: entityId }, this._t("heater"));
    }
    this._render();
  }

  _heaterCancelOff() {
    this._heaterClearConfirm();
    this._render();
  }

  // Hand-mapped heater pieces row: used only when no
  // climate heater_entity is picked. A plain switch is
  // labelled honestly On/Off — it might be controller
  // power or the heating output, so Heating/Idle is never
  // claimed from it. Probe/target are numeric states read
  // in their own unit and shown in the Seneye unit; the
  // alarm binary_sensor on is the Heater alarm warning.
  // Switch On/Off and a number target stepper forward to
  // those pieces; tapping outside the controls opens the
  // switch (else probe/target/alarm) entity's more-info. Missing
  // or unavailable pieces are named in the row and the
  // rest still shows; nothing picked hides the row.
  _heaterPiecesRow(title, disabled) {
    const pieces = HEATER_PIECE_FIELDS.map(
      ([key, , domains]) => {
        const raw = this._config?.[key];
        return { key, domains,
          id: typeof raw === "string" ? raw.trim() : "" };
      }).filter((piece) => piece.id);
    if (!pieces.length) return "";
    const bad = pieces.find((piece) =>
      !piece.domains.includes(piece.id.split(".")[0]));
    if (bad) {
      return disabled(`unsupported ${bad.key} domain ` +
        `"${bad.id.split(".")[0]}" — only ` +
        `${bad.domains.join("/")} can be that heater ` +
        "piece, so nothing is controlled");
    }
    if (!this._hass) return disabled("waiting for Home Assistant");
    const byKey = {};
    const problems = [];
    for (const piece of pieces) {
      const state = this._hass.states?.[piece.id];
      if (!state) {
        problems.push(`entity not found (${piece.id})`);
        continue;
      }
      const raw = String(state.state ?? "").trim().toLowerCase();
      if (raw === "unavailable" || raw === "unknown") {
        problems.push(`${this._t("unavailable")} (${piece.id})`);
        continue;
      }
      byKey[piece.key] = { ...piece, state, raw };
    }
    const numeric = (value) => {
      if (typeof value === "number") {
        return Number.isFinite(value) ? value : null;
      }
      if (typeof value === "string" && value.trim() !== "") {
        const parsed = Number(value);
        return Number.isFinite(parsed) ? parsed : null;
      }
      return null;
    };
    const seneyeTemp = this._state("temperature");
    const seneyeValue = seneyeTemp && seneyeTemp.value !== null
      ? seneyeTemp.value : null;
    const seneyeUnit = seneyeTemp?.unit?.trim() || "";
    const unitKey = (unit) => {
      const text = String(unit ?? "").trim().toLowerCase();
      if (text.includes("f")) return "f";
      if (text.includes("c")) return "c";
      return null;
    };
    const format = (value) => {
      const rounded = Math.round(value * 10) / 10;
      return (rounded === 0 ? 0 : rounded).toFixed(1);
    };
    // A piece temperature in the Seneye unit; its own
    // unit_of_measurement says what the number is in,
    // absent means already in the Seneye unit.
    const shownTemp = (piece) => {
      const value = numeric(piece.state.state);
      if (value === null) return null;
      const unit = typeof piece.state.attributes
        ?.unit_of_measurement === "string"
        ? piece.state.attributes.unit_of_measurement.trim()
        : "";
      const from = unitKey(unit) || unitKey(seneyeUnit);
      const to = unitKey(seneyeUnit) || unitKey(unit);
      const shown = !from || !to || from === to ? value
        : from === "f" ? (value - 32) * 5 / 9
        : value * 9 / 5 + 32;
      return { shown, unit: seneyeUnit || unit };
    };
    const details = [];
    const detailParts = [];
    let probePart = null;
    let probeShown = null;
    let targetLowShown = null;
    let targetHighShown = null;
    if (byKey.heater_probe_entity) {
      const probe = shownTemp(byKey.heater_probe_entity);
      if (probe === null) {
        problems.push("probe " + this._t("unavailable") +
          ` (${byKey.heater_probe_entity.id})`);
      } else {
        probeShown = probe;
        let text = `${this._t("probe")} ${format(probe.shown)}` +
          (probe.unit ? ` ${probe.unit}` : "");
        let suffix = "";
        if (seneyeValue !== null) {
          const diff = Math.round(
            (probe.shown - seneyeValue) * 10) / 10;
          const signed = diff > 0 ? `+${format(diff)}`
            : format(diff);
          suffix = `(${signed}` +
            (probe.unit ? ` ${probe.unit}` : "") +
            ` ${this._t("vs_seneye")})`;
          text += ` ${suffix}`;
        }
        details.push(text);
        // The "(0.0 °C vs Seneye)" difference is grey text
        // (v0.5.54 reporter), not the probe's zone colour.
        probePart = { label: this._t("probe"),
          text: text.slice(this._t("probe").length + 1,
            suffix ? text.length - suffix.length - 1
              : undefined),
          suffix, cls: "heater-temp-current" };
        detailParts.push(probePart);
      }
    }
    if (byKey.heater_target_entity) {
      const pendingPiece = this._heaterPendingFor(
        byKey.heater_target_entity.id);
      const target = pendingPiece?.value !== undefined
        ? shownTemp({ ...byKey.heater_target_entity,
            state: { ...byKey.heater_target_entity.state,
              state: String(pendingPiece.value) } })
        : shownTemp(byKey.heater_target_entity);
      if (target === null) {
        problems.push("target " + this._t("unavailable") +
          ` (${byKey.heater_target_entity.id})`);
      } else {
        const highPiece = byKey.heater_target_high_entity;
        const high = highPiece ? shownTemp(highPiece) : null;
        targetLowShown = target.shown;
        targetHighShown = high !== null ? high.shown : null;
        const targetText = `${this._t("target")} ` +
          `${format(target.shown)}` +
          (high !== null ? `–${format(high.shown)}` : "") +
          (target.unit ? ` ${target.unit}` : "");
        details.push(targetText);
        detailParts.push({ label: this._t("target"),
          text: targetText.slice(this._t("target").length + 1),
          cls: "heater-temp-target" });
      }
    } else if (byKey.heater_target_high_entity) {
      const high = shownTemp(byKey.heater_target_high_entity);
      if (high !== null) {
        targetHighShown = high.shown;
        const targetText = `${this._t("target")} ` +
          `${format(high.shown)}` +
          (high.unit ? ` ${high.unit}` : "");
        details.push(targetText);
        detailParts.push({ label: this._t("target"),
          text: targetText.slice(this._t("target").length + 1),
          cls: "heater-temp-target" });
      }
    }
    const heatingActive =
      byKey.heater_heating_entity?.raw === "on";
    const alarmLowPiece = byKey.heater_alarm_low_entity
      ? shownTemp(byKey.heater_alarm_low_entity) : null;
    const alarmHighPiece = byKey.heater_alarm_high_entity
      ? shownTemp(byKey.heater_alarm_high_entity) : null;
    if (alarmLowPiece !== null || alarmHighPiece !== null) {
      const alarmRangeText = `${this._t("alarm")} ` +
        (alarmLowPiece !== null ? format(alarmLowPiece.shown) : "—") +
        "–" +
        (alarmHighPiece !== null ? format(alarmHighPiece.shown) : "—") +
        ((alarmLowPiece?.unit || alarmHighPiece?.unit)
          ? ` ${alarmLowPiece?.unit || alarmHighPiece.unit}` : "");
      details.push(alarmRangeText);
      detailParts.push({ label: this._t("alarm"),
        text: alarmRangeText.slice(this._t("alarm").length + 1),
        cls: "heater-temp-alarm" });
    }
    const switchRaw = byKey.heater_switch_entity?.raw;
    const alarmActive =
      byKey.heater_alarm_entity?.raw === "on";
    const alarmText = alarmActive
      ? this._t("heater_alarm") : "";
    // Effective on/off (v0.5.52 reporter): his switch is a
    // smart plug powering the controller, so it stays on
    // while the heating element is off -- the row said On
    // with the probe at the top of target and nothing
    // heating. When an actively-heating entity is picked
    // and known, it drives the state word and border:
    // heating = Heating, not heating = Off. The On/Off
    // buttons still match the switch they control
    // (v0.5.54 reporter). Switch off
    // still wins (no power, whatever a stale sensor says),
    // and a missing/unavailable heating entity falls back
    // to the switch state, never an invented Off.
    const heatingRaw = byKey.heater_heating_entity?.raw;
    const heatingKnown = ["on", "off"].includes(heatingRaw);
    const effectiveRaw = switchRaw === "off" ? "off"
      : heatingKnown ? heatingRaw
      : switchRaw;
    let stateLabel = "";
    let stateClass = "pieces";
    if (heatingActive && switchRaw !== "off") {
      stateLabel = this._t("heating");
      stateClass = "heating";
    } else if (effectiveRaw === "on" ||
        effectiveRaw === "off") {
      stateLabel = this._t(
        effectiveRaw === "on" ? "heater_on" : "heater_off");
      stateClass = effectiveRaw;
    } else if (alarmActive) {
      stateLabel = alarmText;
      stateClass = "alarm";
    }
    const usable = stateLabel || details.length ||
      byKey.heater_alarm_entity;
    const tapId = pieces[0].id;
    if (!usable) {
      const shown = this._t("unavailable");
      return `<button class="heater-row heater-unavailable"
          data-heater data-more-info="${esc(tapId)}"
          aria-label="${esc(title)} ${esc(shown)}">
        <span class="heater-title">${esc(title)}</span>
        <span class="heater-state">${esc(shown)}</span>
        ${problems.length
          ? `<span class="heater-detail">` +
            `${esc(problems.join(" · "))}</span>` : ""}
      </button>`;
    }
    const detailText = [...details, ...problems].join(" · ");
    // Colour scheme (v0.5.52 reporter): current follows its
    // gauge zone (dodger blue below target, green in target,
    // red above), target is green, alarm is red -- the same
    // colours in the header text, the gauge bands and the
    // temperatures under the gauge.
    const lo0 = targetLowShown, hi0 = targetHighShown;
    const needle0 = probeShown?.shown ?? seneyeValue;
    const zoneCls = (value) => {
      if (value === null || (lo0 === null && hi0 === null)) {
        return "heater-temp-current";
      }
      const tLo = lo0 ?? hi0, tHi = hi0 ?? lo0;
      return value < tLo ? "heater-temp-below"
        : value > tHi ? "heater-temp-alarm"
        : "heater-temp-target";
    };
    if (probePart && probeShown) {
      probePart.cls = zoneCls(probeShown.shown);
    }
    const detailHtml = [
      ...detailParts.map((part) =>
        `<span class="${part.cls}">` +
        (part.label
          ? `<span class="heater-temp-label">` +
            `${esc(part.label)}</span> ` : "") +
        `${esc(part.text)}` +
        (part.suffix
          ? ` <span class="heater-temp-vs">` +
            `${esc(part.suffix)}</span>` : "") +
        `</span>`),
      ...(problems.length
        ? [`<span>${esc(problems.join(" · "))}</span>`] : []),
    ].join(" · ");
    // Linear thermostat gauge: alarm low/high setpoints
    // bound the axis when picked; below target dodger blue,
    // the target range green, above target red (reporter
    // reversed the v0.5.50 red/yellow). Needle = probe, else
    // Seneye temperature. Temperatures under the gauge:
    // alarm/target boundary labels on the scale, current
    // under its needle on its own line so close values
    // (27.4 target, 27.5 current) never collide. No target =
    // no gauge, never invented zones.
    let heaterGauge = "";
    {
      const lo = lo0, hi = hi0;
      const aLo = alarmLowPiece?.shown ?? null;
      const aHi = alarmHighPiece?.shown ?? null;
      const needle = needle0;
      if ((lo !== null || hi !== null) && needle !== null) {
        const tLo = lo ?? hi, tHi = hi ?? lo;
        const span0 = Math.max(tHi - tLo, 1);
        const axisMin = aLo !== null && aLo < tLo ? aLo
          : tLo - span0 * 1.5;
        const axisMax = aHi !== null && aHi > tHi ? aHi
          : tHi + span0 * 1.5;
        if (axisMax > axisMin) {
          const pct = (v) => Math.max(0, Math.min(100,
            (v - axisMin) / (axisMax - axisMin) * 100));
          const seg = (from, to, cls) => to > from
            ? `<span class="bar-gauge-seg ${cls}" style="left:${pct(from).toFixed(1)}%;width:${(pct(to)-pct(from)).toFixed(1)}%"></span>` : "";
          const unit = probeShown?.unit ||
            alarmLowPiece?.unit || alarmHighPiece?.unit ||
            seneyeUnit || "";
          const scaleLabel = (value, cls) => {
            const at = pct(value);
            const shift = at <= 2 ? "0"
              : at >= 98 ? "-100%" : "-50%";
            return `<span class="heater-scale-label ${cls}" ` +
              `style="left:${at.toFixed(1)}%;` +
              `transform:translateX(${shift})">` +
              `${format(value)}</span>`;
          };
          const scale = [
            ...(aLo !== null
              ? [scaleLabel(aLo, "heater-temp-alarm")] : []),
            scaleLabel(tLo, "heater-temp-target"),
            ...(tHi !== tLo
              ? [scaleLabel(tHi, "heater-temp-target")] : []),
            ...(aHi !== null
              ? [scaleLabel(aHi, "heater-temp-alarm")] : []),
          ].join("");
          const currentAt = pct(needle);
          const currentArrow = this._heaterTempArrow(
            needle,
            byKey.heater_probe_entity?.id ||
              "seneye-temperature",
            unit);
          const currentShift = currentAt <= 2 ? "0"
            : currentAt >= 98 ? "-100%" : "-50%";
          heaterGauge =
            `<div class="bar-gauge heater-gauge" role="img" ` +
            `aria-label="${esc(title)} thermostat gauge">` +
            `<span class="bar-gauge-track">` +
            seg(axisMin, tLo, "low") +
            seg(tLo, Math.max(tHi, tLo + span0 * 0.05),
              "heating-zone") +
            seg(Math.max(tHi, tLo), axisMax, "bad") +
            `<span class="bar-gauge-needle" ` +
            `style="left:${currentAt.toFixed(1)}%"></span>` +
            `</span>` +
            `<span class="heater-scale">${scale}</span>` +
            `<span class="heater-scale heater-scale-current">` +
            `<span class="heater-scale-label ` +
            `${zoneCls(needle)}" ` +
            `style="left:${currentAt.toFixed(1)}%;` +
            `transform:translateX(${currentShift})">` +
            `<span class="heater-current-arrow" ` +
            `data-heater-arrow="${currentArrow === "▲" ? "up" : currentArrow === "▼" ? "down" : "neutral"}">` +
            `${currentArrow}</span> ${format(needle)}` +
            `${unit ? ` ${esc(unit)}` : ""}</span></span></div>`;
        }
      }
    }
    const showAlarmSpan = alarmActive &&
      stateClass !== "alarm";
    const aria = [title, stateLabel, detailText,
      showAlarmSpan ? alarmText : ""]
      .filter(Boolean).join(" ");
    // On/Off (and steppers) sit in the header, right of the
    // title/state/detail; the gauge takes the full width
    // under the header (v0.5.52 reporter). Heating is shown
    // only when the picked actively-heating entity itself
    // is on -- never inferred from the switch -- and
    // data-heater-heating says which, so it can be checked.
    return `<div class="heater-row ${esc(stateClass)}` +
        `${alarmActive ? " heater-alarm-active" : ""}"
        data-heater data-heater-state="${esc(stateClass)}"
        data-heater-heating="${heatingActive ? "on" : "off"}">
      <button class="heater-main" data-more-info="${esc(tapId)}"
          aria-label="${esc(aria)}">
        <span class="heater-title">${esc(title)}</span>
        ${stateLabel
          ? `<span class="heater-state">${esc(stateLabel)}</span>`
          : ""}
        ${detailHtml
          ? `<span class="heater-detail">${detailHtml}</span>`
          : ""}
        ${showAlarmSpan
          ? `<span class="heater-alarm" role="alert">⚠️ ` +
            `${esc(alarmText)}</span>` : ""}
      </button>
      ${this._heaterPiecesControls(byKey)}
      ${heaterGauge}
    </div>`;
  }

  _heaterRow() {
    if (!["full", "readings", "compact"].includes(this.kind)) {
      return "";
    }
    const rawId = this._config?.heater_entity;
    const entityId = typeof rawId === "string"
      ? rawId.trim() : "";
    const title = this._t("heater");
    const disabled = (reason) =>
      `<button class="heater-row heater-disabled" data-heater
          disabled aria-disabled="true"
          aria-label="${esc(title)} ${esc(reason)}">
        <span class="heater-title">${esc(title)}</span>
        <span class="heater-detail">${esc(reason)}</span>
      </button>`;
    // Climate pick wins; hand-mapped pieces only when no
    // climate entity is picked.
    if (!entityId) return this._heaterPiecesRow(title, disabled);
    const domain = entityId.split(".")[0];
    if (domain !== "climate") {
      return disabled(`unsupported heater entity domain ` +
        `"${domain}" — only climate can be a heater ` +
        "controller, so nothing is controlled");
    }
    if (!this._hass) return disabled("waiting for Home Assistant");
    const state = this._hass.states?.[entityId];
    if (!state) return disabled(`entity not found (${entityId})`);
    const rawState = String(state.state ?? "").trim().toLowerCase();
    const attrs = state.attributes &&
      typeof state.attributes === "object"
      ? state.attributes : {};
    const action = typeof attrs.hvac_action === "string"
      ? attrs.hvac_action.trim().toLowerCase() : "";
    // Alarm/fault the climate entity itself exposes, shown
    // as a plain warning. Detected shapes only: state or
    // hvac_action containing alarm/fault/error; a status/
    // state attribute saying so; or an attribute whose key
    // contains alarm/fault/error with boolean true, an
    // active-ish string (a fault code/message counts, and
    // is shown), or a non-empty list of such strings.
    // Numbers never count — a high_temp_alarm: 30 style
    // attribute is a safety setting in the device, not an
    // active alarm — and neither do config-shaped keys
    // (threshold/limit/setpoint/temp/enabled/mode/delay/
    // duration/count/handling/action/type/sound/volume),
    // false/none/off/ok/normal/0-style
    // values, or numeric strings. Nothing is read from any
    // other entity: if the alarm lives on a separate entity
    // or is not exposed at all, no warning is invented.
    const alarmWord = /(alarm|fault|error)/;
    const alarmIgnored = new Set(["", "false", "none", "off",
      "ok", "normal", "0", "no", "inactive", "clear",
      "cleared", "unknown", "unavailable", "disabled",
      "enabled", "standby", "idle"]);
    const alarmGeneric = new Set(["true", "on", "active",
      "alarm", "fault", "error", "triggered", "tripped",
      "yes", "1"]);
    const alarmConfigKey =
      /(threshold|limit|setpoint|_temp|temperature|_enabled|_enable|_mode|_delay|_duration|_count|_handling|_action|_type|_sound|_volume)$/;
    let alarmDetail = "";
    let alarmFromState = alarmWord.test(rawState) ||
      alarmWord.test(action);
    let alarmActive = alarmFromState;
    for (const [key, value] of Object.entries(attrs)) {
      const name = key.toLowerCase();
      const isStatusKey = name === "status" || name === "state";
      if (!alarmWord.test(name) && !isStatusKey) continue;
      if (alarmConfigKey.test(name)) continue;
      const values = Array.isArray(value) ? value : [value];
      for (const item of values) {
        if (item === true && !isStatusKey) {
          alarmActive = true;
        } else if (typeof item === "string") {
          const text = item.trim();
          const lower = text.toLowerCase();
          if (alarmIgnored.has(lower) ||
              /^-?\d+(\.\d+)?$/.test(lower)) continue;
          if (isStatusKey && !alarmWord.test(lower)) continue;
          alarmActive = true;
          if (!alarmGeneric.has(lower) && !alarmDetail) {
            alarmDetail = text;
          }
        }
        // Numbers, false, null and objects never count.
      }
    }
    const alarmText = alarmActive
      ? this._t("heater_alarm") +
        (alarmDetail ? `: ${alarmDetail}` : "")
      : "";
    const alarmSpan = alarmText
      ? `<span class="heater-alarm" role="alert">⚠️ ` +
        `${esc(alarmText)}</span>`
      : "";
    if (rawState === "unavailable" || rawState === "unknown") {
      // No probe/target values beside an unavailable state:
      // stale attributes are not current readings. An alarm
      // the entity itself still exposes does show. The row
      // still opens more-info for the real entity.
      const shown = rawState === "unknown"
        ? `${this._t("unavailable")} (${this._t("unknown")})`
        : this._t("unavailable");
      return `<button class="heater-row heater-unavailable` +
          `${alarmActive ? " heater-alarm-active" : ""}"
          data-heater data-more-info="${esc(entityId)}"
          aria-label="${esc(title)} ${esc(shown)}` +
          `${alarmText ? ` ${esc(alarmText)}` : ""}">
        <span class="heater-title">${esc(title)}</span>
        <span class="heater-state">${esc(shown)}</span>
        <span class="heater-detail">${esc(entityId)}</span>
        ${alarmSpan}
      </button>`;
    }
    const fallbackLabel = (value) => {
      const text = String(value).replace(/[_-]+/g, " ").trim();
      return text ? text[0].toUpperCase() + text.slice(1)
        : this._t("unknown");
    };
    let stateLabel;
    let stateClass;
    if (rawState === "off") {
      stateLabel = this._t("heater_off");
      stateClass = "off";
    } else if (rawState === "fan_only") {
      stateLabel = this._t("paused");
      stateClass = "paused";
    } else if (alarmFromState) {
      stateLabel = this._t("heater_alarm");
      stateClass = "alarm";
    } else if (action === "off") {
      stateLabel = this._t("heater_off");
      stateClass = "off";
    } else if (action === "heating") {
      stateLabel = this._t("heating");
      stateClass = "heating";
    } else if (action === "idle") {
      stateLabel = this._t("idle");
      stateClass = "idle";
    } else if (action) {
      stateLabel = fallbackLabel(action);
      stateClass = action.replace(/[^a-z0-9]+/g, "-");
    } else {
      stateLabel = fallbackLabel(rawState);
      stateClass = rawState.replace(/[^a-z0-9]+/g, "-") ||
        "unknown";
    }
    // Temperatures in the Seneye temperature unit when the
    // tank reports one, so probe, target and the difference
    // all read in the unit beside them on the card. The
    // heater's own temperature_unit says what its numbers
    // are in; absent, they are assumed to already be in the
    // Seneye unit (no conversion invented). °C/°F only —
    // any other unit pair is shown unconverted as reported.
    const seneyeTemp = this._state("temperature");
    const seneyeValue = seneyeTemp && seneyeTemp.value !== null
      ? seneyeTemp.value : null;
    const unitKey = (unit) => {
      const text = String(unit ?? "").trim().toLowerCase();
      if (text.includes("f")) return "f";
      if (text.includes("c")) return "c";
      return null;
    };
    const seneyeUnit = seneyeTemp?.unit?.trim() || "";
    const heaterUnit = typeof attrs.temperature_unit === "string"
      ? attrs.temperature_unit.trim() : "";
    const displayUnit = seneyeUnit || heaterUnit;
    const fromKey = unitKey(heaterUnit) || unitKey(seneyeUnit);
    const toKey = unitKey(seneyeUnit) || unitKey(heaterUnit);
    const convert = (value) => {
      if (!fromKey || !toKey || fromKey === toKey) return value;
      return fromKey === "f"
        ? (value - 32) * 5 / 9 : value * 9 / 5 + 32;
    };
    const numeric = (value) => {
      if (typeof value === "number") {
        return Number.isFinite(value) ? value : null;
      }
      if (typeof value === "string" && value.trim() !== "") {
        const parsed = Number(value);
        return Number.isFinite(parsed) ? parsed : null;
      }
      return null;
    };
    const format = (value) => {
      const rounded = Math.round(value * 10) / 10;
      return (rounded === 0 ? 0 : rounded).toFixed(1);
    };
    const withUnit = (text) =>
      displayUnit ? `${text} ${displayUnit}` : text;
    const details = [];
    const detailParts = [];
    const probe = numeric(attrs.current_temperature);
    if (probe !== null) {
      const probeShown = convert(probe);
      let text = `${this._t("probe")} ` +
        withUnit(format(probeShown));
      let suffix = "";
      if (seneyeValue !== null) {
        const diff = Math.round(
          (probeShown - seneyeValue) * 10) / 10;
        const signed = diff > 0 ? `+${format(diff)}`
          : format(diff);
        suffix = `(${withUnit(signed)} ` +
          `${this._t("vs_seneye")})`;
        text += ` ${suffix}`;
      }
      details.push(text);
      // Grey difference text, as in the pieces row.
      detailParts.push({ label: this._t("probe"),
        text: text.slice(this._t("probe").length + 1,
          suffix ? text.length - suffix.length - 1
            : undefined),
        suffix });
    }
    const pending = this._heaterPendingFor(entityId);
    const targetLow = pending?.low !== undefined
      ? pending.low : numeric(attrs.target_temp_low);
    const targetHigh = pending?.high !== undefined
      ? pending.high : numeric(attrs.target_temp_high);
    const targetSingle = pending?.temperature !== undefined
      ? pending.temperature : numeric(attrs.temperature);
    let targetText = "";
    if (targetLow !== null && targetHigh !== null) {
      targetText = `${this._t("target")} ` + withUnit(
        `${format(convert(targetLow))}–` +
        `${format(convert(targetHigh))}`);
    } else if (targetSingle !== null) {
      targetText = `${this._t("target")} ` +
        withUnit(format(convert(targetSingle)));
    } else if (targetLow !== null || targetHigh !== null) {
      // Single-ended range (some controllers report only
      // one end): show the end that is reported.
      const end = targetLow !== null ? targetLow : targetHigh;
      targetText = `${this._t("target")} ` +
        withUnit(format(convert(end)));
    }
    if (targetText) {
      details.push(targetText);
      detailParts.push({ label: this._t("target"),
        text: targetText.slice(this._t("target").length + 1) });
    }
    const detailText = details.join(" · ");
    // The warning span is skipped only when the state label
    // already is the alarm wording with no extra detail, so
    // the row never reads "Heater Heater alarm Heater alarm".
    const showAlarmSpan = alarmActive &&
      !(stateClass === "alarm" && !alarmDetail);
    const aria = [title, stateLabel, detailText,
      showAlarmSpan ? alarmText : ""]
      .filter(Boolean).join(" ");
    const hasTarget = targetLow !== null ||
      targetHigh !== null || targetSingle !== null;
    return `<div class="heater-row ${esc(stateClass)}` +
        `${alarmActive ? " heater-alarm-active" : ""}"
        data-heater data-heater-state="${esc(stateClass)}">
      <button class="heater-main" data-more-info="${esc(entityId)}"
          aria-label="${esc(aria)}">
        <span class="heater-title">${esc(title)}</span>
        <span class="heater-state">${esc(stateLabel)}</span>
        ${detailText
          ? `<span class="heater-detail">` +
            detailParts.map((part) =>
              `<span class="heater-temp-label">` +
              `${esc(part.label)}</span> ${esc(part.text)}` +
              (part.suffix
                ? ` <span class="heater-temp-vs">` +
                  `${esc(part.suffix)}</span>` : "")
            ).join(" · ") + `</span>`
          : ""}
        ${showAlarmSpan ? alarmSpan : ""}
      </button>
      ${this._heaterClimateControls(
          entityId, rawState, attrs, hasTarget)}
    </div>`;
  }

  _buttons() {
    // Only the full and status cards render buttons at all.
    if (this._config.show_buttons === false ||
        this._config.hide_buttons === true ||
        !["full", "status"].includes(this.kind)) return "";
    const buttons = [];
    const maintenanceId = this._entities().maintenance_switch;
    if (maintenanceId) {
      const maintenance = this._state("maintenance_switch");
      const reason = this._buttonReason("maintenance_switch") ||
        (maintenance &&
          !["on", "off", "unknown"].includes(maintenance.raw)
          ? `unexpected state ${maintenance.raw}` : null);
      if (reason) {
        buttons.push(`<span class="button-wrap">
          <button class="action big" data-maintenance disabled
            aria-disabled="true">
            🔧 ${esc(this._t("maintenance"))} ${esc(this._t("unknown"))}</button>
          <span class="button-reason">${esc(reason)}</span></span>`);
      } else if (maintenance.raw === "unknown") {
        // State unknown: an explicit on/off pair, never a
        // blind toggle whose result the user cannot predict
        // and never a disabled button (using the switch is
        // how the state gets learned). The pair says the
        // current state is unknown beside it.
        buttons.push(`<span class="button-wrap"><span class="button-pair">
          <button class="action big" data-maintenance="on">
            🔧 ${esc(this._t("maintenance"))} ${esc(this._t("on"))}</button>
          <button class="action big" data-maintenance="off">
            🔧 ${esc(this._t("maintenance"))} ${esc(this._t("off"))}</button></span>
          <span class="button-reason">${esc(this._t("unknown"))}</span></span>`);
      } else {
        const on = maintenance.raw === "on";
        buttons.push(`<button class="action big ${on ? "active" : ""}"
          data-maintenance aria-pressed="${on}">
          🔧 ${esc(this._t("maintenance"))} ${esc(this._t(on ? "on" : "off"))}</button>`);
      }
    }
    const activateId = this._entities().activate_slide;
    if (activateId) {
      const reason = this._buttonReason("activate_slide");
      if (reason) {
        buttons.push(`<span class="button-wrap">
          <button class="action big" data-activate disabled
            aria-disabled="true">${esc(this._t("activate_slide"))}</button>
          <span class="button-reason">${esc(reason)}</span></span>`);
      } else {
        buttons.push(`<span class="activate">
          <input id="slide-code" type="password" placeholder="${esc(this._t("slide_code"))}"
            aria-label="${esc(this._t("slide_code"))}" autocomplete="off"
            value="${esc(this._slideCode || "")}">
          <button class="action big" data-activate>${esc(this._t("activate_slide"))}</button>
        </span>`);
      }
    }
    const feedId = this._config.feed_entity;
    if (feedId) {
      const domain = String(feedId).split(".")[0];
      const label = this._config.feed_label || this._t("feed");
      let reason = null;
      if (!FEED_SERVICES[domain]) {
        reason = `unsupported feed entity domain "${domain}" — ` +
          `only ${FEED_DOMAINS.join("/")} can be a feed ` +
          "shortcut, so nothing is toggled on spec";
      } else if (!this._hass?.states?.[feedId]) {
        reason = `entity not found (${feedId})`;
      } else if (["unavailable", "unknown"]
          .includes(this._hass.states[feedId].state)) {
        reason = this._hass.states[feedId].state;
      }
      if (reason) {
        buttons.push(`<span class="button-wrap">
          <button class="action big" data-feed disabled
            aria-disabled="true">🍽 ${esc(label)}</button>
          <span class="button-reason">${esc(reason)}</span></span>`);
      } else {
        buttons.push(`<button class="action big" data-feed>
          🍽 ${esc(label)}</button>`);
      }
    }
    const error = this._serviceError
      ? `<div class="service-error" role="alert">⚠️ ${esc(this._serviceError)}</div>`
      : "";
    return buttons.length || error
      ? `<div class="buttons">${buttons.join("")}</div>${error}` : "";
  }

  _render() {
    if (!this._config) return;
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    // A hass update re-renders the whole card; never wipe a
    // slide code the user is part-way through typing.
    const oldCode = this.shadowRoot.querySelector?.("#slide-code");
    if (oldCode && !this._clearSlideCode) {
      this._slideCode = oldCode.value;
      this._slideCodeFocus =
        this.shadowRoot.activeElement === oldCode;
      this._slideCodeSelection = [
        oldCode.selectionStart, oldCode.selectionEnd];
    }
    const config = this._config;
    const kind = this.kind || "full";
    const preset = this._preset();
    const accent = this._accent();
    const theme = ["dark", "light"].includes(config.theme)
      ? config.theme : "auto";
    const layout = config.layout === "compact" ? "compact" : "full";
    const tileSize = ["small", "large"].includes(config.tile_size)
      ? config.tile_size : "medium";
    const name = config.name || "Seneye";
    // Alert strip only where readings render: full/readings/
    // compact. The status card never duplicates it (its
    // editor has no reading/range pickers to feed it).
    const alertInfo = config.show_alert === false ||
      !["full", "readings", "compact"].includes(kind)
      ? { alerts: [], unknown: [] } : this._alertInfo();
    const alerts = alertInfo.alerts;
    const alertUnknown = alertInfo.unknown;
    const slideInfo = this._slideInfo();
    const slideDays = slideInfo.days;
    // Assumed 30-day slide life scale (labelled in the
    // slide note); same colour scheme as the ring/gauge.
    const slidePct = slideDays === null ? 0
      : Math.max(0, Math.min(100, (slideDays / 30) * 100));
    const slideClass = this._slideClass(slideDays);
    // Picked readings + order. Defaults per card: full = water
    // tiles then light row, readings = water, light = light
    // row, compact = temp/pH/NH3/O2 strip. Status/graph show
    // no tiles (graph has its own reading picker).
    const picked = Array.isArray(config.readings)
      ? config.readings
          .map((key) => seneyeReadingRow(key))
          .filter((row) => this._supported(row[0]))
      : null;
    // Generic readings in the entity map show as plain
    // tiles/strip items even with no readings pick; an
    // explicit pick (including []) decides instead.
    const genericRows = !picked &&
        ["full", "readings", "compact"].includes(kind)
      ? this._genericKeys().map(seneyeReadingRow) : [];
    const tileRows = [...(picked || this._defaultRows()),
      ...genericRows]
      .filter(([key]) => this._supported(key));
    const showTiles = ["full", "readings", "light"].includes(kind);
    const look = this._look();
    const cell = (row) => look === "tiles"
      ? this._tile(row) : this._dial(row, look);
    const pickedTiles = showTiles && picked
      ? picked.map(cell).join("") : "";
    const waterTiles = kind === "full" && !picked
      ? WATER.map(cell).join("")
      : kind === "readings" && !picked
        ? tileRows.map(cell).join("") : "";
    const lightTiles = (kind === "full" || kind === "light") && !picked
      ? LIGHT.filter(([key]) => this._supported(key))
          .map(cell).join("") : "";
    const genericTiles = kind === "full" && !picked
      ? genericRows.map(cell).join("") : "";
    const spectrumCurve = config.show_spectrum !== false &&
        (kind === "light" ||
        (kind === "full" && layout !== "compact"))
      ? (config.spectrum_style === "bars"
          ? this._spectrumBars() : this._spectrumGraphs())
      : "";
    const last = this._state("last_reading");
    // Photo header on every card kind (the generated
    // dashboard puts it on the first card of a set only, so
    // it is never repeated down the stack).
    const photo = typeof config.photo === "string" &&
      /^(https?:\/\/|\/local\/)/.test(config.photo.trim())
      ? config.photo.trim() : "";
    // The photo URL never enters the stylesheet or any
    // HTML string: it is set on the element below with
    // element.style.backgroundImage, so a URL containing
    // </style> or quotes cannot break out into markup.
    const statusPill = this._statusPill();
    // Slide section shows whenever the status section is on
    // for a kind that renders it — placeholder with the real
    // reason when no days/expiry source exists, expiry date
    // and derived/negative days when it does.
    const showSlide = this._showStatus() &&
      (kind === "status" || (kind === "full" && layout !== "compact"));
    const problemPills = this._problemPills();
    const strip = kind === "compact" ? tileRows.map(([key]) => {
      const state = this._state(key);
      // A ticked metric with no entity/state must still
      // show, with the real reason — never silently vanish
      // (tester ticked all metrics, light ones missing).
      const tag = "button";
      if (!state) {
        const reason = this._missingReason(key) || "no data";
        return `<${tag} class="strip-item unavailable"
          data-key="${esc(key)}" data-missing="${esc(reason)}"
          aria-label="${esc(this._title(key))} ${esc(reason)}">
        <span class="strip-title">${esc(this._title(key))}</span>
        <span class="strip-value">${esc(reason)}</span>
      </${tag}>`;
      }
      const reason = state.value === null
        ? (this._missingReason(key) || "not a number") : null;
      const judgement = this._judge(key, state.value);
      return `<${tag} class="strip-item ${judgement}"
          data-key="${esc(key)}" ${reason ? `data-missing="${esc(reason)}"` : ""}
          aria-label="${esc(this._title(key))} ${esc(state.raw)}${reason ? ` ${esc(reason)}` : ""}">
        <span class="strip-title">${esc(this._title(key))}</span>
        <span class="strip-value">${esc(state.raw)}<small>${esc(state.unit)}</small></span>
        ${reason ? `<span class="strip-reason">${esc(reason)}</span>`
          : judgement === "unknown"
            ? `<span class="strip-reason">${esc(this._judgeReason(key))}</span>` : ""}
      </${tag}>`;
    }).join("") : "";
    const graphKey = kind === "graph"
      ? this._graphReading() : null;
    // Chips: configured readings plus the picked one even
    // when missing — a missing picked reading is marked,
    // never swapped for a different reading.
    const graphChipKeys = kind === "graph" &&
        config.hide_chip_row !== true
      ? this._visibleGraphKeys()
      : [];
    const graphChips = graphChipKeys.map((key) => {
      const reason = key === "rgb" || key === "raw" ? null
        : !this._supported(key)
        ? `not a ${this._model() || ""} reading`
        : this._missingReason(key) ||
          (this._state(key)?.value === null ? "not a number" : null);
      const dots = key === "rgb"
        ? seneyeRgbDots(["red", "green", "blue"])
        : key === "raw"
          ? seneyeRgbDots(["blue", "green", "red"]) : "";
      return `<button class="chip ${key === graphKey ? "active" : ""}${reason ? " unavailable" : ""}"
          data-graph-reading="${esc(key)}"
          ${reason ? `data-missing="${esc(reason)}" title="${esc(reason)}"` : ""}
          aria-label="${esc(this._title(key))}${reason ? ` ${esc(reason)}` : ""}">${dots}${esc(this._chipLabel(key))}${reason ? " ?" : ""}</button>`;
    }).join("");
    const graphState = graphKey && graphKey !== "rgb" &&
        graphKey !== "raw"
      ? this._state(graphKey) : null;
    const graphReason = graphKey && graphKey !== "rgb" &&
        graphKey !== "raw"
      ? (!this._supported(graphKey)
          ? `not a ${this._model() || ""} reading on this tank`
          : this._missingReason(graphKey) ||
            (graphState && graphState.value === null
              ? "not a number" : null))
      : null;
    const rgbPrefix = this._rgbPrefix();
    const rgbValues = {};
    const rgbNow = ["red", "green", "blue"].map((c) => {
      const state = rgbPrefix
        ? this._state(`${rgbPrefix}${c}`) : null;
      rgbValues[c] = state && state.value !== null
        ? state.value : null;
      return seneyeRgbValue(c,
        `${c[0].toUpperCase()} ${state &&
          state.value !== null
          ? `${esc(state.raw)}%` : "no data"}`);
    }).join(" · ");
    // RAW RGB header: coloured dots and values only. The
    // graph title line above already carries the one info
    // "i" button (v0.5.41 reporter ask: no extra "i" here).
    const rgbHeader = seneyeRgbDots(["red", "green", "blue"]) +
      rgbNow;
    const rawHeader = seneyeRgbDots(["blue", "green", "red"]) +
      this._rawNow();
    // Two-line graph header on every graph card (reporter
    // ask): "Temperature:" on line one, the value on line
    // two coloured by its current warning level — blue
    // below the limit min, green in range, orange in the
    // warning zone, red above the limit max, neutral when
    // limits are unconfirmed/unchecked or the reading is
    // stale. Fixed two-line height keeps panel cards in
    // step whatever the reading name length.
    const graphValueClass = graphState &&
        graphState.live !== false
      ? this._graphValueClass(graphKey, graphState.value)
      : "unknown";
    const graphTrend = graphState
      ? this._trendArrow(graphState).trim() : "";
    const graphNow = kind === "graph" && !graphKey
      ? `<div class="graph-now graph-missing" data-graph-key=""><span class="graph-now-title">${esc(this._t("all_graph_hidden"))}</span><span class="graph-now-value unknown">—</span></div>`
      : kind === "graph" && graphKey
      ? `<div class="graph-now" data-graph-key="${esc(graphKey)}"><span class="graph-now-title">${esc(this._title(graphKey))}:${seneyeGraphInfoButton(graphKey, this._t("graph_info"))}</span><span class="graph-now-value ${graphValueClass}">${graphKey === "rgb"
          ? rgbHeader
          : graphKey === "raw"
          ? rawHeader
          : graphState && graphState.value !== null
          ? `${esc(graphState.raw)}<small>${esc(graphState.unit)}</small>${graphTrend ? ` <span class="graph-trend" aria-hidden="true">${esc(graphTrend)}</span>` : ""}`
          : `<span class="graph-missing">${esc(graphReason || "no data")}</span>`}</span></div>`
      : "";
    const lastReason = this._showStatus() &&
        ["full", "status"].includes(kind)
      ? this._missingReason("last_reading") : null;
    const lastFooter = this._showStatus() &&
        ["full", "status"].includes(kind)
      ? `<footer>${esc(this._t("last_reading"))}: ${last && !lastReason
          ? esc(last.raw) : esc(lastReason || "unknown")}</footer>`
      : "";
    const slideSection = !showSlide ? "" : slideInfo.reason
      ? `<div class="slide slide-missing" data-missing="${esc(slideInfo.reason)}">
          <div class="slide-row"><span>${esc(this._t("slide_life"))}</span>
            <span>${esc(slideInfo.reason)}</span></div></div>`
      : `<div class="slide">
            <div class="slide-row"><span>${esc(this._t("slide_life"))}</span>
              <span>${esc(this._slideText(slideInfo))}</span></div>
            ${slideDays !== null ? `<div class="bar" role="progressbar" aria-valuenow="${Math.max(0, slideDays)}"
              aria-valuemin="0" aria-valuemax="${Math.max(30, slideDays)}"
              aria-label="${esc(this._t("slide_life"))}: ${esc(this._slideText(slideInfo))}; bar scale assumes a 30-day slide life">
              <div class="${slideClass}" style="width:${slidePct}%"></div>
            </div>
            <div class="slide-note">Bar scale assumes a 30-day slide life; Seneye reports days/expiry, not a start date.</div>` : ""}
            ${slideInfo.note ? `<div class="slide-note">${esc(slideInfo.note)}</div>` : ""}
          </div>`;

    this.shadowRoot.innerHTML = `
    <style>
      :host { display: block; --accent: ${accent};
        container-type: inline-size; }
      .card {
        box-sizing: border-box; max-width: 100%;
        --seneye-card-border:
          var(--divider-color, rgba(127,127,127,.25));
        --seneye-line: rgba(127,127,127,.3);
        --seneye-line-strong: rgba(127,127,127,.45);
        --seneye-on-accent: #fff;
        background: var(--ha-card-background, var(--card-background-color, #161b26));
        color: var(--primary-text-color, #e8edf5);
        border-radius: var(--ha-card-border-radius, 18px);
        border: 1px solid var(--seneye-card-border);
        border-top: 4px solid var(--accent);
        padding: 18px; font-family: var(--paper-font-body1_-_font-family, system-ui, sans-serif);
        box-shadow: var(--ha-card-box-shadow, 0 8px 28px rgba(0,0,0,.35));
      }
      /* HA-theme accent: the theme primary colour shows
         only on selected states (24h/7d, reading chip,
         selected tile/strip, active toggles, focus). The
         card, top and graph borders use HA's card border
         colour (divider fallback); headers, unselected
         buttons/chips and other lines stay neutral theme
         surfaces/text. Preset/custom modes are unchanged. */
      .card.accent-theme {
        --seneye-card-border: var(--ha-card-border-color,
          var(--divider-color, rgba(127,127,127,.25)));
        --seneye-line: var(--seneye-card-border);
        --seneye-line-strong: var(--divider-color,
          var(--ha-card-border-color, rgba(127,127,127,.45)));
        --seneye-on-accent: var(--text-primary-color, #fff);
        border-color: var(--seneye-card-border);
        border-top: 1px solid var(--seneye-card-border);
      }
      .card.accent-theme .preset {
        color: var(--secondary-text-color, inherit);
      }
      .card.accent-theme .history {
        border-color: var(--seneye-card-border);
        background: var(--secondary-background-color,
          rgba(127,127,127,.07));
      }
      .card.accent-theme figure.spectrum-curve {
        border-color: var(--seneye-card-border);
      }
      .card.accent-theme .action,
      .card.accent-theme .chip {
        border-color: var(--seneye-line-strong);
        background: var(--secondary-background-color,
          rgba(127,127,127,.08));
        color: var(--primary-text-color, inherit);
      }
      .card.accent-theme .action.active,
      .card.accent-theme .chip.active,
      .card.accent-theme .heater-control.active {
        background: var(--primary-color, #26a69a);
        border-color: var(--primary-color, #26a69a);
        color: var(--seneye-on-accent);
      }
      .card.accent-theme .tile.selected,
      .card.accent-theme .strip-item.selected {
        outline-color: var(--primary-color, #26a69a);
      }
      .card.accent-theme .heater-row:focus-visible,
      .card.accent-theme .heater-main:focus-visible,
      .card.accent-theme .heater-control:focus-visible {
        outline-color: var(--primary-color, #26a69a);
      }
      .card.accent-theme .dial-value {
        stroke: var(--secondary-text-color, #9e9e9e);
      }
      .card.no-top-border {
        border-top: 1px solid var(--seneye-card-border);
      }
      .card.dark { background: #141a26; color: #e8edf5; }
      .card.light { background: #f7fafc; color: #16202e; }
      .card.compact { padding: 12px; }
      .photo { margin: -18px -18px 14px; min-height: 150px;
        border-radius: 14px 14px 0 0; background-size: cover;
        background-position: center; display: flex; align-items: flex-end;
        padding: 14px 18px; color: #fff; }
      .card.compact .photo { margin: -12px -12px 10px; min-height: 90px; }
      header { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; width: 100%; }
      h2 { margin: 0; font-size: 1.45rem; letter-spacing: .01em; flex: 1; min-width: 8rem; }
      .preset { font-size: .78rem; font-weight: 800; letter-spacing: .08em;
        text-transform: uppercase; color: var(--accent); }
      .pill { padding: 7px 14px; border-radius: 999px; font-weight: 700;
        font-size: .85rem; min-height: 34px; display: inline-flex; align-items: center; }
      .pill.good { background: rgba(67,160,71,.22); color: #81c784; }
      .card.light .pill.good { color: #2e7d32; }
      .pill.bad { background: rgba(219,68,55,.22); color: #e57373; }
      .card.light .pill.bad { color: #c62828; }
      .pill.warn { background: rgba(244,180,0,.2); color: #ffd54f; }
      .card.light .pill.warn { color: #8d6e00; }
      .empty-note { margin-top: 14px; padding: 12px 16px;
        border-radius: 14px; font-weight: 650; line-height: 1.5;
        border: 1px solid var(--seneye-line-strong); }
      .alert { margin-top: 14px; padding: 14px 16px; border-radius: 14px;
        background: rgba(219,68,55,.16); border: 1px solid rgba(229,115,115,.55);
        font-weight: 650; line-height: 1.55; }
      .alert.low { background: rgba(30,144,255,.16);
        border-color: rgba(30,144,255,.6); }
      .alert.mixed { background: linear-gradient(90deg,
        rgba(30,144,255,.16), rgba(219,68,55,.16)); }
      .alert.unknown { background: rgba(244,180,0,.14);
        border-color: rgba(244,180,0,.55); }
      .service-error { margin-top: 12px; padding: 12px 16px;
        border-radius: 14px; font-weight: 650; line-height: 1.5;
        background: rgba(219,68,55,.16);
        border: 1px solid rgba(229,115,115,.55); }
      .button-wrap { display: inline-flex; flex-direction: column;
        gap: 4px; align-items: flex-start; }
      .button-pair { display: inline-flex; gap: 8px;
        flex-wrap: wrap; }
      .button-reason { font-size: .8rem; opacity: .75;
        max-width: 22rem; line-height: 1.4; }
      .action:disabled { opacity: .55; cursor: not-allowed; }
      .heater-row { appearance: none; display: flex;
        flex-wrap: wrap; align-items: center; gap: 4px 10px;
        width: 100%; box-sizing: border-box; margin-top: 12px;
        padding: 10px 14px; border-radius: 14px; cursor: pointer;
        border: 1px solid var(--seneye-line);
        background: transparent; color: inherit;
        font: inherit; text-align: left; line-height: 1.4; }
      .heater-row:focus-visible { outline: 3px solid var(--accent);
        outline-offset: 2px; }
      .heater-main { appearance: none; display: inline-flex;
        flex-wrap: wrap; align-items: center; gap: 4px 10px;
        background: none; border: none; color: inherit;
        font: inherit; text-align: left; cursor: pointer;
        padding: 0; }
      .heater-main:focus-visible,
      .heater-control:focus-visible {
        outline: 3px solid var(--accent); outline-offset: 2px; }
      .heater-controls { display: inline-flex; flex-wrap: wrap;
        align-items: center; gap: 6px; margin-left: auto; }
      .heater-control { appearance: none; cursor: pointer;
        border: 1px solid var(--seneye-line-strong);
        background: rgba(127,127,127,.12); color: inherit;
        font: inherit; font-weight: 700; font-size: .85rem;
        border-radius: 999px; padding: 5px 12px;
        min-height: 32px; }
      .heater-control.active { background: rgba(251,140,0,.28);
        border-color: rgba(251,140,0,.9); }
      .heater-step { min-width: 36px; padding: 5px 8px;
        font-size: 1rem; line-height: 1; }
      .heater-confirm { display: inline-flex; flex-wrap: wrap;
        align-items: center; gap: 6px; font-weight: 750; }
      .heater-confirm-yes { border-color: rgba(239,83,80,.9);
        background: rgba(219,68,55,.2); }
      .heater-title { font-weight: 800; }
      .heater-state { font-weight: 750; opacity: .88; }
      /* No container opacity: it dimmed the white
         Probe/Target/Alarm words to grey against the
         full-strength Heater title (reporter
         2027-01-02). Values carry their own colours. */
      .heater-detail { font-weight: 650; opacity: 1; }
      /* Transparent background, thin orange border all
         round (v0.5.52 reporter) -- no orange wash, no
         thick inset edge. */
      .heater-row.heating, .heater-row.on {
        border: 1px solid rgba(251,140,0,.9);
        background: transparent; box-shadow: none; }
      .heater-row.heating .heater-state,
      .heater-row.on .heater-state { color: #fb8c00;
        opacity: 1; }
      .card.light .heater-row.heating .heater-state,
      .card.light .heater-row.on .heater-state {
        color: #e65100; }
      .heater-alarm { font-weight: 800; color: #e57373; }
      .card.light .heater-alarm { color: #c62828; }
      .heater-row.heater-alarm-active {
        border: 1px solid rgba(239,83,80,.9);
        background: transparent; box-shadow: none; }
      /* Heater colour scheme, same in header, gauge and
         scale: below target dodger blue, target green,
         alarm/above red. */
      /* Probe/Target/Alarm words capitalised and white
         (v0.5.52 reporter); values keep their zone colour.
         White on the dark card, dark on a light card so
         the words never vanish. */
      .heater-temp-label { font-weight: 800;
        color: var(--primary-text-color, #fff); opacity: 1; }
      .card.dark .heater-temp-label { color: #fff; }
      /* White on dark/auto (reporter 2027-01-02: the
         auto theme has no .dark class, so the arrow
         inherited the blue zone colour); dark on light. */
      .heater-current-arrow { font-weight: 800;
        color: var(--primary-text-color, #fff); }
      .card.dark .heater-current-arrow { color: #fff; }
      .card.light .heater-current-arrow { color: #16202e; }
      .card.light .heater-temp-label { color: #16202e; }
      .heater-temp-below { color: #42a5f5; opacity: 1; }
      .card.light .heater-temp-below { color: #1565c0; }
      .heater-temp-target { color: #66bb6a; opacity: 1; }
      .card.light .heater-temp-target { color: #2e7d32; }
      .heater-temp-alarm { color: #ef5350; opacity: 1; }
      .card.light .heater-temp-alarm { color: #c62828; }
      /* "(0.0 °C vs Seneye)" difference in grey text
         (v0.5.54 reporter), whatever the zone. */
      .heater-temp-vs {
        color: var(--secondary-text-color, #9e9e9e);
        opacity: 1; }
      .heater-scale { position: relative; display: block;
        height: 1.05rem; margin-top: 2px; }
      .heater-scale-current { height: 1.15rem; }
      .heater-scale-label { position: absolute; top: 0;
        font-size: .78rem; font-weight: 750;
        white-space: nowrap; }
      .heater-scale-current .heater-scale-label {
        font-size: .85rem; font-weight: 800; }
      .heater-row.heater-disabled,
      .heater-row.heater-unavailable { opacity: .65;
        border-style: dashed; }
      .heater-row.heater-disabled { cursor: not-allowed; }
      .card.kind-compact .heater-row,
      .card.compact .heater-row { margin-top: 8px;
        padding: 7px 10px; border-radius: 12px;
        font-size: .88rem; }
      .tile.unavailable { opacity: .65; border-style: dashed; }
      .tile.unknown { border-color: rgba(158,158,158,.7);
        box-shadow: inset 0 -4px 0 rgba(158,158,158,.8); }
      .tile-reason, .strip-reason { font-size: .74rem; opacity: .8;
        font-weight: 650; line-height: 1.3; }
      .unavailable-value { font-size: .95rem !important; }
      .slide-note, .history-note { font-size: .82rem; opacity: .75;
        margin-top: 6px; line-height: 1.45; }
      .slide-missing { opacity: .8; }
      .chip.unavailable { opacity: .65; border-style: dashed; }
      .graph-missing { font-size: 1rem; opacity: .8; }
      .grid { display: grid; gap: 12px; margin-top: 16px;
        grid-template-columns: repeat(auto-fit, minmax(118px, 1fr)); }
      .grid.small { grid-template-columns: repeat(auto-fit, minmax(88px, 1fr)); gap: 8px; }
      .grid.large { grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); }
      .tile { appearance: none; border: 1px solid var(--seneye-line);
        background: rgba(127,127,127,.08); color: inherit; border-radius: 16px;
        padding: 16px 12px; min-height: 104px; cursor: pointer; text-align: center;
        display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 5px; }
      .grid.small .tile { min-height: 78px; padding: 10px 6px; }
      .grid.large .tile { min-height: 132px; }
      .tile:active { transform: scale(.98); }
      .tile.selected { outline: 3px solid var(--accent); }
      .tile.good { border-color: rgba(102,187,106,.65);
        box-shadow: inset 0 -4px 0 rgba(102,187,106,.75); }
      .tile.warn { border-color: rgba(251,140,0,.85);
        box-shadow: inset 0 -4px 0 rgba(251,140,0,.9);
        background: rgba(251,140,0,.12); }
      .tile.bad { border-color: rgba(239,83,80,.8);
        box-shadow: inset 0 -4px 0 rgba(239,83,80,.9);
        background: rgba(219,68,55,.13); }
      .tile-icon { font-size: 1.35rem; line-height: 1; }
      .tile-value { font-size: 1.55rem; font-weight: 800; line-height: 1.1;
        overflow-wrap: anywhere; }
      .grid.small .tile-value { font-size: 1.15rem; }
      .grid.large .tile-value { font-size: 1.9rem; }
      /* Unit on the number's baseline at a readable size:
         a tiny raised unit read as a superscript (the °C
         beside the big temperature). */
      .tile-value small { font-size: .95rem; font-weight: 650; opacity: .72;
        margin-left: 3px; vertical-align: baseline; line-height: 1; }
      .tile-title { font-size: .82rem; opacity: .78; font-weight: 650; }
      .section { margin-top: 20px; font-size: .82rem; font-weight: 800;
        letter-spacing: .12em; text-transform: uppercase; opacity: .68; }
      .history { box-sizing: border-box; max-width: 100%; min-height: 180px; margin-top: 16px; padding: 14px; border-radius: 16px;
        border: 1px solid var(--accent); background: rgba(127,127,127,.07); }
      .history-head { display: flex; justify-content: space-between;
        align-items: center; gap: 10px; flex-wrap: wrap; }
      .history-head-controls { justify-content: flex-end; }
      .history-controls { display: flex; flex: 1 1 auto;
        justify-content: space-between; align-items: center;
        gap: 10px; flex-wrap: wrap; }
      .history-controls-left { display: inline-flex; gap: 8px;
        margin-right: auto; }
      .history-controls-right { display: inline-flex; gap: 8px;
        align-items: center; margin-left: auto;
        justify-content: flex-end; }
      .graph-trend { font-size: 1.15em; font-weight: 800; }
      .history-head-value.good { color: #66bb6a; }
      .history-head-value.warn { color: #fb8c00; }
      .history-head-value.bad { color: #ef5350; }
      .history-head-value.below { color: #42a5f5; }
      /* Spectrum note/title wrap inside the card: the
         note ran off the right edge on narrow cards. */
      .spectrum-empty, .spectrum-note { opacity: .75;
        box-sizing: border-box; max-width: 100%;
        padding: 0 8px 6px; white-space: normal;
        overflow-wrap: anywhere; line-height: 1.45; }
      .spectrum-empty { margin: 8px 0 4px; }
      .spectrum-note { margin: 2px 0 4px; font-size: 12px; }
      .spectrum-info, .graph-info-btn { display: inline-flex; align-items: center; justify-content: center; width: 22px; height: 22px; min-width: 22px; margin-left: 6px; padding: 0; border: 1px solid currentColor; border-radius: 50%; background: transparent; color: inherit; font-size: 12px; font-style: italic; font-weight: 700; opacity: .8; vertical-align: middle; cursor: pointer; }
      .graph-info-btn:focus-visible, .graph-info-close:focus-visible { outline: 3px solid var(--accent); outline-offset: 2px; }
      .history-head-title { font-weight: 750; display: inline-flex; align-items: center; gap: 4px; flex-wrap: wrap; }
      .history-head-value { font-weight: 800; }
      .history-head-value small, .graph-now-value small { font-size: .8rem; opacity: .75; }
      svg.history-graph { touch-action: pan-y; cursor: crosshair; }
      .history-hover-line { stroke: var(--accent); stroke-width: 2; stroke-dasharray: 5 4; }
      .history-hover-dot { fill: var(--accent); stroke: #fff; stroke-width: 2; }
      .history-hover-text { fill: currentColor; font-size: 14px; font-weight: 750; paint-order: stroke; stroke: rgba(0,0,0,.45); stroke-width: 3px; }
      .graph-info-backdrop { position: fixed; inset: 0; z-index: 999; display: flex; align-items: center; justify-content: center; padding: 18px; box-sizing: border-box; background: rgba(0,0,0,.55); }
      .graph-info-modal { width: min(420px, 100%); max-height: 90vh; overflow: auto; box-sizing: border-box; border-radius: 18px; padding: 18px; background: var(--ha-card-background, var(--card-background-color, #161b26)); color: var(--primary-text-color, #e8edf5); border: 1px solid var(--seneye-line-strong); box-shadow: 0 18px 50px rgba(0,0,0,.45); }
      .graph-info-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
      .graph-info-head h3 { margin: 0; font-size: 1.25rem; }
      .graph-info-close { width: 40px; height: 40px; border-radius: 50%; border: 1px solid var(--seneye-line-strong); background: transparent; color: inherit; font-size: 1rem; cursor: pointer; }
      .graph-info-kind { font-weight: 800; color: var(--accent); margin: 10px 0 4px; }
      .graph-info-current, .graph-info-note { margin: 4px 0; line-height: 1.45; }
      .graph-info-modal h4 { margin: 16px 0 6px; }
      .graph-info-row { display: flex; justify-content: space-between; gap: 16px; padding: 8px 0; border-top: 1px solid var(--seneye-line); }
      .spectrum-graphs { display: grid; gap: 12px; margin-top: 10px;
        grid-template-columns: repeat(auto-fit, minmax(min(250px, 100%), 1fr)); }
      figure.spectrum-curve { margin: 0; padding: 10px 8px 2px; border-radius: 16px;
        box-sizing: border-box; max-width: 100%; min-width: 0;
        background: rgba(8,12,22,.55); border: 1px solid rgba(255,255,255,.08);
        color: #e8edf5; }
      .card.light figure.spectrum-curve { background: #101826; }
      figcaption { font-weight: 750; padding: 0 8px 2px;
        overflow-wrap: anywhere; line-height: 1.4; }
      .rgb-dots { display: inline-flex; gap: 3px;
        align-items: center; vertical-align: middle;
        margin: 0 6px 2px 0; }
      .rgb-dot { display: inline-block; width: 9px; height: 9px;
        border-radius: 50%; flex: none;
        box-shadow: inset 0 0 0 1px rgba(0,0,0,.25); }
      .history-stats { display: flex; align-items: center;
        margin: 8px 0 2px; font-size: .9rem; font-weight: 650;
        overflow-wrap: anywhere; }
      .history-stat { flex: 1 1 0; display: inline-flex;
        align-items: center; gap: 5px; }
      .history-stat-min { justify-content: flex-start;
        text-align: left; }
      .history-stat-avg { justify-content: center;
        text-align: center; }
      .history-stat-max { justify-content: flex-end;
        text-align: right; }
      .spectrum-bars { padding-bottom: 8px; }
      .spectrum-bar-row { display: flex; align-items: center;
        gap: 10px; padding: 3px 8px; }
      .spectrum-bar-label { flex: 0 0 3.2rem; font-weight: 750; }
      .spectrum-bar-track { flex: 1 1 auto; height: 12px;
        border-radius: 999px; overflow: hidden;
        background: rgba(127,127,127,.25); }
      .spectrum-bar-fill { display: block; height: 100%;
        border-radius: inherit; }
      .spectrum-bar-value { flex: 0 0 4.5rem; text-align: right;
        font-weight: 750; }
      svg { width: 100%; max-width: 100%; height: auto; display: block; }
      svg .grid { stroke: rgba(127,127,127,.35); stroke-width: 1; }
      svg .tick { fill: #c3cad6; font-size: 13px; }
      .slide { margin-top: 10px; }
      .bar-gauge-seg.heating-zone { background: #43a047; }
      .heater-gauge { flex-basis: 100%; }
      .slide-row { display: flex; justify-content: space-between; gap: 12px;
        font-weight: 700; margin-bottom: 8px; }
      .bar { height: 14px; border-radius: 999px; overflow: hidden;
        background: var(--seneye-line); }
      .bar > div { height: 100%; border-radius: inherit; transition: width .4s; }
      .bar .good { background: #43a047; } .bar .warn { background: #f4b400; }
      .bar .bad { background: #db4437; }
      .problems { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 16px; }
      .buttons { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 18px;
        align-items: center; }
      .action { appearance: none; cursor: pointer; color: inherit;
        border: 1px solid var(--accent); background: transparent;
        border-radius: 999px; padding: 9px 16px; font-weight: 750;
        font-size: .92rem; }
      .action.big { min-height: 48px; padding: 12px 20px; }
      .action.active { background: var(--accent);
        color: var(--seneye-on-accent); }
      .activate { display: inline-flex; gap: 8px; flex-wrap: wrap; }
      .activate input { min-height: 48px; box-sizing: border-box;
        border-radius: 999px; padding: 10px 16px; font-size: 1rem;
        border: 1px solid var(--seneye-line-strong);
        background: transparent; color: inherit; width: 150px; }
      footer { margin-top: 14px; font-size: .82rem; opacity: .65; }
      .card.kind-compact { padding: 12px 16px; }
      .card.kind-compact h2 { font-size: 1.1rem; }
      .strip { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
      .strip-item { appearance: none; cursor: pointer; color: inherit;
        border: 1px solid var(--seneye-line);
        background: rgba(127,127,127,.08); border-radius: 12px;
        padding: 8px 14px; min-height: 48px; display: flex;
        flex-direction: column; align-items: center; gap: 1px; }
      .strip-item.good { border-color: rgba(102,187,106,.65); }
      .strip-item.unknown { border-color: rgba(158,158,158,.7); }
      .strip-item.warn { border-color: rgba(251,140,0,.85);
        background: rgba(251,140,0,.12); }
      .strip-item.bad { border-color: rgba(239,83,80,.8);
        background: rgba(219,68,55,.13); }
      .strip-item.selected { outline: 3px solid var(--accent); }
      .strip-item.unavailable { opacity: .6; }
      .strip-item.unavailable .strip-value { font-size: .85rem; }
      .strip-title { font-size: .72rem; font-weight: 700; opacity: .72;
        text-transform: uppercase; letter-spacing: .06em; }
      .strip-value { font-size: 1.15rem; font-weight: 800; }
      .strip-value small { font-size: .82rem; opacity: .72; margin-left: 2px;
        vertical-align: baseline; line-height: 1; }
      .chips { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 14px; }
      .chip { appearance: none; cursor: pointer; color: inherit;
        border: 1px solid var(--seneye-line-strong); background: transparent;
        border-radius: 999px; padding: 9px 15px; min-height: 44px;
        font-weight: 700; font-size: .9rem; }
      .chip.active { background: var(--accent); border-color: var(--accent);
        color: var(--seneye-on-accent); }
      .graph-now { display: flex; flex-direction: column;
        justify-content: center; min-height: 4.4rem;
        margin-top: 10px; overflow-wrap: anywhere; }
      .graph-now-title { font-size: 1.05rem; font-weight: 750;
        line-height: 1.3; opacity: .85; }
      .graph-now-value { font-size: 1.6rem; font-weight: 800;
        line-height: 1.25; }
      .graph-now-value.good { color: #66bb6a; }
      .card.light .graph-now-value.good { color: #2e7d32; }
      .graph-now-value.warn { color: #fb8c00; }
      .card.light .graph-now-value.warn { color: #e65100; }
      .graph-now-value.bad { color: #ef5350; }
      .card.light .graph-now-value.bad { color: #c62828; }
      .graph-now-value.below { color: #42a5f5; }
      .card.light .graph-now-value.below { color: #1565c0; }
      .graph-now-value.unknown { color: inherit; }
      .rgb-value[data-rgb-value="red"] { color: #ef5350; }
      .rgb-value[data-rgb-value="green"] { color: #66bb6a; }
      .rgb-value[data-rgb-value="blue"] { color: #42a5f5; }
      .card.light .rgb-value[data-rgb-value="red"] {
        color: #c62828; }
      .card.light .rgb-value[data-rgb-value="green"] {
        color: #2e7d32; }
      .card.light .rgb-value[data-rgb-value="blue"] {
        color: #1565c0; }
      .graph-now small { font-size: 1rem; opacity: .72; margin-left: 3px;
        vertical-align: baseline; line-height: 1; }
      .tile.dial { position: relative; border: none;
        background: transparent; box-shadow: none;
        min-height: 128px; padding: 6px; }
      .grid.small .tile.dial { min-height: 96px; }
      .grid.large .tile.dial { min-height: 160px; }
      .tile.dial svg { width: 104px; height: 104px;
        max-width: 100%; margin: 0 auto; }
      .grid.small .tile.dial svg { width: 78px; height: 78px; }
      .grid.large .tile.dial svg { width: 132px; height: 132px; }
      .dial-track { fill: none; stroke: var(--seneye-line);
        stroke-width: 9; stroke-linecap: round; }
      .dial-value { fill: none; stroke: var(--accent);
        stroke-width: 9; stroke-linecap: round;
        transition: stroke-dasharray .4s; }
      .dial.good .dial-value { stroke: #43a047; }
      .dial.warn .dial-value { stroke: #fb8c00; }
      .dial.bad .dial-value { stroke: #e53935; }
      .dial.unknown .dial-value { stroke: #9e9e9e;
        stroke-dasharray: 6 6; }
      .dial-band { fill: none; stroke-width: 9; }
      .dial-band.good { stroke: #43a047; }
      .dial-band.warn { stroke: #f4b400; }
      .dial-band.bad { stroke: #db4437; }
      .dial-band.low { stroke: #1e90ff; }
      .bar-gauge { margin: 10px 2px 4px; }
      .bar-gauge-track { position: relative; display: block; height: 12px; border-radius: 6px; background: rgba(127,127,127,.25); overflow: visible; }
      .bar-gauge-seg { position: absolute; top: 0; height: 100%; }
      .bar-gauge-seg.good { background: #43a047; }
      .bar-gauge-seg.warn { background: #f4b400; }
      .bar-gauge-seg.bad { background: #db4437; }
      .bar-gauge-seg.low { background: #1e90ff; }
      .bar-gauge-needle { position: absolute; top: -3px; width: 4px; height: 18px; margin-left: -2px; border-radius: 2px; background: var(--seneye-text, #fff); box-shadow: 0 0 0 1px rgba(0,0,0,.55); }
      .dial-needle { fill: var(--seneye-text, #fff);
        stroke: rgba(0,0,0,.55); stroke-width: 1.5; }
      .dial-trend { position: absolute; font-weight: 800;
        pointer-events: none; line-height: 1; }
      /* Rings reserve a strip under the circle for the
         larger trend arrow (v0.5.47): every ring keeps the
         same height/alignment whether or not its sensor
         reports a trend, and the arrow sits centred under
         the ring, clear of the unit/name in the middle. */
      .tile.dial.rings { box-sizing: border-box;
        min-height: 148px; padding-bottom: 34px; }
      .grid.small .tile.dial.rings { min-height: 118px;
        padding-bottom: 28px; }
      .grid.large .tile.dial.rings { min-height: 182px;
        padding-bottom: 38px; }
      .tile.dial.rings .dial-centre { bottom: 28px; }
      .grid.small .tile.dial.rings .dial-centre {
        bottom: 22px; }
      .grid.large .tile.dial.rings .dial-centre {
        bottom: 32px; }
      .dial-trend.ring { left: 50%; bottom: 2px;
        transform: translateX(-50%); font-size: 1.9rem; }
      .grid.small .dial-trend.ring { font-size: 1.55rem; }
      .grid.large .dial-trend.ring { font-size: 2.1rem; }
      .dial-trend.gauge { left: 50%; bottom: 0;
        transform: translateX(-50%); font-size: 1.7rem; }
      .dial-unit { font-size: .8rem; font-weight: 650;
        opacity: .78; line-height: 1; }
      .dial-centre { position: absolute; inset: 0; display: flex;
        flex-direction: column; align-items: center;
        justify-content: center; gap: 2px; padding: 18px 10px;
        text-align: center; pointer-events: none; }
      .tile.dial .tile-value { font-size: 1.25rem; }
      .grid.small .tile.dial .tile-value { font-size: 1rem; }
      .grid.large .tile.dial .tile-value { font-size: 1.55rem; }
      .tile.dial .tile-title { font-size: .74rem; }
      /* Narrow cards (4-column sections cast to a Nest
         Hub, reporter 2027-01-02): top padding and
         overall padding halved so the graph scales
         instead of drowning in chrome. */
      @container (max-width: 480px) {
        .card { padding: 9px; }
        .card.compact, .card.kind-compact {
          padding: 6px 8px; }
        .history { padding: 7px; margin-top: 8px;
          min-height: 0; }
        .graph-now { margin-top: 5px; min-height: 0; }
        .chips { margin-top: 7px; gap: 4px; }
        .chip { padding: 5px 8px; min-height: 32px; }
        .action { padding: 5px 8px; }
        .grid { gap: 6px; margin-top: 8px; }
        .tile { padding: 8px 6px; }
        .history-stats { margin: 4px 0 0; }
      }
    </style>
    <div class="card ${esc(theme)} ${esc(layout)} kind-${esc(kind)}${config.hide_top_border === true ? " no-top-border" : ""}${config.accent === "theme" ? " accent-theme" : ""}">
      ${config.hide_header === true ? ""
      : photo ? `<div class="photo"><header>
          <h2>${preset.icon} ${esc(name)}</h2>
          ${this._presetKey() ? `<span class="preset">${esc(this._t(this._presetKey()))}</span>` : ""}
          ${statusPill}
        </header></div>`
      : `<header>
          <h2>${preset.icon} ${esc(name)}</h2>
          ${this._presetKey() ? `<span class="preset">${esc(this._t(this._presetKey()))}</span>` : ""}
          ${statusPill}
        </header>`}
      ${!Object.entries(this._entities())
          .some(([key, value]) => value && this._supported(key))
        ? `<div class="empty-note">No Seneye entities picked yet —
        edit this card and pick your Seneye device.</div>` : ""}
      ${alerts.length ? `<div class="alert ${alertInfo.alertKinds?.every((k) => k === "low") ? "low" : alertInfo.alertKinds?.every((k) => k === "high") ? "high" : "mixed"}" role="alert">⚠️ ${esc(this._t("out_of_range"))}<br>
        ${alerts.map(esc).join("<br>")}</div>` : ""}
      ${alertUnknown.length ? `<div class="alert unknown" role="note">? User limits not checked<br>
        ${alertUnknown.map(esc).join("<br>")}</div>` : ""}
      ${pickedTiles ? `<div class="grid ${esc(tileSize)}">${pickedTiles}</div>` : ""}
      ${waterTiles ? `<div class="grid ${esc(tileSize)}">${waterTiles}</div>` : ""}
      ${lightTiles ? `${kind === "full" && this._supported("light") ? `<div class="section">${esc(this._t("light"))}</div>` : ""}
        <div class="grid ${esc(tileSize)}">${lightTiles}</div>` : ""}
      ${genericTiles ? `<div class="grid ${esc(tileSize)}">${genericTiles}</div>` : ""}
      ${strip ? `<div class="strip">${strip}</div>` : ""}
      ${this._heaterRow()}
      ${kind === "graph" ? `${config.hide_chip_row === true ? "" : `<div class="chips">${graphChips}</div>`}${graphNow}` : ""}
      ${kind === "graph" && !graphKey
        ? ""
        : kind === "graph" && this._historyKey !== graphKey
        ? `<div class="history"><p>${esc(this._t("loading"))}</p></div>`
        : this._historyPanel()}
      ${spectrumCurve ? `<div class="spectrum-graphs">${spectrumCurve}</div>` : ""}
      ${slideSection}
      ${problemPills}
      ${this._buttons()}
      ${lastFooter}
      ${this._graphInfoModal()}
    </div>`;

    // Tap a tile (or strip item): its 24h graph opens in-card.
    this.shadowRoot.querySelectorAll(".tile, .strip-item")
      .forEach((tile) => {
      if (tile.dataset.key === this._historyKey) {
        tile.classList.add("selected");
      }
      tile.addEventListener("click", () =>
        this._toggleHistory(tile.dataset.key));
    });
    this.shadowRoot.querySelectorAll("[data-graph-reading]")
      .forEach((chip) => chip.addEventListener("click", () => {
        this._graphPick = chip.dataset.graphReading;
        this._loadHistory(this._graphPick);
      }));
    const close = this.shadowRoot.querySelector("[data-close-history]");
    if (close) close.addEventListener("click", () => {
      this._historyKey = null;
      this._history = null;
      this._render();
    });
    const fitToggle = this.shadowRoot
      .querySelector("[data-graph-fit]");
    if (fitToggle) fitToggle.addEventListener("click", () => {
      this._graphFit = !this._graphFitLimits();
      this._render();
    });
    this.shadowRoot.querySelectorAll("[data-history-hours]")
      .forEach((btn) => btn.addEventListener("click", () => {
        this._historyHours = Number(btn.dataset.historyHours);
        if (this._historyKey) this._loadHistory(this._historyKey);
      }));
    this.shadowRoot.querySelectorAll("[data-more-info]")
      .forEach((more) => more.addEventListener("click", () => {
        this.dispatchEvent(new CustomEvent("hass-more-info", {
          bubbles: true, composed: true,
          detail: { entityId: more.dataset.moreInfo },
        }));
      }));
    // Graph info modal: tap i on any graph (tablet
    // friendly), close button / backdrop / Escape.
    this.shadowRoot.querySelectorAll("[data-graph-info]")
      .forEach((btn) => btn.addEventListener("click", (e) => {
        e.stopPropagation();
        this._graphInfoKey = btn.dataset.graphInfo;
        this._render();
        this.shadowRoot.querySelector(".graph-info-modal")
          ?.focus?.();
      }));
    const closeInfo = () => {
      this._graphInfoKey = null;
      this._render();
    };
    this.shadowRoot.querySelectorAll("[data-graph-info-close]")
      .forEach((btn) => btn.addEventListener("click", closeInfo));
    const backdrop = this.shadowRoot
      .querySelector("[data-graph-info-backdrop]");
    if (backdrop) {
      backdrop.addEventListener("click", (e) => {
        if (e.target === backdrop) closeInfo();
      });
      backdrop.addEventListener("keydown", (e) => {
        if (e.key === "Escape") closeInfo();
      });
    }
    // Photo header background, set from JavaScript only:
    // the URL is never built into HTML or the stylesheet.
    const photoEl = this.shadowRoot.querySelector(".photo");
    if (photoEl && photo) {
      photoEl.style.backgroundImage =
        "linear-gradient(transparent 30%, rgba(0,0,0,.72)), " +
        `url(${JSON.stringify(photo)})`;
    }
    this._bindHistoryHover();
    this.shadowRoot.querySelectorAll("[data-heater-mode]")
      .forEach((btn) => btn.addEventListener("click", () =>
        this._heaterSetMode(btn.dataset.heaterMode)));
    this.shadowRoot
      .querySelectorAll("[data-heater-target-step]")
      .forEach((btn) => btn.addEventListener("click", () =>
        this._heaterStepTarget(
          Number(btn.dataset.heaterTargetStep))));
    this.shadowRoot.querySelectorAll("[data-heater-switch]")
      .forEach((btn) => btn.addEventListener("click", () =>
        this._heaterSetSwitch(btn.dataset.heaterSwitch)));
    this.shadowRoot
      .querySelectorAll("[data-heater-piece-target-step]")
      .forEach((btn) => btn.addEventListener("click", () =>
        this._heaterStepPieceTarget(
          Number(btn.dataset.heaterPieceTargetStep))));
    this.shadowRoot
      .querySelectorAll("[data-heater-confirm-off]")
      .forEach((btn) => btn.addEventListener("click", () =>
        this._heaterConfirmOffAction()));
    this.shadowRoot
      .querySelectorAll("[data-heater-cancel-off]")
      .forEach((btn) => btn.addEventListener("click", () =>
        this._heaterCancelOff()));
    // Known state: one toggle button. Unknown state: the
    // on/off pair carries its desired state, so the call
    // is turn_on/turn_off, never a blind toggle.
    this.shadowRoot.querySelectorAll("[data-maintenance]")
      .forEach((maintenanceBtn) =>
        maintenanceBtn.addEventListener("click", () => {
          const entityId = this._entities().maintenance_switch;
          if (!entityId || !this._hass ||
              maintenanceBtn.disabled) return;
          const desired = maintenanceBtn.dataset.maintenance;
          const service = desired === "on" ? "turn_on"
            : desired === "off" ? "turn_off" : "toggle";
          this._callService("switch", service,
            { entity_id: entityId }, this._t("maintenance"));
        }));
    const codeInput = this.shadowRoot.querySelector("#slide-code");
    if (codeInput) {
      codeInput.addEventListener("input", () => {
        this._slideCode = codeInput.value;
      });
      if (this._slideCodeFocus) {
        codeInput.focus?.();
        const [start, end] = this._slideCodeSelection || [];
        if (start != null) {
          try { codeInput.setSelectionRange?.(start, end); }
          catch { /* selection restore is best-effort */ }
        }
      }
    }
    const activateBtn = this.shadowRoot.querySelector("[data-activate]");
    if (activateBtn) activateBtn.addEventListener("click", async () => {
      const code = this.shadowRoot.querySelector("#slide-code")?.value.trim();
      const entityId = this._entities().activate_slide;
      if (!code || !entityId || !this._hass ||
          activateBtn.disabled) return;
      if (!window.confirm(
        "Activate this slide? This uses the code on the packet."
      )) return;
      const ok = await this._callService("text", "set_value", {
        entity_id: entityId, value: code,
      }, this._t("activate_slide"));
      if (ok) {
        // Only a successful activate clears the typed code;
        // a failure keeps it beside the visible error.
        this._slideCode = "";
        this._clearSlideCode = true;
        this._render();
        this._clearSlideCode = false;
      }
    });
    const feedBtn = this.shadowRoot.querySelector("[data-feed]");
    if (feedBtn) feedBtn.addEventListener("click", () => {
      const entityId = this._config.feed_entity;
      if (!entityId || !this._hass || feedBtn.disabled) return;
      const domain = String(entityId).split(".")[0];
      const service = FEED_SERVICES[domain];
      if (!service) return;  // disabled with reason in render
      this._callService(domain, service, { entity_id: entityId },
        this._config.feed_label || this._t("feed"));
    });
    if (kind === "graph" && graphKey &&
        this._historyKey !== graphKey && this._hass?.callApi) {
      // Load the default/picked reading straight away on
      // open — no tap, no microtask that can be lost when
      // the dashboard view is still settling. Last, after
      // listeners, so its re-render cannot double-attach.
      this._loadHistory(graphKey);
    }
  }
}

class SeneyeCardEditor extends HTMLElement {
  kind = "full";

  setConfig(config) {
    this._config = seneyeNormalizeConfig(config);
    this._modelCache = null;
    this._editorSignature = null;
    if (!this._maybeAutofill()) this._render();
  }

  _clearedEntities() {
    return new Set(Array.isArray(this._config?.cleared_entities)
      ? this._config.cleared_entities : []);
  }

  // Tank model from the picked device, the entities' device,
  // or the strategy dashboard's model key. Unknown until a
  // device is known.
  _modelInfo() {
    if (this._modelCache) return this._modelCache;
    const deviceId = this._config?.device_id ||
      seneyeAnchorDeviceId(this._hass, this._config?.entities);
    let model = null;
    // Reported from actual reported state/attributes only:
    // a config key or a standard hidden entity existing is
    // not a report (Home/Pond Lux/Kelvin sit unavailable
    // until Seneye actually sends them).
    const configEntities = this._config?.entities || {};
    const reported = seneyeReportedFromStates(
      this._hass, Object.values(configEntities));
    for (const [key, entityId] of Object.entries(
        configEntities)) {
      if (entityId && seneyeStateReported(
          this._hass?.states?.[entityId])) {
        reported.add(key);
      }
    }
    if (deviceId) {
      const device = seneyeDevices(this._hass)
        .find((d) => d.id === deviceId);
      model = device?.model || null;
      for (const key of seneyeReportedFromStates(
          this._hass, device?.entityIds)) {
        reported.add(key);
      }
      for (const [key, entityId] of Object.entries(
          seneyeEntitiesForDevice(this._hass, deviceId))) {
        if (seneyeStateReported(
            this._hass?.states?.[entityId])) {
          reported.add(key);
        }
      }
    }
    if (!model) model = seneyeModelKey(this._config?.model);
    this._modelCache = { model, reported };
    return this._modelCache;
  }

  _model() {
    return this._modelInfo().model;
  }

  _reportedKeys() {
    return this._modelInfo().reported;
  }

  _supported(key) {
    return seneyeSupportedKey(
      this._model(), key, this._reportedKeys());
  }

  // Editor labels use the card translations where they
  // exist (reading names, presets, hide ticks, Parameter,
  // HA-theme accent); labels with no translation stay
  // English rather than inventing one.
  _language() {
    const picked = typeof this._config?.language === "string"
      ? this._config.language.trim().toLowerCase().split("-")[0]
      : this._config?.language;
    if (picked && picked !== "auto" && I18N[picked]) {
      return picked;
    }
    if (picked !== "auto") return "en";
    const ha = this._hass?.language ||
      this._hass?.locale?.language || "en";
    const base = String(ha).toLowerCase().split("-")[0];
    return I18N[base] ? base : "en";
  }

  _t(key) {
    return I18N[this._language()]?.[key] || I18N.en[key] || key;
  }

  _title(key) {
    if (key === "rgb") return "RAW RGB";
    if (key === "raw") return "RAW Spectrum";
    return this._t(key) !== key ? this._t(key)
      : (TITLES[key] || seneyeGenericTitle(key));
  }

  // Graph-card chips the editor offers a show/hide tick
  // for: every applicable reading for this model, RGB/RAW
  // while they can render, generic readings, and any
  // already-hidden key (so it can always be unhidden).
  _graphChipEditorKeys() {
    const hidden = seneyeNormalizeHiddenReadings(
      this._config?.hidden_readings);
    const keys = [...ALL_READINGS.map(([key]) => key)
      .filter((key) => this._supported(key)),
      ...(this._spectrumRenderable()
        ? ["rgb", "raw"] : []),
      ...seneyeGenericKeys(this._config?.entities),
      ...hidden];
    return [...new Set(keys)];
  }

  // Whether RAW/RGB can actually render on this card:
  // spectrum entities picked and the spectrum tick on.
  _spectrumRenderable() {
    if (this._config?.show_spectrum === false) return false;
    const entities = this._config?.entities || {};
    return ["light_", "lux_light_"].some((prefix) =>
      ["red", "green", "blue"].some(
        (channel) => entities[`${prefix}${channel}`]));
  }

  // Fill missing entity fields from one Seneye device and
  // save them into the config, so the card shows readings
  // without YAML. Retried on every hass update until the
  // fields are filled or cleared: an editor opened before
  // HA finished loading (empty states/registries) or before
  // a late entity appeared must still pick it up, never
  // latch "done" on an empty first look. With several tanks
  // and nothing picked, nothing fills — the device picker
  // decides, tanks never mix. Pickers the user cleared on
  // purpose are remembered in config.cleared_entities, so
  // they stay empty in the UI and across editor reopens —
  // auto-fill never refills them.
  _maybeAutofill() {
    if (!this._config || !this._hass) {
      return false;
    }
    // A generated-dashboard card is complete by
    // construction: entities/readings it omits were left
    // out on purpose (unticked in Configure). Opening it
    // in the editor must not auto-fill them back or dirty
    // the config; the marker is dropped on the user's
    // first real change, after which the card is theirs.
    if (this._config.seneye_generated) return false;
    const relevant = new Set(this._entityFields().map(([k]) => k));
    const cleared = this._clearedEntities();
    // Sections the user switched off, and readings they
    // unticked, stay off: auto-fill never resurrects an
    // entity for a hidden section or an unticked reading.
    const excluded = new Set();
    if (this._config.show_spectrum === false) {
      for (const key of ["light_red", "light_green",
          "light_blue", "lux_light_red", "lux_light_green",
          "lux_light_blue"]) excluded.add(key);
    }
    if (this._config.show_status === false) {
      for (const key of [...groupKeys("status")]) {
        excluded.add(key);
      }
    }
    if (this._config.show_buttons === false ||
        this._config.hide_buttons === true) {
      for (const key of groupKeys("buttons")) {
        excluded.add(key);
      }
    }
    if (Array.isArray(this._config.readings)) {
      const ticked = new Set(this._config.readings);
      for (const [key] of ALL_READINGS) {
        if (!ticked.has(key)) excluded.add(key);
      }
      if (!ticked.has("pur")) excluded.add("pur");
    }
    // A stored pick whose entity no longer exists in HA
    // (renamed entity_id: gone from states and the
    // registry) is dead and re-fills from the tank; a
    // pick that still exists — even unavailable — is the
    // user's and is never replaced.
    const dead = (entityId) => !!entityId &&
      !this._hass.states?.[entityId] &&
      !this._hass.entities?.[entityId];
    const missing = [...relevant].filter((key) =>
      !cleared.has(key) && !excluded.has(key) &&
      (!this._config.entities?.[key] ||
        dead(this._config.entities[key])));
    if (!missing.length) return false;
    const discovered = seneyeDiscoverEntities(
      this._hass, this._config.entities, this._config.device_id);
    const fill = Object.fromEntries(Object.entries(discovered)
      .filter(([key]) => relevant.has(key) && !cleared.has(key) &&
        !excluded.has(key) &&
        (!this._config.entities?.[key] ||
          dead(this._config.entities[key]))));
    if (!Object.keys(fill).length) return false;
    // Auto-fill on open only adds/repairs entities: it
    // must not prune a saved reading/option pick, strip
    // default-valued keys, or otherwise rewrite the
    // config as a side effect of opening the editor.
    // Pruning happens on the user's next explicit change.
    this._autofillSave = true;
    try {
      this._changed({
        entities: { ...(this._config.entities || {}), ...fill },
      });
    } finally {
      this._autofillSave = false;
    }
    return true;
  }

  // What the editor structure depends on: the Seneye device
  // list, the model-filtered entity fields, whether
  // ha-entity-picker has loaded, and (fallback selects only)
  // which entities exist to pick from. A hass update that
  // changes any of these re-renders, so a late device/entity
  // is never stuck behind a stale "no device" editor; a
  // plain state-value update does not rebuild the editor
  // under the user's typing.
  _structureSignature() {
    const pickerReady = typeof customElements !== "undefined" &&
      !!customElements.get("ha-entity-picker");
    const devices = seneyeDevices(this._hass)
      .map((d) => `${d.id}:${d.label}:${d.model || ""}`).join(",");
    const fields = this._config
      ? this._entityFields().map(([key]) => key).join(",") : "";
    const fallbackIds = pickerReady ? ""
      : Object.keys(this._hass?.states || {}).sort().join(",");
    return `${pickerReady}|${devices}|${fields}|${fallbackIds}`;
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    this._modelCache = null;
    if (!this._config) return;
    if (this._maybeAutofill()) {
      // _changed rendered with the filled entity map.
      return;
    }
    const signature = this._structureSignature();
    if (first || !this.shadowRoot?.innerHTML ||
        signature !== this._editorSignature) {
      this._render();
    } else if (this.shadowRoot) {
      // Keep pickers live without rebuilding the editor.
      this.shadowRoot.querySelectorAll("ha-entity-picker")
        .forEach((picker) => { picker.hass = hass; });
    }
  }

  _entityFields() {
    const keys = EDITOR_ENTITY_KEYS[this.kind] ||
      EDITOR_ENTITY_KEYS.full;
    const model = this._model();
    // Generic readings already in the config get a picker
    // too, so they are never pruned or uneditable.
    const genericKeys = seneyeGenericKeys(
      this._config?.entities);
    // PUR gets a picker (and auto-fill) on tanks that can
    // report it, even before it is in the config: it is a
    // generic reading with no field of its own above.
    if (["full", "readings", "compact", "graph"]
        .includes(this.kind) &&
        !genericKeys.includes("pur") &&
        this._supported("pur")) {
      genericKeys.push("pur");
    }
    const genericFields = ["full", "readings", "compact",
      "graph"].includes(this.kind)
      ? genericKeys.map((key) =>
          [key, key === "pur" ? "PUR entity"
            : `${seneyeGenericTitle(key)} entity`,
           ["sensor"], [key]])
      : [];
    return [...keys.map((key) => ENTITY_FIELD_BY_KEY[key]),
      ...genericFields]
      .filter(([key]) => this._supported(key))
      // Known Reef: the duplicate Lux spectrum sensors do
      // not exist (v0.5.19), so their pickers are dead
      // clutter — hide them. The config keys stay accepted
      // (a saved lux_light_* pick is never pruned or
      // errored, and still draws as the spectrum fallback),
      // and unknown-model / Lux-only tanks keep the pickers.
      .filter(([key]) => !(model === "reef" &&
        key.startsWith("lux_light_")))
      .map((field) => {
        // Home/Pond spectrum entities are the Lux spectrum;
        // never label them PAR on a tank with no PAR.
        if ((model === "home" || model === "pond") &&
            field[0].startsWith("light_")) {
          return [field[0],
            field[1].replace("RAW Spectrum", "RAW Spectrum (Lux)"),
            field[2], field[3]];
        }
        return field;
      });
  }

  _entityValue(key) {
    // The picker shows the saved config, exactly. A
    // discovered-but-unsaved entity is never displayed as
    // if picked: auto-fill saves what it finds (and retries
    // until it can), so saved and shown always agree.
    // Cleared pickers are empty in the config, so they show
    // empty here too.
    return this._config?.entities?.[key] || "";
  }

  _entityChanged(key, entityId) {
    const entities = { ...(this._config.entities || {}) };
    const cleared = this._clearedEntities();
    if (entityId) {
      entities[key] = entityId;
      cleared.delete(key);
    } else {
      delete entities[key];
      cleared.add(key);
    }
    this._changed({
      entities, cleared_entities: [...cleared],
    });
  }

  _deviceChanged(deviceId) {
    if (!deviceId) {
      this._changed({ device_id: undefined });
      return;
    }
    // Switching tank replaces the whole entity map and the
    // tank name — nothing from the old tank (entities,
    // cleared picks, name) leaks into the new one. The
    // heater, feed and photo picks belong to the old tank
    // too: they are cleared, never carried across, so the
    // new tank's card can never operate the old tank's
    // heater or feeder.
    const device = seneyeDevices(this._hass)
      .find((d) => d.id === deviceId);
    this._changed({
      device_id: deviceId,
      model: device?.model || undefined,
      name: device?.name || this._config.name,
      entities: seneyeEntitiesForDevice(this._hass, deviceId),
      cleared_entities: [],
      heater_entity: "",
      heater_switch_entity: "",
      heater_probe_entity: "",
      heater_target_entity: "",
      heater_target_high_entity: "",
      heater_alarm_entity: "",
      heater_heating_entity: "",
      heater_alarm_low_entity: "",
      heater_alarm_high_entity: "",
      feed_entity: "",
      photo: "",
    });
  }

  _changed(patch) {
    this._config = { ...this._config, ...patch };
    this._modelCache = null;
    // The generated-card marker survives opening and
    // auto-fill; the user's first real change makes the
    // card theirs and drops it.
    if (!this._autofillSave) {
      delete this._config.seneye_generated;
    }
    // A stale demo flag from an older version never lingers
    // in the saved config, and metrics this model does not
    // have (Light on Reef, PAR on Home/Pond) are dropped
    // from entities/readings instead of lingering invisibly.
    delete this._config.demo;
    if (this._model() && !this._autofillSave) {
      const reported = this._reportedKeys();
      if (this._config.entities) {
        this._config.entities = Object.fromEntries(
          Object.entries(this._config.entities).filter(([key]) =>
            seneyeSupportedKey(this._model(), key, reported)));
      }
      if (Array.isArray(this._config.readings)) {
        // readings: [] is a real pick (no tiles), honoured
        // even when model pruning empties the list — never
        // deleted back into "all readings on".
        this._config.readings = this._config.readings.filter(
          (key) => seneyeSupportedKey(
            this._model(), key, reported));
      }
      if (this._config.reading &&
          !seneyeSupportedKey(
            this._model(), this._config.reading, reported)) {
        delete this._config.reading;
      }
    }
    if (!seneyeModelKey(this._config.model)) {
      delete this._config.model;
    }
    // Editor fields are exactly what this kind renders:
    // entities/options for other kinds are pruned on save
    // instead of lingering invisibly (compact maintenance/
    // feed picks, a status-card alert toggle, ...).
    const kind = this.kind || "full";
    if (!this._autofillSave) {
    const relevantKeys = new Set([
      ...(EDITOR_ENTITY_KEYS[kind] || []).filter((key) =>
        this._supported(key)),
      ...seneyeGenericKeys(this._config.entities)
        .filter((key) => this._supported(key)),
    ]);
    if (this._config.entities) {
      this._config.entities = Object.fromEntries(
        Object.entries(this._config.entities)
          .filter(([key]) => relevantKeys.has(key)));
    }
    const kindOptions = {
      photo: ["full", "readings", "light", "status",
        "compact", "graph"],
      layout: ["full"],
      tile_size: ["full", "readings", "light"],
      look: ["full", "readings", "light", "status"],
      readings: ["full", "readings", "light", "compact"],
      reading: ["graph"],
      hidden_readings: ["graph"],
      hide_chip_row: ["graph"],
      feed_entity: ["full", "status"],
      feed_label: ["full", "status"],
      heater_entity: ["full", "readings", "compact"],
      heater_switch_entity: ["full", "readings", "compact"],
      heater_probe_entity: ["full", "readings", "compact"],
      heater_target_entity: ["full", "readings", "compact"],
      heater_target_high_entity: ["full", "readings", "compact"],
      heater_alarm_entity: ["full", "readings", "compact"],
      heater_heating_entity: ["full", "readings", "compact"],
      heater_alarm_low_entity: ["full", "readings", "compact"],
      heater_alarm_high_entity: ["full", "readings", "compact"],
      show_buttons: ["full", "status"],
      hide_buttons: ["full", "status"],
      hide_header: ["full", "readings", "light", "status",
        "compact", "graph"],
      hide_top_border: ["full", "readings", "light",
        "status", "compact", "graph"],
      show_alert: ["full", "readings", "compact"],
      show_range_lines: ["full", "readings", "light",
        "compact", "graph"],
      show_stats: ["full", "readings", "light",
        "compact", "graph"],
      graph_fit_limits: ["full", "readings", "light",
        "compact", "graph"],
      graph_style: ["full", "readings", "light",
        "compact", "graph"],
      show_bar_gauge: ["full", "readings", "light",
        "compact", "graph"],
      hide_stats_unit: ["full", "readings", "light",
        "compact", "graph"],
      graph_span_hours: ["full", "readings", "light",
        "compact", "graph"],
      hidden_graph_buttons: ["full", "readings", "light",
        "compact", "graph"],
      show_spectrum: ["full", "light", "graph"],
      show_status: ["full", "status", "compact"],
    };
    for (const [key, kinds] of Object.entries(kindOptions)) {
      if (!kinds.includes(kind)) delete this._config[key];
    }
    }
    // Clean defaults: drop keys back at their default so the
    // saved config stays small. Auto-fill on open skips
    // this (and the empty-key cleanup below): opening the
    // editor must not rewrite a saved config beyond the
    // entities it filled.
    if (!this._autofillSave) {
    const defaults = {
      tile_size: "medium", look: "tiles", theme: "auto", preset: "none",
      layout: "full", show_alert: true, show_buttons: true,
      hide_header: false, hide_top_border: false,
      hide_buttons: false, hide_chip_row: false,
      show_range_lines: true, show_stats: false,
      graph_fit_limits: false, graph_style: "raw",
      show_bar_gauge: false, hide_stats_unit: false,
      graph_span_hours: 24,
      show_spectrum: true, show_status: true,
      language: "en", reading: "temperature",
    };
    for (const [key, value] of Object.entries(defaults)) {
      if (this._config[key] === value) delete this._config[key];
    }
    for (const key of ["name", "photo", "accent", "feed_entity",
      "feed_label", "heater_entity",
      ...HEATER_PIECE_FIELDS.map(([key]) => key),
      "device_id"]) {
      if (!this._config[key]) delete this._config[key];
    }
    if (Array.isArray(this._config.hidden_graph_buttons)) {
      this._config.hidden_graph_buttons =
        seneyeNormalizeHiddenGraphButtons(
          this._config.hidden_graph_buttons);
      if (!this._config.hidden_graph_buttons.length) {
        delete this._config.hidden_graph_buttons;
      }
    } else if (this._config.hidden_graph_buttons !==
        undefined) {
      delete this._config.hidden_graph_buttons;
    }
    if (Array.isArray(this._config.hidden_readings)) {
      this._config.hidden_readings =
        seneyeNormalizeHiddenReadings(
          this._config.hidden_readings);
      if (!this._config.hidden_readings.length) {
        delete this._config.hidden_readings;
      }
    } else if (this._config.hidden_readings !== undefined) {
      delete this._config.hidden_readings;
    }
    if (this._config.entities &&
      !Object.keys(this._config.entities).length) {
      delete this._config.entities;
    }
    if (Array.isArray(this._config.cleared_entities)) {
      this._config.cleared_entities = [
        ...new Set(this._config.cleared_entities
          .filter((key) => typeof key === "string" && key)),
      ];
      if (!this._config.cleared_entities.length) {
        delete this._config.cleared_entities;
      }
    } else if (this._config.cleared_entities !== undefined) {
      delete this._config.cleared_entities;
    }
    }
    this._modelCache = null;
    this.dispatchEvent(new CustomEvent("config-changed", {
      bubbles: true, composed: true, detail: { config: this._config },
    }));
    this._render();
  }

  _readings() {
    // Defaults match each card: readings = water tiles,
    // light = light row, compact = temp/pH/NH3/O2 strip.
    const defaults = {
      readings: WATER.map(([key]) => key),
      light: LIGHT.map(([key]) => key),
      compact: ["temperature", "ph", "nh3", "o2"],
    }[this.kind] || ALL_READINGS.map(([key]) => key);
    // Unsupported model metrics are neither ticked nor
    // offered: no Light tick for a Reef, no PAR tick for a
    // Home/Pond, lux/kelvin only when that tank reports them.
    const supported = (key) => this._supported(key);
    const generic = seneyeGenericKeys(this._config?.entities);
    const picked = (Array.isArray(this._config.readings)
      ? this._config.readings.filter((key) =>
          TITLES[key] || seneyeIsGenericKey(key))
      : [...defaults, ...generic]).filter(supported);
    const rest = [...ALL_READINGS.map(([key]) => key),
      ...generic]
      .filter((key) => supported(key) && !picked.includes(key));
    return { picked, rest };
  }

  _render() {
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    // A structure re-render (late device/entity/picker) must
    // not wipe text the user is part-way through typing.
    const preserved = {};
    for (const id of ["name", "photo", "feed_label"]) {
      const el = this.shadowRoot.querySelector?.(`#${id}`);
      if (el && typeof el.value === "string") {
        preserved[id] = {
          value: el.value,
          focused: this.shadowRoot.activeElement === el,
          selection: [el.selectionStart, el.selectionEnd],
        };
      }
    }
    this._preservedInputs = preserved;
    const c = this._config || {};
    const kind = this.kind || "full";
    const { picked, rest } = this._readings();
    const showPhoto = true;
    const showLayout = kind === "full";
    const showTileSize = ["full", "readings", "light"].includes(kind);
    const showLook = ["full", "readings", "light", "status"].includes(kind);
    const showReadings =
      ["full", "readings", "light", "compact"].includes(kind);
    const showFeed = ["full", "status"].includes(kind);
    const showHeater = ["full", "readings", "compact"]
      .includes(kind);
    // Alert strip renders on full/readings/compact only; the
    // status editor offers no dead toggle for it.
    const showAlert = ["full", "readings", "compact"]
      .includes(kind);
    const showStatus = ["full", "status", "compact"]
      .includes(kind);
    const showSpectrum = ["full", "light", "graph"].includes(kind);
    const select = (id, label, options, value) => `
      <label for="${esc(id)}">${esc(label)}</label>
      <select id="${esc(id)}">${options.map(([v, text]) =>
        `<option value="${esc(v)}" ${v === value ? "selected" : ""}>${esc(text)}</option>`
      ).join("")}</select>`;
    const devices = seneyeDevices(this._hass);
    // Several tanks and nothing anchoring this card to one:
    // auto-fill stayed empty on purpose, say so plainly.
    const needsDevicePick = devices.length > 1 &&
      !c.device_id &&
      !seneyeAnchorDeviceId(this._hass, c.entities);
    const pickerReady = typeof customElements !== "undefined" &&
      !!customElements.get("ha-entity-picker");
    // If HA has not loaded ha-entity-picker yet, a plain
    // select still gives a place to enter the device's
    // entities — never an editor with no entity field at all.
    const fallbackOptions = (key, domains) => {
      const field = this._entityFields()
        .find(([fieldKey]) => fieldKey === key);
      const suffixes = field ? field[3] : [];
      const current = this._entityValue(key);
      const ids = Object.keys(this._hass?.states || {})
        .filter((id) => domains.includes(id.split(".")[0]));
      const score = (id) => suffixes.some((suffix) =>
        id.split(".").slice(1).join(".").endsWith(`_${suffix}`))
        ? 0 : 1;
      ids.sort((a, b) => score(a) - score(b) ||
        a.localeCompare(b));
      if (current && !ids.includes(current)) ids.unshift(current);
      return `<option value="">— none —</option>` + ids.map((id) =>
        `<option value="${esc(id)}" ${id === current ? "selected" : ""}>${esc(id)}</option>`
      ).join("");
    };
    const entityField = ([key, label, domains]) => pickerReady
      ? `<ha-entity-picker data-entity-key="${esc(key)}"
          label="${esc(label)}"></ha-entity-picker>`
      : `<label for="entity-${esc(key)}">${esc(label)}</label>
        <select id="entity-${esc(key)}" data-entity-select="${esc(key)}">
          ${fallbackOptions(key, domains)}</select>`;
    const feedDomain = String(c.feed_entity || "").split(".")[0];
    const feedUnsupported = !!c.feed_entity &&
      !FEED_SERVICES[feedDomain];
    const feedField = !showFeed ? "" : pickerReady
      ? `<ha-entity-picker id="feed_entity"
          label="Feed timer / feeder shortcut entity (optional)"></ha-entity-picker>`
      : `<label for="feed_entity">Feed timer / feeder shortcut entity (optional)</label>
        <select id="feed_entity" data-feed-select>
          <option value="">— none —</option>
          ${Object.keys(this._hass?.states || {})
            .filter((id) => FEED_DOMAINS.includes(id.split(".")[0]))
            .sort().map((id) =>
              `<option value="${esc(id)}" ${id === c.feed_entity ? "selected" : ""}>${esc(id)}</option>`)
            .join("")}
          ${feedUnsupported
            ? `<option value="${esc(c.feed_entity)}" selected>${esc(c.feed_entity)} (unsupported domain)</option>`
            : ""}
        </select>`;
    const heaterDomain = String(c.heater_entity || "")
      .split(".")[0];
    const heaterUnsupported = !!c.heater_entity &&
      heaterDomain !== "climate";
    const heaterField = !showHeater ? "" : pickerReady
      ? `<ha-entity-picker id="heater_entity"
          label="Heater controller entity (optional)"></ha-entity-picker>`
      : `<label for="heater_entity">Heater controller entity (optional)</label>
        <select id="heater_entity" data-heater-select>
          <option value="">— none —</option>
          ${Object.keys(this._hass?.states || {})
            .filter((id) => id.split(".")[0] === "climate")
            .sort().map((id) =>
              `<option value="${esc(id)}" ${id === c.heater_entity ? "selected" : ""}>${esc(id)}</option>`)
            .join("")}
          ${heaterUnsupported
            ? `<option value="${esc(c.heater_entity)}" selected>${esc(c.heater_entity)} (unsupported domain)</option>`
            : ""}
        </select>`;
    // Hand-mapped heater pieces pickers, same shape as the
    // climate pick above; used only when no climate entity
    // is picked.
    const heaterPieceUnsupported = HEATER_PIECE_FIELDS
      .filter(([key, , domains]) => c[key] &&
        !domains.includes(String(c[key]).split(".")[0]));
    const heaterPieceFields = !showHeater ? ""
      : HEATER_PIECE_FIELDS.map(([key, label, domains]) =>
        pickerReady
          ? `<ha-entity-picker id="${esc(key)}"
              label="${esc(label)}"></ha-entity-picker>`
          : `<label for="${esc(key)}">${esc(label)}</label>
            <select id="${esc(key)}" data-heater-piece-select="${esc(key)}">
              <option value="">— none —</option>
              ${Object.keys(this._hass?.states || {})
                .filter((id) =>
                  domains.includes(id.split(".")[0]))
                .sort().map((id) =>
                  `<option value="${esc(id)}" ${id === c[key] ? "selected" : ""}>${esc(id)}</option>`)
                .join("")}
              ${c[key] &&
                !domains.includes(String(c[key]).split(".")[0])
                ? `<option value="${esc(c[key])}" selected>${esc(c[key])} (unsupported domain)</option>`
                : ""}
            </select>`).join("");
    const readingRow = (key, index, shown) => `
      <div class="row">
        <label class="grow"><input type="checkbox" data-reading="${esc(key)}"
          ${shown ? "checked" : ""}> ${esc(this._title(key))}</label>
        ${shown ? `<button data-move="${esc(key)}:-1" ${index === 0 ? "disabled" : ""}
            aria-label="Move up">↑</button>
          <button data-move="${esc(key)}:1"
            ${index === picked.length - 1 ? "disabled" : ""}
            aria-label="Move down">↓</button>` : ""}
      </div>`;
    this.shadowRoot.innerHTML = `
      <style>
        label { display: block; margin: 14px 0 6px; font-weight: 650; }
        input[type="text"], select { width: 100%; box-sizing: border-box;
          padding: 12px; border-radius: 10px; font-size: 1rem;
          border: 1px solid var(--ha-card-border-color,
            var(--divider-color, #444));
          background: var(--card-background-color, #1c1c1c); color: inherit; }
        input[type="color"] { width: 64px; height: 44px; border: none;
          background: none; padding: 0; }
        .row { display: flex; align-items: center; gap: 8px; }
        .row label { margin: 6px 0; }
        .grow { flex: 1; }
        .row button { min-width: 44px; min-height: 44px; border-radius: 10px;
          border: 1px solid var(--ha-card-border-color,
            var(--divider-color, #444));
          background: transparent; color: inherit; font-size: 1.05rem; }
        p { opacity: .75; line-height: 1.5; }
        ha-entity-picker { display: block; margin: 10px 0; }
        summary { margin: 14px 0 6px; font-weight: 650;
          cursor: pointer; }
      </style>
      <label for="seneye_device">Seneye device</label>
      ${devices.length ? `<select id="seneye_device"
        ${needsDevicePick
          ? 'required aria-required="true"' : ""}>
        <option value="">Pick your Seneye device…</option>
        ${c.device_id && !devices.some((d) => d.id === c.device_id)
          ? `<option value="${esc(c.device_id)}" selected>Picked device not found (${esc(c.device_id)})</option>`
          : ""}
        ${devices.map((device) =>
          `<option value="${esc(device.id)}" ${device.id === c.device_id ? "selected" : ""}>${esc(device.label)}</option>`
        ).join("")}
      </select>
      <p>Picking your device fills in its entities below.
      Switching device replaces the entity picks and tank
      name with that device's.</p>
      ${c.device_id && devices.length &&
        !devices.some((d) => d.id === c.device_id)
        ? `<p><strong>Picked Seneye device not found</strong>
        — pick your device above; the entity picks below may
        belong to a tank that is no longer in Home
        Assistant.</p>` : ""}
      ${needsDevicePick ? `<p><strong>More than
      one Seneye tank found</strong> — pick your device above.
      Nothing was filled in automatically, so tanks do not
      get mixed up.</p>` : ""}`
      : `<p>No Seneye device found yet — pick its entities
      below, or check the Seneye integration is set up.</p>`}
      <details id="seneye-entities"
        ${(this._entitiesOpen ?? !devices.length) ? "open" : ""}>
      <summary>Advanced: entity picks</summary>
      <p>Picking your Seneye device above fills these in.
      Open this only to change an entity by hand. With one
      Seneye device its entities are filled in for you; with
      several tanks, pick the device above first — entities
      are never filled in from another tank or another
      integration.</p>
      ${this._entityFields().map(entityField).join("")}
      </details>
      <label for="name">Tank name</label>
      <input id="name" type="text" value="${esc(c.name || "")}">
      ${showPhoto ? `<label for="photo">Tank photo URL (header)</label>
      <input id="photo" type="text" placeholder="https://…/tank.jpg or /local/tank.jpg"
        value="${esc(c.photo || "")}">` : ""}
      ${select("preset", "Preset", [
        ["none", "None (no preset label)"],
        ["reef", this._t("reef")],
        ["freshwater", this._t("freshwater")],
        ["pond", this._t("pond")],
      ], c.preset in PRESETS ? c.preset : "none")}
      ${select("language", "Language", [
        ["en", "English (default)"],
        ["auto", "Auto (Home Assistant language)"],
        ["es", "Español"], ["fr", "Français"],
        ["de", "Deutsch"], ["it", "Italiano"], ["pt", "Português"],
        ["nl", "Nederlands"], ["pl", "Polski"], ["ja", "日本語"],
        ["zh", "中文"],
      ], c.language || "en")}
      ${select("theme", "Theme", [
        ["auto", "Auto (Home Assistant theme)"],
        ["dark", "Dark"], ["light", "Light"],
      ], c.theme || "auto")}
      ${showLayout ? select("layout", "Layout", [
        ["full", "Full"], ["compact", "Compact"],
      ], c.layout || "full") : ""}
      ${showTileSize ? select("tile_size", "Tile size", [
        ["small", "Small"], ["medium", "Medium"], ["large", "Large"],
      ], c.tile_size || "medium") : ""}
      ${showLook ? select("look", "Look", [
        ["tiles", "Tiles (default)"],
        ["rings", "Rings (coloured ring per reading)"],
        ["gauges", "Gauges (value in the middle)"],
      ], ["rings", "gauges"].includes(c.look) ? c.look : "tiles") : ""}
      ${kind === "graph" ? select("reading",
        `${this._t("parameter")} (reading to graph)`,
        [...ALL_READINGS.filter(([key]) => this._supported(key))
          .map(([key]) => [key, this._title(key)]),
         // RAW/RGB only when they can actually render:
         // spectrum entities picked and the spectrum tick
         // on. A saved RAW/RGB pick that cannot render
         // stays listed, labelled, instead of silently
         // changing to another reading.
         ...(this._spectrumRenderable()
           ? [["rgb", "RAW RGB (history lines)"],
              ["raw", "RAW Spectrum (curve)"]]
           : (c.reading === "rgb" || c.reading === "raw")
             ? [[c.reading, c.reading === "rgb"
                 ? "RAW RGB (not set up)"
                 : "RAW Spectrum (not set up)"]]
             : []),
         ...seneyeGenericKeys(c.entities)
           .map((key) => [key, seneyeGenericTitle(key)]),
         ...(TITLES[c.reading] && !this._supported(c.reading)
           ? [[c.reading,
               `${this._title(c.reading)} (not on this model)`]]
           : [])],
        TITLES[c.reading] || c.reading === "rgb" ||
          c.reading === "raw" ||
          seneyeIsGenericKey(c.reading)
          ? c.reading : "temperature") : ""}
      ${kind === "graph" ? `<label>${esc(this._t("graph_buttons_shown"))}</label>
      ${this._graphChipEditorKeys().map((key) => `
      <label><input type="checkbox" data-graph-chip="${esc(key)}"
        ${seneyeNormalizeHiddenReadings(c.hidden_readings).includes(key) ? "" : "checked"}>
        ${esc(this._title(key))}</label>`).join("")}
      <label><input id="hide_chip_row" type="checkbox"
        ${c.hide_chip_row === true ? "checked" : ""}>
        ${esc(this._t("hide_chip_row"))} (one-reading panel; the Parameter selector above picks the reading)</label>` : ""}
      ${select("accent_source", "Accent colour source", [
        ["preset", "Preset colour (neutral teal with no preset)"],
        ["theme", `${this._t("accent_theme")} (primary on selected buttons, HA card border)`],
        ["custom", "Custom colour below"],
      ], c.accent === "theme" ? "theme"
        : /^#[0-9a-f]{6}$/i.test(c.accent || "")
          ? "custom" : "preset")}
      <label for="accent">Custom accent colour</label>
      <div class="row">
        <input id="accent" type="color"
          value="${esc(/^#[0-9a-f]{6}$/i.test(c.accent || "")
            ? c.accent : PRESETS[c.preset]?.accent || NO_PRESET.accent)}">
      </div>
      ${c.accent === "theme"
        ? `<p>Accent follows your Home Assistant theme: its primary colour only on selected buttons and chips, its card border colour for the card, top and graph borders, and neutral theme colours elsewhere. Set Theme to Auto above for the full Home Assistant look. Picking a colour above switches to a custom accent.</p>`
        : `<p>Preset colour uses your preset's colour (neutral teal with no preset). HA theme uses your Home Assistant theme's primary colour only on selected buttons and chips, with its card border colour elsewhere. Picking a colour above switches to a custom accent.</p>`}
      ${showReadings ? `<label>Readings shown (tick + arrows set order; unticking every reading shows no tiles)</label>
      ${picked.map((key, i) => readingRow(key, i, true)).join("")}
      ${rest.map((key) => readingRow(key, -1, false)).join("")}` : ""}
      ${showFeed ? `${feedField}
      <p>Feed shortcut: only ${FEED_DOMAINS.join(" / ")}
      entities — button presses, switch/input_boolean toggles,
      script starts, timer starts. Any other domain is shown
      disabled on the card with the reason, never toggled.</p>
      ${feedUnsupported ? `<p><strong>Saved feed entity
      ${esc(c.feed_entity)} has an unsupported domain</strong>
      — pick a ${FEED_DOMAINS.join("/")} entity or clear it;
      the card button stays disabled until then.</p>` : ""}
      <label for="feed_label">Feed button label</label>
      <input id="feed_label" type="text" placeholder="${esc(this._t("feed"))}"
        value="${esc(c.feed_label || "")}">` : ""}
      ${showHeater ? `${heaterField}
      <p>Heater controller: a row under the readings
      showing the climate entity's state, probe and target
      temperatures, plus an alarm warning if the entity
      itself exposes one. Heat/Pause/Off and target steppers
      forward to that entity through your existing heater
      setup. New and not yet tested on a real heater
      controller — test carefully and watch the tank. The
      controller's own safeties stay in the controller.
      Turning off asks first. Tapping the row
      outside the controls opens its more-info. Only
      climate entities; any
      other domain is shown disabled on the card with the
      reason.</p>
      ${heaterUnsupported ? `<p><strong>Saved heater entity
      ${esc(c.heater_entity)} has an unsupported domain</strong>
      — pick a climate entity or clear it; the card row stays
      disabled until then.</p>` : ""}
      ${heaterPieceFields}
      <p>Hand-mapped heater pieces: if your heater has no
      climate entity and is set up as separate pieces instead,
      leave the climate pick empty and pick the pieces you
      have — switch (shown honestly as On/Off, with On/Off
      controls; off asks first), probe temperature, target
      temperature (steppers when it is a number/input_number,
      display only for a sensor), and an alarm
      binary_sensor. The climate pick wins when
      both are set.</p>
      ${heaterPieceUnsupported.map(([key, , domains]) =>
        `<p><strong>Saved ${esc(key)} ${esc(c[key])} has an
        unsupported domain</strong> — pick a
        ${domains.join("/")} entity or clear it; the card row
        stays disabled until then.</p>`).join("")}` : ""}
      ${showAlert ? `<label><input id="show_alert" type="checkbox"
        ${c.show_alert !== false ? "checked" : ""}>
        Out-of-limits alert strip (a reading or user limit
        that cannot be checked, or unconfirmed limits, are
        shown as not checked, never as in range)</label>` : ""}
      ${["full", "readings", "light", "compact", "graph"]
        .includes(kind)
        ? `<label><input id="show_range_lines" type="checkbox"
        ${c.show_range_lines !== false ? "checked" : ""}>
        User-limit lines on the in-card graph (off hides the
        lines only; the alert strip and tile colours still
        judge)</label>
      <label><input id="show_stats" type="checkbox"
        ${c.show_stats === true ? "checked" : ""}>
        ${esc(this._t("show_stats"))} (under the graph, for
        the displayed 24h/7d period; RAW RGB per channel)</label>
      <label><input id="graph_fit_limits" type="checkbox"
        ${c.graph_fit_limits === true ? "checked" : ""}>
        Fit graph to limit lines (off fits the readings,
        far limit lines labelled above/below the graph;
        the Fit limits button on the graph switches live)</label>
      <label><input id="show_bar_gauge" type="checkbox"
        ${c.show_bar_gauge === true ? "checked" : ""}>
        ${esc(this._t("show_bar_gauge"))} (below the
        reading, same limit bands as the gauges)</label>
      <label><input id="hide_stats_unit" type="checkbox"
        ${c.hide_stats_unit === true ? "checked" : ""}>
        Hide unit on min / average / max (narrow cast
        dashboards)</label>
      ${select("graph_span_hours", "Graph span (opens on)",
        SENEYE_GRAPH_SPANS.map((h) =>
          [String(h), seneyeGraphSpanLabel(h)]),
        String(seneyeGraphSpanHours(c)))}
      <label>Graph control buttons shown</label>
      ${[["hx", "Hx history shortcut"],
          ["fit_limits", "Fit limits"],
          ...[...new Set([24, 168,
            seneyeGraphSpanHours(c)])]
            .sort((a, b) => a - b)
            .map((h) => [`range_${h}`,
              seneyeGraphSpanLabel(h)])]
        .map(([key, label]) => `
      <label><input type="checkbox"
        data-graph-button="${esc(key)}"
        ${seneyeNormalizeHiddenGraphButtons(c.hidden_graph_buttons).includes(key) ? "" : "checked"}>
        ${esc(label)}</label>`).join("")}
      <label>Graph style
        <select id="graph_style">
          <option value="raw" ${c.graph_style !== "smooth" ? "selected" : ""}>RAW graph (square points)</option>
          <option value="smooth" ${c.graph_style === "smooth" ? "selected" : ""}>Smooth graph (curved points)</option>
        </select> (RAW holds each reported value flat until
        the next report; Smooth curves through the reported
        points. Gaps in the readings stay gaps either way)</label>` : ""}
      ${showStatus ? `<label><input id="show_status" type="checkbox"
        ${c.show_status !== false ? "checked" : ""}>
        ${kind === "compact" ? "Status pill"
          : "Status / slide / problem section"}</label>` : ""}
      ${showSpectrum ? `<label><input id="show_spectrum" type="checkbox"
        ${c.show_spectrum !== false ? "checked" : ""}>
        RAW Spectrum graph (${this._model() === "home" ||
          this._model() === "pond" ? "Lux" : "PAR / Lux"} curve${kind === "graph" ? ", RAW chip" : ""})</label>
      ${["full", "light"].includes(kind) ? `<label>Spectrum style
        <select id="spectrum_style">
          <option value="curve" ${c.spectrum_style !== "bars" ? "selected" : ""}>Curve</option>
          <option value="bars" ${c.spectrum_style === "bars" ? "selected" : ""}>Horizontal B/G/R bars</option>
        </select> (bars keep the top card compact when a graph panel below carries RAW)</label>` : ""}` : ""}
      <label><input id="hide_header" type="checkbox"
        ${c.hide_header === true ? "checked" : ""}>
        ${esc(this._t("hide_header"))} (tank name / photo / status pill)</label>
      <label><input id="hide_top_border" type="checkbox"
        ${c.hide_top_border === true ? "checked" : ""}>
        ${esc(this._t("hide_top_border"))} (accent highlight)</label>
      ${showFeed ? `<label><input id="hide_buttons" type="checkbox"
        ${c.hide_buttons === true ||
          c.show_buttons === false ? "checked" : ""}>
        ${esc(this._t("hide_buttons"))} (maintenance / activate slide / feed)</label>` : ""}
      <p>Entities picked above are saved into the card config.
      The generated Seneye dashboard fills them in for you.
      Tap a tile on the card for its 24-hour graph.</p>
      <p class="seneye-version">Seneye cards v${SENEYE_CARD_VERSION}</p>`;
    const on = (id, event, fn) => {
      const el = this.shadowRoot.querySelector(`#${id}`);
      if (el) el.addEventListener(event, fn);
    };
    on("name", "change", (e) => this._changed({ name: e.target.value }));
    on("photo", "change", (e) => this._changed({ photo: e.target.value.trim() }));
    on("preset", "change", (e) => this._changed({ preset: e.target.value }));
    on("language", "change", (e) =>
      this._changed({ language: e.target.value }));
    on("theme", "change", (e) => this._changed({ theme: e.target.value }));
    on("layout", "change", (e) => this._changed({ layout: e.target.value }));
    on("tile_size", "change", (e) =>
      this._changed({ tile_size: e.target.value }));
    on("look", "change", (e) =>
      this._changed({ look: e.target.value }));
    on("reading", "change", (e) =>
      this._changed({ reading: e.target.value }));
    on("accent", "change", (e) => this._changed({ accent: e.target.value }));
    on("accent_source", "change", (e) => {
      const source = e.target.value;
      if (source === "theme") {
        this._changed({ accent: "theme" });
      } else if (source === "custom") {
        const picker = this.shadowRoot.querySelector("#accent");
        this._changed({ accent: picker?.value ||
          PRESETS[this._config.preset]?.accent ||
          NO_PRESET.accent });
      } else {
        this._changed({ accent: "" });
      }
    });
    on("feed_entity", "value-changed", (e) =>
      this._changed({ feed_entity: e.detail?.value || "" }));
    on("feed_entity", "change", (e) => {
      // Fallback select only; the picker fires value-changed.
      if (e.target?.dataset?.feedSelect !== undefined ||
          e.target?.tagName === "SELECT" ||
          e.target?.tagName === "select") {
        this._changed({ feed_entity: e.target.value || "" });
      }
    });
    on("feed_label", "change", (e) =>
      this._changed({ feed_label: e.target.value.trim() }));
    on("heater_entity", "value-changed", (e) =>
      this._changed({ heater_entity: e.detail?.value || "" }));
    on("heater_entity", "change", (e) => {
      // Fallback select only; the picker fires value-changed.
      if (e.target?.dataset?.heaterSelect !== undefined ||
          e.target?.tagName === "SELECT" ||
          e.target?.tagName === "select") {
        this._changed({ heater_entity: e.target.value || "" });
      }
    });
    for (const [key] of HEATER_PIECE_FIELDS) {
      on(key, "value-changed", (e) =>
        this._changed({ [key]: e.detail?.value || "" }));
      on(key, "change", (e) => {
        // Fallback select only; picker fires value-changed.
        if (e.target?.dataset?.heaterPieceSelect !== undefined ||
            e.target?.tagName === "SELECT" ||
            e.target?.tagName === "select") {
          this._changed({ [key]: e.target.value || "" });
        }
      });
    }
    on("show_alert", "change", (e) =>
      this._changed({ show_alert: e.target.checked }));
    on("show_range_lines", "change", (e) =>
      this._changed({ show_range_lines: e.target.checked }));
    on("show_stats", "change", (e) =>
      this._changed({ show_stats: e.target.checked }));
    on("graph_fit_limits", "change", (e) =>
      this._changed({ graph_fit_limits: e.target.checked }));
    on("graph_style", "change", (e) =>
      this._changed({ graph_style: e.target.value }));
    on("show_bar_gauge", "change", (e) =>
      this._changed({ show_bar_gauge: e.target.checked }));
    on("hide_stats_unit", "change", (e) =>
      this._changed({ hide_stats_unit: e.target.checked }));
    on("graph_span_hours", "change", (e) =>
      this._changed({
        graph_span_hours: Number(e.target.value) }));
    this.shadowRoot.querySelectorAll("[data-graph-button]")
      .forEach((box) => {
        box.addEventListener("change", () => {
          const hidden = new Set(
            seneyeNormalizeHiddenGraphButtons(
              this._config.hidden_graph_buttons));
          if (box.checked) hidden.delete(box.dataset.graphButton);
          else hidden.add(box.dataset.graphButton);
          this._changed({
            hidden_graph_buttons: [...hidden] });
        });
      });
    on("spectrum_style", "change", (e) =>
      this._changed({ spectrum_style: e.target.value }));
    on("show_status", "change", (e) =>
      this._changed({ show_status: e.target.checked }));
    on("hide_header", "change", (e) =>
      this._changed({ hide_header: e.target.checked }));
    on("hide_top_border", "change", (e) =>
      this._changed({ hide_top_border: e.target.checked }));
    on("hide_buttons", "change", (e) =>
      this._changed({ hide_buttons: e.target.checked,
        show_buttons: !e.target.checked }));
    on("show_spectrum", "change", (e) =>
      this._changed({ show_spectrum: e.target.checked }));
    on("hide_chip_row", "change", (e) =>
      this._changed({ hide_chip_row: e.target.checked }));
    this.shadowRoot.querySelectorAll("[data-graph-chip]")
      .forEach((box) => {
        box.addEventListener("change", () => {
          const key = box.dataset.graphChip;
          const hidden = new Set(
            seneyeNormalizeHiddenReadings(
              this._config.hidden_readings));
          if (box.checked) hidden.delete(key);
          else hidden.add(key);
          // Canonical chip order in the saved list.
          const order = [...ALL_READINGS.map(([k]) => k),
            "rgb", "raw",
            ...seneyeGenericKeys(this._config.entities),
            ...hidden];
          this._changed({ hidden_readings:
            [...new Set(order)].filter(
              (k) => hidden.has(k)) });
        });
      });
    on("seneye_device", "change", (e) =>
      this._deviceChanged(e.target.value));
    // Keep the advanced fold as the user left it across
    // the re-render every change triggers.
    on("seneye-entities", "toggle", (e) => {
      this._entitiesOpen = e.target.open;
    });
    this.shadowRoot.querySelectorAll("[data-entity-select]")
      .forEach((selectEl) => {
        selectEl.addEventListener("change", () =>
          this._entityChanged(
            selectEl.dataset.entitySelect, selectEl.value));
      });
    this.shadowRoot.querySelectorAll("ha-entity-picker[data-entity-key]")
      .forEach((picker) => {
        const key = picker.dataset.entityKey;
        const field = this._entityFields()
          .find(([fieldKey]) => fieldKey === key);
        picker.hass = this._hass;
        picker.label = field ? field[1] : key;
        picker.includeDomains = field ? field[2] : undefined;
        picker.value = this._entityValue(key);
        picker.addEventListener("value-changed", (e) => {
          e.stopPropagation();
          this._entityChanged(key, e.detail?.value || "");
        });
      });
    const feedPicker = this.shadowRoot.querySelector("#feed_entity");
    if (feedPicker) {
      feedPicker.hass = this._hass;
      feedPicker.label =
        "Feed timer / feeder shortcut entity (optional)";
      feedPicker.includeDomains = FEED_DOMAINS;
      feedPicker.value = c.feed_entity || "";
    }
    const heaterPicker =
      this.shadowRoot.querySelector("#heater_entity");
    if (heaterPicker) {
      heaterPicker.hass = this._hass;
      heaterPicker.label =
        "Heater controller entity (optional)";
      heaterPicker.includeDomains = ["climate"];
      heaterPicker.value = c.heater_entity || "";
    }
    for (const [key, label, domains] of HEATER_PIECE_FIELDS) {
      const picker = this.shadowRoot.querySelector(`#${key}`);
      if (!picker) continue;
      picker.hass = this._hass;
      picker.label = label;
      picker.includeDomains = domains;
      picker.value = c[key] || "";
    }
    this.shadowRoot.querySelectorAll("[data-reading]").forEach((box) => {
      box.addEventListener("change", () => {
        const key = box.dataset.reading;
        const next = box.checked
          ? [...picked, key]
          : picked.filter((k) => k !== key);
        // Unticking the last reading saves readings: [] —
        // honoured as no tiles, never all back on.
        this._changed({ readings: next });
      });
    });
    this.shadowRoot.querySelectorAll("[data-move]").forEach((button) => {
      button.addEventListener("click", () => {
        const [key, delta] = button.dataset.move.split(":");
        const next = [...picked];
        const index = next.indexOf(key);
        const target = index + Number(delta);
        if (target < 0 || target >= next.length) return;
        [next[index], next[target]] = [next[target], next[index]];
        this._changed({ readings: next });
      });
    });
    for (const [id, saved] of
        Object.entries(this._preservedInputs || {})) {
      const el = this.shadowRoot.querySelector(`#${id}`);
      if (!el) continue;
      // Only restore over the config value when the user had
      // typed something not yet saved (change fires on blur).
      if (saved.value !== (c[id] || "")) el.value = saved.value;
      if (saved.focused) {
        el.focus?.();
        const [start, end] = saved.selection || [];
        if (start != null) {
          try { el.setSelectionRange?.(start, end); }
          catch { /* selection restore is best-effort */ }
        }
      }
    }
    this._editorSignature = this._structureSignature();
    if (!pickerReady && !this._pickerWait &&
        typeof customElements !== "undefined" &&
        customElements.whenDefined) {
      this._pickerWait = true;
      customElements.whenDefined("ha-entity-picker").then(() => {
        this._pickerWait = false;
        if (customElements.get("ha-entity-picker")) {
          this._render();
        }
      }).catch(() => { this._pickerWait = false; });
    }
  }
}

// The card set: one shared base, six kinds. Each card gets
// its own editor element (kind-matched fields) and a stub
// config for the card picker preview. The stub auto-picks
// the live tank (seneyeBestDevice), so the preview shows
// real readings instead of "entity not picked"; with no
// live tank it shows honest placeholders.
function seneyeCardClass(kind, editorTag, stubExtra) {
  return class extends SeneyeBaseCard {
    kind = kind;
    static getStubConfig(hass, entities, entitiesFallback) {
      // Brand-new hand-made cards follow the HA theme
      // accent (selected-state primary + card border)
      // until the user picks a preset/custom accent in
      // the editor. Existing saved cards keep their
      // saved look: no accent key there still means the
      // preset colour. The live tank is auto-picked so
      // the card-picker preview shows its readings.
      return seneyeStubConfig(kind, stubExtra, hass,
        entities, entitiesFallback);
    }
    static getConfigElement() {
      return document.createElement(editorTag);
    }
  };
}

function seneyeEditorClass(kind) {
  return class extends SeneyeCardEditor {
    kind = kind;
  };
}

const SENEYE_CARDS = [
  ["seneye-card", "full", "Seneye card",
    "Everything: readings, user limits, spectrum curve, slide life and buttons."],
  ["seneye-readings-card", "readings", "Seneye readings card",
    "Reading tiles only, coloured against your confirmed user limits. Tap a tile for its 24h graph."],
  ["seneye-light-card", "light", "Seneye light card",
    "Light tiles for your model (PAR/Lux/Kelvin on Reef, " +
    "Light on Home/Pond) with spectrum curve."],
  ["seneye-status-card", "status", "Seneye status card",
    "Status, slide life, problem pills and maintenance / activate slide buttons."],
  ["seneye-compact-card", "compact", "Seneye compact card",
    "One-line strip: tank name, status and the key readings."],
  ["seneye-graph-card", "graph", "Seneye graph card",
    "24h/7d graph with short reading chips, RAW RGB and " +
    "RAW Spectrum chips, limit colours and user-limit lines.",
    { reading: "temperature" }],
];

// HA 2026.8+ installs a scoped custom-element registry while
// the frontend boots. A module loaded early (extra-JS URL)
// that defines elements immediately registers them in the
// wrong registry, and dashboards then fail with "Custom
// element doesn't exist" / Configuration error. Defer defining
// until <home-assistant> exists (registry installed), looking
// up the global customElements fresh at define time. On an HA
// page there is NO timeout fallback — a slow frontend boot
// must never trigger an early define in the wrong registry.
// Only a page with no HA markers at all (a standalone
// HTML page) defines without waiting for <home-assistant>. The
// Lovelace resource load path runs after boot and defines
// at once.

// ------------------------------------------------------------------
// Dashboard strategy (explicit opt-in only).
//
// Seneye never creates a dashboard. The user adds one and sets
// its raw configuration to:
//
//   strategy:
//     type: custom:seneye
//
// Opening that dashboard runs generate() below, which asks the
// integration (its own seneye/dashboard websocket command) for
// the views built from the stored dashboard options -- graphs,
// feed/heater/custom picks and all -- and Home Assistant
// renders them. Deleting the dashboard deletes it for good;
// reopening regenerates from current entities and options.
// ------------------------------------------------------------------
async function seneyeStrategyViews(config, hass) {
  const message = { type: "seneye/dashboard" };
  if (config && typeof config.entry_id === "string" &&
      config.entry_id) {
    message.entry_id = config.entry_id;
  }
  try {
    const result = await hass.callWS(message);
    if (result && Array.isArray(result.views) &&
        result.views.length) {
      return result.views;
    }
    throw new Error("empty Seneye dashboard answer");
  } catch (err) {
    return [{
      title: "Seneye",
      path: "seneye",
      icon: "mdi:fishbowl-outline",
      cards: [{
        type: "markdown",
        content: "## Seneye dashboard could not load\n\n" +
          "Check the Seneye integration is loaded, then " +
          "reopen this dashboard.",
      }],
    }];
  }
}
class SeneyeDashboardStrategy extends HTMLElement {
  static async generate(config, hass) {
    return { views: await seneyeStrategyViews(config, hass) };
  }
}
class SeneyeViewStrategy extends HTMLElement {
  static async generate(config, hass) {
    const views = await seneyeStrategyViews(config, hass);
    const wanted = config && typeof config.view === "string"
      ? config.view : "";
    return views.find((view) => view.path === wanted) ||
      views[0];
  }
}

let seneyeCardsDefined = false;
function defineSeneyeCards() {
  if (seneyeCardsDefined) return;
  seneyeCardsDefined = true;
  for (const [tag, kind, , , stubExtra] of SENEYE_CARDS) {
    const editorTag = `${tag}-editor`;
    if (!customElements.get(tag)) {
      customElements.define(tag,
        seneyeCardClass(kind, editorTag, stubExtra));
    }
    if (!customElements.get(editorTag)) {
      customElements.define(editorTag, seneyeEditorClass(kind));
    }
  }
  if (!customElements.get("ll-strategy-dashboard-seneye")) {
    customElements.define("ll-strategy-dashboard-seneye",
      SeneyeDashboardStrategy);
  }
  if (!customElements.get("ll-strategy-view-seneye")) {
    customElements.define("ll-strategy-view-seneye",
      SeneyeViewStrategy);
  }
  window.customCards = window.customCards || [];
  for (const [tag, , name, description] of SENEYE_CARDS) {
    if (!window.customCards.some((card) => card.type === tag)) {
      window.customCards.push({
        type: tag,
        name,
        description,
        preview: true,
        documentationURL: "https://github.com/krisrice1990-alt/seneye",
      });
    }
  }
}
function seneyeIsHomeAssistantPage() {
  if (customElements.get("home-assistant")) return true;
  if (typeof window !== "undefined" && window.hassConnection) {
    return true;
  }
  const doc = typeof document !== "undefined" ? document : null;
  if (!doc) return false;
  if (doc.querySelector?.("home-assistant")) return true;
  if (doc.querySelector?.(
    'script[src*="/frontend_latest/"], ' +
    'script[src*="/frontend_es5/"], ' +
    'link[href*="/frontend_latest/"]')) return true;
  // Served by the integration itself: only HA serves this URL.
  const src = doc.currentScript?.src || "";
  return src.includes("/seneye-card/seneye-card.js");
}
if (customElements.get("home-assistant")) {
  defineSeneyeCards();
} else if (seneyeIsHomeAssistantPage()) {
  // HA page, frontend still booting: wait as long as it
  // takes. No timeout — defining early is the bug.
  customElements.whenDefined("home-assistant")
    .then(defineSeneyeCards)
    .catch(() => { /* registry error: resource path retries */ });
} else if (typeof document !== "undefined" &&
  document.readyState === "loading" &&
  document.addEventListener) {
  // Maybe an HA page whose markers are not parsed yet:
  // re-check once the DOM is in, then decide. A plain
  // standalone page defines right after DOMContentLoaded.
  document.addEventListener("DOMContentLoaded", () => {
    if (customElements.get("home-assistant") ||
      seneyeIsHomeAssistantPage()) {
      customElements.whenDefined("home-assistant")
        .then(defineSeneyeCards)
        .catch(() => {});
    } else {
      defineSeneyeCards();
    }
  }, { once: true });
} else {
  // Non-HA page (standalone HTML): define now.
  defineSeneyeCards();
}
