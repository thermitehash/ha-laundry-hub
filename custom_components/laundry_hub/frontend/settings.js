// Settings: read-only summary with links to HA's integration options, station health,
// per-owner "work" label (not part of the config flow, so editable here).

const CONFIG_PATH = "/config/integrations/integration/laundry_hub";

// "1 email couldn't be read · Outdoor Research · Nov 20"
function unreadableText(lib, items) {
  const first = items[0];
  const more = items.length > 1 ? ` (+${items.length - 1} more)` : "";
  return `${items.length} email${items.length === 1 ? "" : "s"} couldn't be read · ${first.store || first.sender_domain} · ${lib.shortDate(first.date)}${more}`;
}

// Read-only status of the purchase-email connection; changes happen in Configure.
function purchaseRow(ctx) {
  const { lib, data } = ctx;
  const p = data.purchases;
  const rows = p.connected
    ? `<div class="kv"><span>Status</span><span class="state ok">Connected</span></div>
       <div class="kv"><span>Stores</span><span>${p.stores}</span></div>
       <div class="kv"><span>Last check</span><span>${lib.esc(lib.timeAgo(p.last_check))}</span></div>
       <div class="kv"><span>New cards</span><span>${p.new_cards}</span></div>
       <p class="hint" style="margin:0" data-section="purge-note">Archived cards and their photos are deleted 1 year after archiving.</p>
       ${p.cleanup?.skipped ? `<div class="row wrap" data-section="purchase-cleanup"><span class="state problem" style="flex:1">Cleanup skipped: AI unavailable — use Reclassify old cards</span>
         <button type="button" class="btn small" data-act="reclassify" ${ctx.state.busy?.reclassify ? "disabled" : ""}>${ctx.state.busy?.reclassify ? "Reclassifying…" : "Reclassify old cards"}</button></div>`
         : p.cleanup ? `<div class="row wrap" data-section="purchase-cleanup"><span style="flex:1">Cleaned up: ${p.cleanup.not_clothing} marked not clothing (restorable), ${p.cleanup.health} health items removed, ${p.cleanup.grouped} duplicates grouped</span>
         <button type="button" class="btn small" data-act="cleanupSeen">OK</button></div>` : ""}
       <div class="kv"><span>Last problem</span><span class="${p.last_error ? "state problem" : ""}">${lib.esc(p.last_error || "None")}</span></div>
       ${(p.unreadable || []).length ? `<div class="kv"><span>Couldn't read</span><span class="state problem">${lib.esc(unreadableText(lib, p.unreadable))}</span></div>
       <button type="button" class="btn" data-act="retryUnreadable" ${ctx.state.busy?.retry ? "disabled" : ""}>${ctx.state.busy?.retry ? "Reading again…" : "Retry unreadable emails"}</button>` : ""}`
    : `<div class="kv"><span>Status</span><span class="state unknown">Not connected</span></div>`;
  return `<h2 class="section-label">Purchase emails</h2><div class="card stack" data-section="purchase-emails">${rows}
    <a class="link" href="${CONFIG_PATH}" data-act="openConfig">${p.connected ? "Change in Configure" : "Connect in Configure"}</a></div>`;
}

// v0.3.0: per-person wear and fit settings. Members only ever receive
// their own person here; weight and measurements stay in Home Assistant.
function wearFitForm(ctx, id, s) {
  const { lib } = ctx;
  const m = s.measurements || {};
  const pile = s.pile_reminder || {};
  const paused = s.fit_paused_until && new Date(s.fit_paused_until) > new Date();
  const num = (key, label) => `<label class="field">${label}<input class="input" name="m_${key}" type="number" min="0" max="400" step="0.5" inputmode="decimal" value="${lib.esc(m[key] ?? "")}"></label>`;
  return `<form class="card stack" data-submit="saveWearFit" data-owner="${lib.esc(id)}" data-section="wear-fit">
    <strong>${lib.esc(ctx.personName(id))}</strong>
    <label class="check"><input type="checkbox" name="fit_enabled" ${s.fit_enabled ? "checked" : ""}> Ask about fit now and then</label>
    <label class="check"><input type="checkbox" name="child" ${s.child ? "checked" : ""}> Child (a “Still fits?” check every 3 months, no weight)</label>
    <label class="check"><input type="checkbox" name="show_fit_scores" ${s.show_fit_scores ? "checked" : ""}> Show fit scores</label>
    ${paused ? `<span class="hint">Fit checks paused until ${lib.esc(lib.shortDate(s.fit_paused_until))}.</span>` : ""}
    <label class="field">Weight sensor (optional)<input class="input" name="weight_entity" placeholder="Weight sensor (optional)" value="${lib.esc(s.weight_entity || "")}" ${s.child ? "disabled" : ""}></label>
    <details class="more"><summary>Body measurements (optional, cm)</summary><div class="row wrap">${num("chest", "Chest")}${num("waist", "Waist")}${num("hips", "Hips")}${num("inseam", "Inseam")}${num("height", "Height")}</div></details>
    <label class="field">Notify (for questions and reminders)<input class="input" name="notify" placeholder="Phone notify service" value="${lib.esc(s.notify || "")}"></label>
    <div class="row wrap"><label class="check" style="flex:1"><input type="checkbox" name="pile_enabled" ${pile.enabled ? "checked" : ""}> Daily reminder of what's out</label>
      <input class="input" type="time" name="pile_time" value="${lib.esc(pile.time || "20:00")}" style="max-width:130px" aria-label="Reminder time"></div>
    <p class="hint" style="margin:0">Weight, measurements and fit answers stay in Home Assistant: never sent to the AI, never in notifications.</p>
    <button class="btn" style="align-self:flex-start">Save</button></form>`;
}

// v0.3.6: which weather entity suggestions use, and what forecasts it offers.
function weatherCard(ctx) {
  const { lib, data } = ctx;
  const wx = data.weather || {};
  const kinds = (x) => [x.hourly ? "hourly" : null, x.twice_daily ? "twice-daily" : null].filter(Boolean);
  if (wx.entity) {
    const offers = kinds(wx);
    return `<div class="card stack" data-section="weather-entity"><div class="kv"><span>Weather</span><span>${lib.esc(wx.name || wx.entity)} <span class="sub">${lib.esc(wx.entity)}</span></span></div>
      <span class="${offers.length ? "sub" : "state problem"}">${offers.length ? `Forecasts: ${lib.esc(offers.join(" and "))}` : "No hourly or twice-daily forecast: suggestions use the current conditions."}${wx.available ? "" : " · unavailable right now"}</span>
      <a class="link" href="${CONFIG_PATH}" data-act="openConfig">Change in Configure</a></div>`;
  }
  const rec = wx.recommended;
  return `<div class="card stack" data-section="weather-entity"><div class="kv"><span>Weather</span><span class="state unknown">None chosen</span></div>
    <span class="hint" style="margin:0">Suggestions only know the weather when you choose a weather entity.${rec ? ` Recommended: <strong>${lib.esc(rec.entity)}</strong>${kinds(rec).length ? ` (${lib.esc(kinds(rec).join(" and "))} forecasts)` : ""}.` : ""}</span>
    <a class="link" href="${CONFIG_PATH}" data-act="openConfig">Choose it in Configure → Weather</a></div>`;
}

// v0.3.1: each person's day plan (for suggestions) and their wear stats.
const DAYS = [["mon", "Mon"], ["tue", "Tue"], ["wed", "Wed"], ["thu", "Thu"], ["fri", "Fri"], ["sat", "Sat"], ["sun", "Sun"]];
const DAY_TYPES = [["work", "Work"], ["off", "Off"], ["uniform", "Uniform"], ["away", "Away"]];
function scheduleForm(ctx, id, s) {
  const { lib, data } = ctx;
  const c = s.schedule || {};
  const opt = (pairs, cur) => pairs.map(([v, label]) => `<option value="${v}" ${v === cur ? "selected" : ""}>${label}</option>`).join("");
  const rot = c.rotation || {};
  const st = (data.stats || {})[id];
  return `<form class="card stack" data-submit="saveSchedule" data-owner="${lib.esc(id)}" data-section="schedule">
    <strong>${lib.esc(ctx.personName(id))}</strong>
    ${st ? `<span class="sub" data-section="stats">Worn in the last 90 days: ${st.worn_90d_pct ?? 0}% · ${st.unworn_90d} not worn (uniforms not counted)</span>` : ""}
    <label class="field">Days come from<select class="input" name="source">${opt([["schedule", "A weekly plan or rotation"], ["calendar", "A calendar"], ["inferred", "What I usually wear"]], c.source)}</select></label>
    <label class="field">Calendar<input class="input" name="calendar" placeholder="Your work calendar" value="${lib.esc(c.calendar || "")}"></label>
    <span class="hint" style="margin:0">Calendar events named “shift” or “work” are work days; “DMAT”, “deployment”, “travel” or “vacation” are away.</span>
    <div class="row wrap">${DAYS.map(([d, label]) => `<label class="field" style="flex:1 1 70px">${label}<select class="input" name="week_${d}">${opt(DAY_TYPES, (c.week || {})[d])}</select></label>`).join("")}</div>
    <div class="row wrap"><label class="field" style="flex:2 1 180px">Rotation (instead of the week)<input class="input" name="rotation" placeholder="uniform, off, off" value="${lib.esc((rot.pattern || []).join(", "))}"></label>
      <label class="field" style="flex:1 1 130px">Starting<input class="input" type="date" name="anchor" value="${lib.esc(rot.anchor || "")}"></label></div>
    <div class="row wrap"><label class="field">Shift starts<input class="input" type="time" name="shift_start" value="${lib.esc(c.shift_start || "07:00")}"></label>
      <label class="field">Shift length (hours)<input class="input" type="number" min="1" max="48" step="1" name="shift_hours" value="${lib.esc(c.shift_hours ?? 12)}"></label>
      <label class="check" style="align-self:flex-end"><input type="checkbox" name="uniform" ${c.uniform ? "checked" : ""}> Work days are uniform days</label></div>
    <div class="row wrap" data-section="overrides">${Object.entries(c.overrides || {}).sort().map(([d, k]) => `<button type="button" class="chip" data-act="removeOverride" data-owner="${lib.esc(id)}" data-day="${lib.esc(d)}" aria-label="Remove ${lib.esc(d)}">${lib.esc(lib.shortDate(d))}: ${lib.esc(k)} ✕</button>`).join("")}</div>
    <div class="row wrap"><label class="field" style="flex:1 1 140px">Change one day<input class="input" type="date" name="override_day"></label>
      <label class="field" style="flex:1 1 110px">to<select class="input" name="override_type"><option value="">—</option>${opt(DAY_TYPES, "")}</select></label></div>
    <div class="row wrap"><label class="field">Send a suggestion<select class="input" name="deliver">${opt([["off", "Never"], ["morning", "In the morning"], ["before_shift", "An hour before the shift"]], c.deliver)}</select></label>
      <label class="field">Morning<input class="input" type="time" name="morning" value="${lib.esc(c.morning || "07:00")}"></label>
      <label class="field">Evening ends at<input class="input" type="time" name="evening" value="${lib.esc(c.evening || "21:00")}"></label></div>
    <span class="hint" style="margin:0">On work days the forecast covers the shift: a calendar event's own start and end, otherwise the shift start and length. On other days it covers the morning until the evening time.</span>
    <button class="btn" style="align-self:flex-start">Save</button></form>`;
}

// v0.3.8: washer settings per wash bin, dryer settings per dry type.
const TEMPS = [["tap_cold", "Tap cold"], ["cold", "Cold"], ["warm", "Warm"], ["hot", "Hot"], ["extra_hot", "Extra hot"]];
const SPINS = [["no_spin", "No spin"], ["extra_low", "Extra low"], ["low", "Low"], ["medium", "Medium"], ["high", "High"], ["extra_high", "Extra high"]];
const SOILS = [["extra_light", "Extra light"], ["light", "Light"], ["normal", "Normal"], ["heavy", "Heavy"], ["extra_heavy", "Extra heavy"]];
const AMOUNTS = [["none", "None"], ["less", "Less"], ["standard", "Standard"], ["extra", "Extra"]];
const METHODS = [["machine", "Dry in machine"], ["hang", "Hang"], ["flat", "Lay flat"], ["drip", "Drip-dry"]];
const HEATS = [["none", "No heat"], ["low", "Low"], ["medium", "Medium"], ["high", "High"]];
const DRYNESS = [["damp", "Damp"], ["less", "Less dry"], ["normal", "Normal dry"], ["more", "More dry"], ["very", "Very dry"]];

function opts(pairs, cur) {
  return pairs.map(([v, label]) => `<option value="${v}" ${v === cur ? "selected" : ""}>${label}</option>`).join("");
}

function zoneForm(ctx, z) {
  const { lib } = ctx;
  const s = z.settings || {};
  const sel = (name, label, pairs) => `<label class="field">${label}<select class="input" name="${name}">${opts(pairs, s[name])}</select></label>`;
  const check = (name, label) => `<label class="check"><input type="checkbox" name="${name}" ${s[name] ? "checked" : ""}> ${label}</label>`;
  if (z.type === "wash_bin") {
    return `<form class="stack" data-submit="saveZone" data-zone="${z.id}" data-kind="wash_bin" data-section="zone-settings">
      <div class="row wrap"><label class="field">Cycle<input class="input" name="cycle" value="${lib.esc(s.cycle || "")}" placeholder="Normal"></label>
        ${sel("water_temperature", "Water temperature", TEMPS)}${sel("spin", "Spin", SPINS)}${sel("soil", "Soil level", SOILS)}</div>
      <div class="row wrap">${sel("detergent", "Detergent", AMOUNTS)}${sel("softener", "Softener / bleach compartment", AMOUNTS)}
        <label class="field">Cycle length (min)<input class="input" type="number" min="1" max="600" name="cycle_minutes" value="${lib.esc(s.cycle_minutes ?? 60)}"></label></div>
      <div class="row wrap">${check("bubble_soak", "Bubble soak")}${check("extra_rinse", "Extra rinse")}${check("wrinkle_prevent", "Wrinkle prevent")}</div>
      <label class="field">Handling notes<input class="input" name="notes" value="${lib.esc(s.notes || "")}" placeholder="Inside out, mesh bag, wash with like colors"></label>
      <button class="btn small" style="align-self:flex-start">Save</button></form>`;
  }
  return `<form class="stack" data-submit="saveZone" data-zone="${z.id}" data-kind="dry_type" data-section="zone-settings">
    <div class="row wrap">${sel("method", "How it dries", METHODS)}<label class="field">Cycle<input class="input" name="cycle" value="${lib.esc(s.cycle || "")}"></label></div>
    <div class="row wrap">${sel("heat", "Heat (machine)", HEATS)}${sel("dryness", "Dryness level (machine)", DRYNESS)}
      <label class="field">Time (min)<input class="input" type="number" min="1" max="600" name="minutes" value="${lib.esc(s.minutes ?? "")}"></label></div>
    <label class="field">Instructions (hang, lay flat, drip-dry)<input class="input" name="instructions" value="${lib.esc(s.instructions || "")}"></label>
    <button class="btn small" style="align-self:flex-start">Save</button></form>`;
}

// v0.3.11: measure the drying level from a real load (confirm before saving).
export function calibrationRow(ctx, w) {
  const { lib } = ctx;
  const c = w.calibration;
  if (c) {
    return `<div class="banner" data-section="calibration"><strong>Median drying draw ${c.median} W</strong> over ${c.minutes} min.
      Set "Drying draws above" to <strong>${c.suggested} W</strong>${c.suggested_threshold ? ` and "Running above" to <strong>${c.suggested_threshold} W</strong> (idle peaks at ${c.idle_peak} W)` : ""}?
      <div class="row wrap" style="margin-top:6px"><button type="button" class="btn small primary" data-act="calibrate" data-step="apply">Save ${c.suggested} W</button>
      <button type="button" class="btn small" data-act="calibrate" data-step="discard">Discard</button></div></div>`;
  }
  return w.calibrate_next
    ? `<div class="row wrap" data-section="calibration"><span class="sub" style="flex:1">Calibrating: the next load's drying draw will be measured.</span><button type="button" class="link" data-act="calibrate" data-step="cancel">Cancel</button></div>`
    : `<div class="row wrap" data-section="calibration"><span class="sub" style="flex:1">Not sure what drying draws? Measure it during one real load.</span><button type="button" class="btn small" data-act="calibrate" data-step="start">Calibrate drying</button></div>`;
}

// v0.3.12: the Washer section: linked washer first, then mode, then options;
// every control saves on change ("Saved"), no field-level Save buttons.
const MODE_CHIPS = [["manual", "Manual"], ["power", "Power sensor"], ["device", "Linked washer"]];
const MODE_HELP = {
  manual: "Start load and Load done by hand; a timer from the bin's cycle length fills the gap.",
  power: "A power sensor sees the washer run and finish (smart plug, CT clamp or panel circuit).",
  device: "Follows the linked washer's own status and can set the bin's settings on it.",
  off: "Loads aren't followed.",
};

// v0.3.12: "Find washer" always answers: a spinner, then a sheet of
// candidates (name, integration, roles filled) or why none were found.
export function washerFindSheet(ctx) {
  const { lib, state } = ctx;
  const s = state.sheet || {};
  const head = `<div class="sheet-head"><h2>Find a washer</h2><button type="button" class="icon-btn plain" data-act="closeSheet" aria-label="Close">${lib.ICON.close}</button></div>`;
  if (s.busy) return `${head}<div class="row" data-section="washer-search" style="gap:10px"><span class="spinner" aria-hidden="true"></span><span class="sub">Searching Home Assistant's devices…</span></div>`;
  if (s.error) return `${head}<div class="stack" data-section="washer-search"><p class="hint" style="margin:0">The search failed: ${lib.esc(s.error)}</p>
    <div class="row wrap"><button type="button" class="btn" data-act="findWasher">Try again</button><button type="button" class="btn" data-act="useManual">Use Manual mode</button></div></div>`;
  const devices = s.devices || [];
  if (!devices.length) return `${head}<div class="stack" data-section="washer-search"><strong>No washer found</strong>
    <span class="hint" style="margin:0">${lib.esc(s.reason || "")}</span>
    <div class="row wrap"><button type="button" class="btn primary" data-act="useManual">Use Manual mode</button></div>
    ${(s.others || []).length ? `<button type="button" class="link" data-act="toggleOtherWashers" data-section="other-devices">${s.showOthers ? "Hide other devices" : `Other devices (${s.others.length})`}</button>${s.showOthers ? s.others.map((d) => `<button type="button" class="pick-row" data-act="pickWasher" data-device="${lib.esc(d.id)}"><span class="stack" style="gap:2px;flex:1;text-align:left"><strong>${lib.esc(d.name || d.id)}</strong><span class="sub">${lib.esc(d.integration || "")} · ${d.roles_filled} of ${d.roles_total} roles</span></span></button>`).join("") : ""}` : ""}</div>`;
  const item = (d) => `<button type="button" class="pick-row" data-act="pickWasher" data-device="${lib.esc(d.id)}">
      <span class="stack" style="gap:2px;flex:1;min-width:0;text-align:left"><strong>${lib.esc(d.name || d.id)}${d.best ? ' <span class="best-badge">Best match</span>' : ""}</strong>
      <span class="sub">${lib.esc(d.integration || "")} · ${d.roles_filled} of ${d.roles_total} roles${d.combo ? " · washer-dryer" : ""}</span></span>${lib.ICON.chevron}</button>`;
  const others = s.others || [];
  return `${head}<div class="stack" data-section="washer-search">${devices.map(item).join("")}
    ${others.length ? `<button type="button" class="link" data-act="toggleOtherWashers" aria-expanded="${Boolean(s.showOthers)}" data-section="other-devices">${s.showOthers ? "Hide other devices" : `Other devices (${others.length})`}</button>
      ${s.showOthers ? `<div class="stack" data-section="other-list">${others.map(item).join("")}</div>` : ""}` : ""}</div>`;
}

// v0.3.13: the roles form (behind "Roles"): two-line picks (friendly name,
// then the entity id), a calculated Time remaining, unfilled roles named.
function rolesForm(ctx, w, det, roles, labels, entities) {
  const { lib } = ctx;
  const byId = Object.fromEntries(entities.map((e) => [e.entity_id, e]));
  const derived = Object.fromEntries((w.roles_derived || det.roles_derived || []).map((d) => [d.role, d]));
  const missing = new Set(w.roles_missing || det.roles_missing || []);
  const row = (role) => {
    if (!roles[role] && derived[role]) {
      return `<div class="role-row" data-role="${role}"><span class="role-label">${lib.esc(labels[role])}</span><span class="sub">${lib.esc(derived[role].text)}</span></div>`;
    }
    const pick = roles[role] ? byId[roles[role]] : null;
    return `<label class="role-row" data-role="${role}"><span class="role-label">${lib.esc(labels[role])}</span>
      <select class="input" name="role_${role}"><option value="">${missing.has(labels[role]) ? "Not exposed by this washer" : "—"}</option>${entities.map((e) => `<option value="${lib.esc(e.entity_id)}" ${roles[role] === e.entity_id ? "selected" : ""}>${lib.esc(e.name)}</option>`).join("")}</select>
      ${pick ? `<span class="role-entity">${lib.esc(pick.entity_id)}</span>` : ""}</label>`;
  };
  const order = Object.keys(labels);
  const filled = order.filter((r) => roles[r] || derived[r]);
  const unfilled = order.filter((r) => !roles[r] && !derived[r]);
  return `<form class="stack" data-submit="saveRoles" data-section="washer-roles">
    <span class="sub">Filled from ${lib.esc(det.device.name || "the device")}. Change any that are wrong.</span>
    ${filled.map(row).join("")}
    ${unfilled.length ? `<span class="sub" style="margin-top:6px" data-section="roles-missing">Not exposed by this washer: ${lib.esc(unfilled.map((r) => labels[r]).join(", "))}</span>${unfilled.map(row).join("")}` : ""}
    <button class="btn small" style="align-self:flex-start">Save roles</button></form>`;
}

function washerCard(ctx) {
  const { lib, data, state } = ctx;
  const w = data.washer || {};
  if (data.role === "member") return w.mode ? `<div class="card"><span class="sub">Washer: ${lib.esc(w.mode)}${w.combo ? " · washer-dryer" : ""}</span></div>` : "";
  const det = state.washerDetect;
  const roles = w.roles || {};
  const labels = w.role_labels || {};
  const entities = det ? det.entities : Object.values(roles).filter(Boolean).map((e) => ({ entity_id: e, name: e }));
  const redo = w.redetect || {};
  const linked = Boolean(w.device_id);
  const offline = w.offline_text ? `<div class="banner warn" data-section="washer-offline">${lib.esc(w.offline_text)}</div>
    ${(redo.devices || []).length || (redo.power_sensors || []).length ? `<div class="stack" data-section="redetect"><span class="sub">Found something new:</span>
      ${(redo.devices || []).map((d) => `<button type="button" class="btn block" data-act="pickWasher" data-device="${lib.esc(d.id)}">Re-detect: ${lib.esc(d.name || d.id)}</button>`).join("")}
      ${(redo.power_sensors || []).map((p) => `<button type="button" class="btn block" data-act="usePower" data-entity="${lib.esc(p.entity_id)}">Re-detect: use ${lib.esc(p.name)} (power)</button>`).join("")}</div>` : ""}` : "";
  // 1. The linked washer.
  const washer = `<div class="row wrap" data-section="washer-link"><span class="stack" style="gap:2px;flex:1 1 160px;min-width:0">
      <strong>${linked ? lib.esc(w.device_name || "Washer") : "No washer linked"}</strong>
      <span class="sub">${linked ? lib.esc(w.profile_name || "Generic") : "Link one to follow it and set its programs."}</span>
      ${linked && w.roles_text ? `<span class="sub" data-section="roles-summary">${lib.esc(w.roles_text)}</span>` : ""}</span>
      <button type="button" class="btn small" data-act="findWasher">${linked ? "Change" : "Find washer"}</button>
      ${linked ? `<button type="button" class="btn small" data-act="detectWasher" aria-expanded="${Boolean(det)}">${det ? "Hide roles" : "Roles"}</button>` : ""}</div>
    ${det && linked ? rolesForm(ctx, w, det, roles, labels, entities) : ""}`;
  // 2. The mode.
  const mode = `<div class="stack" style="gap:6px" data-section="washer-mode"><span class="sub">Follow loads with</span>
      <div class="chips wrap" role="radiogroup">${MODE_CHIPS.map(([m, label]) => `<button type="button" class="chip" role="radio" data-act="washerMode" data-mode="${m}" aria-checked="${w.mode === m}" aria-pressed="${w.mode === m}" ${m === "device" && !linked ? "disabled" : ""}>${label}</button>`).join("")}</div>
      <span class="hint" style="margin:0">${lib.esc(MODE_HELP[w.mode] || "")}</span></div>`;
  // 3. The options.
  const cands = w.power_candidates || [];
  const chosen = w.power_entity && !cands.some((c) => c.entity_id === w.power_entity)
    ? [{ entity_id: w.power_entity, name: w.power_entity, watts: null }] : [];
  const sensorLabel = (c) => `${c.name}${c.watts != null ? ` · ${c.watts} W` : ""} (${c.entity_id})`;
  const power = w.mode === "power" ? `<label class="field" data-section="power-sensor">Power sensor<select class="input" data-change="washerField" data-key="power_entity">
        <option value="">None</option>${[...chosen, ...cands].map((c) => `<option value="${lib.esc(c.entity_id)}" ${c.entity_id === w.power_entity ? "selected" : ""}>${lib.esc(sensorLabel(c))}</option>`).join("")}</select></label>
      ${cands.length ? "" : '<span class="hint" style="margin:0">No power sensors found yet.</span>'}
      ${w.power_entity ? `<div class="row wrap" data-section="power-levels">
        <label class="field">Running above (W)<input class="input" type="number" min="0.1" step="0.1" data-change="washerField" data-key="power_threshold" value="${lib.esc(w.power_threshold ?? 15)}"></label>
        <label class="field">Finished after quiet (min)<input class="input" type="number" min="1" max="60" step="1" data-change="washerField" data-key="power_quiet_minutes" value="${lib.esc(w.power_quiet_minutes ?? 5)}"></label>
        <label class="field">Drying draws above (W)<input class="input" type="number" min="10" step="10" data-change="washerField" data-key="power_dry_watts" value="${lib.esc(w.power_dry_watts ?? 700)}"></label></div>
        ${calibrationRow(ctx, w)}` : ""}
      <span class="hint" style="margin:0" data-section="power-help">Washer on a normal 120 V outlet: a power-monitoring smart plug rated for the load (15 A). On a 240 V circuit: a CT-clamp energy monitor or your panel's circuit sensor (for example SPAN). On a washer-dryer, a sustained draw above the drying level after the spin is taken as the dry phase.</span>` : "";
  const check = (key, label, { disabled = false, note = "" } = {}) => `<label class="check"${disabled ? ' aria-disabled="true"' : ""}><input type="checkbox" data-change="washerField" data-key="${key}" ${w[key] ? "checked" : ""} ${disabled ? "disabled" : ""}> ${label}${note ? ` <span class="sub">${note}</span>` : ""}</label>`;
  const needLink = linked ? {} : { disabled: true, note: "Link a washer first" };
  const options = `<div class="stack" style="gap:6px" data-section="washer-options">
      ${check("combo", "Washer-dryer (washes and dries in one drum)")}
      ${check("apply_settings", "Put the bin's settings on the washer", needLink)}
      ${data.role === "admin" || data.role === undefined ? check("remote_start", "Start it remotely when allowed", needLink) : ""}
      ${power}</div>`;
  return `<div class="card stack" data-section="washer">${offline}${washer}${mode}${options}
    ${w.status && w.status.phase ? `<span class="sub">Now: ${lib.esc(w.status.job || w.status.phase)}</span>` : ""}</div>`;
}

// v0.3.19: add, rename and delete closets and wash bins. Deleting one that
// holds garments asks where they go first, then confirms.
const BIN_COLORS = [[40, 40, 120], [232, 228, 216], [42, 157, 143], [192, 57, 43], [201, 160, 220], [244, 162, 97], [108, 117, 125], [29, 53, 87]];
const plural = (n) => `${n} garment${n === 1 ? "" : "s"}`;

function colorPicker(ctx, name, current) {
  const { lib } = ctx;
  const cur = (current || BIN_COLORS[0]).join(",");
  return `<div class="field">Color<div class="chips wrap" role="radiogroup" aria-label="Color">${BIN_COLORS.map((c) => `<label class="color-pick"><input type="radio" name="${name}" value="${c.join(",")}" ${c.join(",") === cur ? "checked" : ""}><span class="swatch big" style="background:${lib.rgb(c)}" aria-label="rgb(${c.join(", ")})"></span></label>`).join("")}
    ${BIN_COLORS.some((c) => c.join(",") === cur) ? "" : `<label class="color-pick"><input type="radio" name="${name}" value="${cur}" checked><span class="swatch big" style="background:${lib.rgb(current)}" aria-label="Current color"></span></label>`}</div></div>`;
}

// Where garments go when a closet or bin is deleted: a radio list, then a confirm step.
function deletePanel(ctx, { kind, item, others, extra, verb }) {
  const { lib, state } = ctx;
  const del = state.deleting || {};
  const n = item.usage;
  const choices = [...others.map((o) => [o.id, o.name, `${plural(o.usage)} now`]), ...(extra ? [extra] : [])];
  const chosen = del.to ?? choices[0]?.[0];
  const label = choices.find((c) => c[0] === chosen)?.[1] || "";
  if (del.confirm) {
    return `<div class="banner stack" data-section="${kind}-delete-confirm"><strong>Delete ${lib.esc(item.name)}?</strong>
      <span>${n ? `${plural(n)} ${verb} ${lib.esc(label)}, then ${lib.esc(item.name)} is deleted. ` : ""}This can't be undone.</span>
      <button type="button" class="btn danger block" data-act="confirmDelete" data-kind="${kind}" data-id="${lib.esc(item.id)}">${n ? "Move and delete" : "Delete"}</button>
      <button type="button" class="btn block" data-act="cancelDelete">Cancel</button></div>`;
  }
  const radios = n ? `<span><strong>${plural(n)} ${kind === "closet" ? "are in" : "wash in"} ${lib.esc(item.name)}.</strong> Choose where they go before it's deleted.</span>
    <div class="stack" style="gap:4px" role="radiogroup" aria-label="Move them to">${choices.map(([id, name, sub]) => `<label class="check"><input type="radio" name="move_to" data-change="pickMoveTo" value="${lib.esc(id)}" ${id === chosen ? "checked" : ""}> ${lib.esc(name)} <span class="sub">${lib.esc(sub)}</span></label>`).join("")}</div>` : "";
  return `<div class="stack" data-section="${kind}-delete">${radios}
    <button type="button" class="btn danger block" data-act="askDelete" data-to="${lib.esc(chosen ?? "")}">${n ? `Move ${n} and delete ${lib.esc(item.name)}` : `Delete ${lib.esc(item.name)}`}</button>
    <button type="button" class="btn block" data-act="cancelDelete">Cancel</button></div>`;
}

// v0.3.20 (closet_people): pick whose closet this is. It becomes their
// default closet ("Back to closet" from the standby pile puts clothes there).
function peoplePicker(ctx, c) {
  const { lib, data } = ctx;
  if (!Array.isArray(c.people)) return "";
  const people = data.persons || [];
  if (!people.length) return "";
  const elsewhere = (p) => (data.closets || []).find((o) => o.id !== c.id && (o.people || []).includes(p));
  return `<div class="stack" data-section="closet-people-picker"><strong>Whose closet</strong>
    <div class="chips wrap">${people.map((p) => {
      const on = (c.people || []).includes(p.entity_id);
      return `<button type="button" class="chip" data-act="toggleClosetPerson" data-closet="${lib.esc(c.id)}" data-person="${lib.esc(p.entity_id)}" aria-pressed="${on}">${lib.esc(p.name)}</button>`;
    }).join("")}</div>
    <span class="hint">Their default closet: Back to closet puts their clothes here.${people.some((p) => !(c.people || []).includes(p.entity_id) && elsewhere(p.entity_id)) ? " Picking someone moves them from their other closet." : ""}</span></div>`;
}

function closetRows(ctx, admin) {
  const { lib, state, data } = ctx;
  const list = data.closets || lib.closets().map((c) => ({ ...c, usage: 0 }));
  const rows = list.map((c) => {
    const open = state.closetEdit === c.id;
    // v0.3.20 (closet_people): whose default closet it is.
    const who = (c.people || []).map((p) => lib.esc(ctx.person(p)?.name || p)).join(", ");
    const inner = `<span class="zone-line"><span class="zone-name">${lib.esc(c.name)}${who ? `<span class="sub" data-section="closet-people"> · ${who}</span>` : ""}</span><span class="zone-count">${plural(c.usage)}</span>${admin ? `<span class="chev${open ? " open" : ""}" aria-hidden="true">${lib.ICON.chevron}</span>` : ""}</span>`;
    const deleting = state.deleting?.kind === "closet" && state.deleting.id === c.id;
    const others = list.filter((o) => o.id !== c.id);
    const form = open ? (deleting
      ? deletePanel(ctx, { kind: "closet", item: c, others, extra: ["", "Not put away", "clean, no closet"], verb: "move to" })
      : `<form class="stack" data-submit="renameCloset" data-closet="${lib.esc(c.id)}" data-section="closet-form">
        <label class="field">Name<input class="input" name="name" required maxlength="40" value="${lib.esc(c.name)}"></label>
        <span class="hint">Renaming changes the name everywhere. Garments stay put.</span>
        ${peoplePicker(ctx, c)}
        <div class="row"><button class="btn small">Save</button><span class="spacer"></span>
        ${list.length > 1 ? `<button type="button" class="btn small danger" data-act="startDelete" data-kind="closet" data-id="${lib.esc(c.id)}">Delete closet…</button>` : ""}</div></form>`) : "";
    return `<div class="zone-row${open ? " open" : ""}" data-section="closet-row">${admin
      ? `<button type="button" class="zone-btn" data-act="editCloset" data-closet="${lib.esc(c.id)}" aria-expanded="${open}">${inner}</button>`
      : `<div class="zone-btn">${inner}</div>`}${form}</div>`;
  }).join("");
  const add = !admin ? "" : state.closetEdit === "__new"
    ? `<form class="stack" data-submit="addCloset" data-section="closet-add"><label class="field">New closet<input class="input" name="name" required maxlength="40" placeholder="Hall closet" autofocus></label>
      <div class="row"><button type="button" class="btn small" data-act="editCloset" data-closet="__new">Cancel</button><span class="spacer"></span><button class="btn small primary">Add</button></div></form>`
    : `<button type="button" class="zone-btn add-row" data-act="editCloset" data-closet="__new"><span class="zone-line">${lib.ICON.add || "+"}<span class="zone-name">Add closet</span></span></button>`;
  return rows + add;
}

function binManage(ctx, z) {
  const { lib, state, data } = ctx;
  const deleting = state.deleting?.kind === "bin" && state.deleting.id === z.id;
  if (deleting) {
    const inWash = (data.garments || []).filter((g) => g.wash_bin === z.id && g.state === "in_wash").length;
    const item = { ...z, name: z.name };
    const panel = deletePanel(ctx, { kind: "bin", item, others: data.wash_bins.filter((o) => o.id !== z.id), verb: "move to" });
    return inWash ? panel.replace("Choose where they go", `${inWash} of them in the wash now. Choose where they go`) : panel;
  }
  return `<form class="stack" data-submit="saveBinName" data-zone="${z.id}" data-section="bin-name">
    <label class="field">Name<input class="input" name="name" required maxlength="40" value="${lib.esc(z.name)}"></label>
    ${colorPicker(ctx, "color", z.color)}
    <div class="row"><button class="btn small">Save name and color</button><span class="spacer"></span>
    ${data.wash_bins.length > 1 ? `<button type="button" class="btn small danger" data-act="startDelete" data-kind="bin" data-id="${z.id}">Delete wash bin…</button>` : ""}</div></form>`;
}

function binAdd(ctx) {
  const { lib, state, data } = ctx;
  if (state.zoneEdit !== "__new") {
    return `<button type="button" class="zone-btn add-row" data-act="editZone" data-zone="__new"><span class="zone-line">${lib.ICON.add || "+"}<span class="zone-name">Add wash bin</span></span></button>`;
  }
  return `<form class="stack" data-submit="addBin" data-section="bin-add">
    <label class="field">New wash bin<input class="input" name="name" required maxlength="40" placeholder="Towels" autofocus></label>
    ${colorPicker(ctx, "color", BIN_COLORS[5])}
    <label class="field">Washer settings: start from<select class="input" name="copy_from">${data.wash_bins.map((b) => `<option value="${b.id}">${lib.esc(b.name)}</option>`).join("")}</select></label>
    <span class="hint">The new bin copies the washer settings of the bin you pick. Change them after it's added.</span>
    <div class="row"><button type="button" class="btn small" data-act="editZone" data-zone="__new">Cancel</button><span class="spacer"></span><button class="btn small primary">Add</button></div></form>`;
}

export function render(ctx) {
  const { lib, data, state } = ctx;
  // v0.3.12: two-line rows (swatch, name, count, chevron / summary), the
  // whole row opens the settings; light only when one is assigned.
  const pale = (c) => !c || (0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]) > 225;
  const admin = data.role !== "member";
  const manage = admin && Array.isArray(data.closets);  // v0.3.19 server
  const zoneRows = (zones) => zones.map((z) => {
    const open = state.zoneEdit === z.id;
    const count = `${z.usage} garment${z.usage === 1 ? "" : "s"}`;
    const line2 = [z.summary, z.light_entity ? `Light: ${z.light_entity}` : ""].filter(Boolean).join(" · ");
    const inner = `<span class="zone-line"><span class="swatch${pale(z.color) ? " pale" : ""}" style="background:${lib.rgb(z.color)}"></span>
        <span class="zone-name">${lib.esc(z.name)}</span><span class="zone-count">${count}</span>${admin ? `<span class="chev${open ? " open" : ""}" aria-hidden="true">${lib.ICON.chevron}</span>` : ""}</span>
      ${line2 ? `<span class="zone-summary">${lib.esc(line2)}</span>` : ""}`;
    return `<div class="zone-row${open ? " open" : ""}" data-section="zone-row">${admin
      ? `<button type="button" class="zone-btn" data-act="editZone" data-zone="${z.id}" aria-expanded="${open}">${inner}</button>`
      : `<div class="zone-btn">${inner}</div>`}
      ${open ? `${z.type === "wash_bin" && manage ? binManage(ctx, z) : ""}${state.deleting?.id === z.id ? "" : zoneForm(ctx, z)}` : ""}</div>`;
  }).join("");
  const noLights = ![...data.wash_bins, ...data.dry_types].some((z) => z.light_entity);
  const stations = (data.station_health || []).map((s) => {
    const state = !s.configured ? ["unknown", "Not set up"] : s.online === true ? ["ok", "Online"] : s.online === false ? ["problem", "Offline"] : ["unknown", "Unknown"];
    return `<div class="health"><span>${lib.esc(lib.stationLabel(s.station))}</span>
      <span class="sub">Last tap ${lib.esc(lib.timeAgo(s.last_tap))}</span><span class="state ${state[0]}">${state[1]}</span></div>`;
  }).join("");
  const w = data.wardrobe || {};
  const owners = Object.entries(data.owners || {});
  return `<div class="page-head"><h1>Settings</h1>
</div>
    <div class="two-col">
      <section>
        ${manage || data.closets ? `<h2 class="section-label">Closets</h2><div class="card" data-section="closets">${closetRows(ctx, manage)}</div>` : ""}
        <h2 class="section-label">Wash bins</h2><div class="card">${zoneRows(data.wash_bins) || '<span class="hint">None</span>'}${manage ? binAdd(ctx) : ""}</div>
        <h2 class="section-label">Dry types</h2><div class="card">${zoneRows(data.dry_types) || '<span class="hint">None</span>'}</div>
        ${noLights ? '<p class="hint" data-section="no-lights">No lights are assigned. Add one to a wash bin or dry type in Settings → Devices &amp; services → Laundry Hub to light it up when sorting.</p>' : ""}
        <h2 class="section-label">Washer</h2>${washerCard(ctx)}
      </section>
      <section>
        <h2 class="section-label">Stations</h2><div class="card">${stations}</div>
        <h2 class="section-label">Wardrobe</h2><div class="card stack">
          ${data.unowned_garments ? `<div class="stack" data-section="stats-note"><span class="hint" style="margin:0">Stats sensors (worn in 90 days, unworn) are made for each person who owns a garment. ${data.unowned_garments} garment${data.unowned_garments === 1 ? " has" : "s have"} no owner yet.</span>
            ${data.role !== "member" ? `<div class="row wrap"><label class="field" style="flex:1 1 160px">Assign all to<select class="input">${(data.persons || []).map((p) => `<option value="${lib.esc(p.entity_id)}" ${p.entity_id === data.me ? "selected" : ""}>${lib.esc(p.name)}</option>`).join("")}</select></label>
              <button type="button" class="btn small primary" style="align-self:flex-end" data-act="assignAllUnowned">Assign all</button>
              <button type="button" class="btn small" style="align-self:flex-end" data-act="reviewUnowned">Review one by one</button></div>` : ""}</div>` : ""}
          <div class="kv"><span>Wardrobe catalog</span><span>${w.enabled ? "On" : "Off"}</span></div>
          ${w.enabled ? `<div class="kv"><span>AI descriptions</span><span>${w.ai_entity ? lib.esc(w.ai_entity) : "Not set"}</span></div>
            <p class="hint" style="margin:0">When describing a garment, its photos and details are sent to the AI provider you chose.</p>`
            : `<p class="hint" style="margin:0">Turn on Wardrobe in the integration options to add photos, purchase details and AI descriptions.</p>`}
        </div>
        ${w.enabled && data.purchases ? purchaseRow(ctx) : ""}
        ${owners.length ? `<h2 class="section-label">People</h2><div class="card stack">${owners.map(([id, s]) => `
          <form data-submit="saveOwner" data-owner="${lib.esc(id)}" class="row">
            <span class="avatar lg">${lib.esc(lib.initials(ctx.personName(id)))}</span>
            <label class="field" style="flex:1">${lib.esc(ctx.personName(id))}: name for “work”
              <input class="input" name="work_label" maxlength="30" value="${lib.esc(s.work_label)}"></label>
            <button class="btn" style="align-self:flex-end">Save</button></form>`).join("")}</div>` : ""}
        ${owners.length && w.enabled ? `<h2 class="section-label">Days &amp; suggestions</h2>${weatherCard(ctx)}${owners.map(([id, s]) => scheduleForm(ctx, id, s)).join("")}` : ""}
        ${owners.length ? `<h2 class="section-label">Wear &amp; fit</h2>${owners.map(([id, s]) => wearFitForm(ctx, id, s)).join("")}` : ""}
        <h2 class="section-label">Care rules</h2><div class="card stack" data-section="care-rules">${(data.care_rules || []).length ? data.care_rules.map((r) => `<div class="row"><span style="flex:1">${lib.esc(r.text)}</span><span class="sub">${r.uses}×</span>
          ${data.role !== "member" ? `<button type="button" class="link" data-act="deleteCareRule" data-rule="${lib.esc(r.id)}">Delete</button>` : ""}</div>`).join("")
          : `<span class="hint" style="margin:0">When you change a suggested wash bin or dry type, Laundry Hub remembers it for similar garments. Those rules show up here.</span>`}</div>
        <h2 class="section-label">About</h2><div class="card stack" data-section="about">
          <span>Laundry Hub ${lib.esc(data.version || "")}</span>
          <a class="link" href="https://github.com/thermitehash/ha-laundry-hub/blob/main/PRIVACY.md" target="_blank" rel="noopener noreferrer">Privacy policy</a>
          <a class="link" href="https://github.com/thermitehash/ha-laundry-hub/issues" target="_blank" rel="noopener noreferrer">Help and bug reports</a></div>
      </section>
    </div>`;
}

export const actions = {
  async reclassify(ctx) {
    ctx.state.busy = { ...(ctx.state.busy || {}), reclassify: true };
    ctx.render();
    const res = await ctx.ws("purchases/reclassify", {});
    ctx.state.busy = { ...(ctx.state.busy || {}), reclassify: false };
    if (res) ctx.toast(res.classified ? "Old cards reclassified" : "The AI is still unavailable");
    ctx.reload();
  },
  async cleanupSeen(ctx) {
    if (await ctx.ws("purchases/cleanup_seen", {})) ctx.reload();
  },
  async retryUnreadable(ctx) {
    ctx.state.busy = { ...(ctx.state.busy || {}), retry: true };
    ctx.render();
    const res = await ctx.ws("purchases/retry_unreadable", {});
    ctx.state.busy = { ...(ctx.state.busy || {}), retry: false };
    if (res) ctx.toast(`Read ${res.retried} email(s) again: ${res.new_cards || 0} new card(s)`);
    ctx.reload();
  },
  openConfig: (ctx) => ctx.navigate(CONFIG_PATH),
  editZone: (ctx, el) => ctx.update({ zoneEdit: ctx.state.zoneEdit === el.dataset.zone ? null : el.dataset.zone, deleting: null }),
  // v0.3.19: closets and wash bins.
  async toggleClosetPerson(ctx, el) {
    const c = (ctx.data.closets || []).find((x) => x.id === el.dataset.closet);
    if (!c) return;
    const now = c.people || [];
    const p = el.dataset.person;
    const people = now.includes(p) ? now.filter((x) => x !== p) : [...now, p];
    const res = await ctx.ws("closet/assign", { closet_id: c.id, people });
    if (res) { ctx.toast(people.includes(p) ? `${ctx.person(p)?.name || p}'s closet` : "Removed"); ctx.reload(); }
  },
  editCloset: (ctx, el) => ctx.update({ closetEdit: ctx.state.closetEdit === el.dataset.closet ? null : el.dataset.closet, deleting: null }),
  async addCloset(ctx, form) {
    const name = new FormData(form).get("name").toString().trim();
    const res = await ctx.ws("closet/create", { name });
    if (res) { ctx.state.closetEdit = null; ctx.toast(`${res.name} added`); ctx.reload(); }
  },
  async renameCloset(ctx, form) {
    const name = new FormData(form).get("name").toString().trim();
    const res = await ctx.ws("closet/rename", { closet_id: form.dataset.closet, name });
    if (res) { ctx.state.closetEdit = null; ctx.toast("Renamed"); ctx.reload(); }
  },
  async addBin(ctx, form) {
    const fd = new FormData(form);
    const color = fd.get("color").toString().split(",").map(Number);
    const res = await ctx.ws("zone/create", { zone_type: "wash_bin", name: fd.get("name").toString().trim(), color, copy_from: fd.get("copy_from") || null });
    if (res) { ctx.state.zoneEdit = null; ctx.toast("Wash bin added"); setTimeout(() => ctx.reload(), 1500); }
  },
  async saveBinName(ctx, form) {
    const fd = new FormData(form);
    const color = fd.get("color").toString().split(",").map(Number);
    const res = await ctx.ws("zone/update", { zone_id: form.dataset.zone, name: fd.get("name").toString().trim(), color });
    if (res) { ctx.state.zoneEdit = null; ctx.toast("Saved"); setTimeout(() => ctx.reload(), 1500); }
  },
  startDelete: (ctx, el) => ctx.update({ deleting: { kind: el.dataset.kind, id: el.dataset.id } }),
  cancelDelete: (ctx) => ctx.update({ deleting: null }),
  pickMoveTo: (ctx, el) => ctx.update({ deleting: { ...ctx.state.deleting, to: el.value } }),
  askDelete: (ctx, el) => ctx.update({ deleting: { ...ctx.state.deleting, to: el.dataset.to, confirm: true } }),
  async confirmDelete(ctx, el) {
    const del = ctx.state.deleting || {};
    const to = del.to ?? "";
    if (el.dataset.kind === "closet") {
      const res = await ctx.ws("closet/delete", { closet_id: el.dataset.id, move_to: to });
      if (res) { ctx.state.deleting = null; ctx.state.closetEdit = null; ctx.toast(res.moved ? `Moved ${plural(res.moved)} and deleted the closet` : "Closet deleted"); ctx.reload(); }
    } else {
      const res = await ctx.ws("zone/remove", { zone_id: el.dataset.id, move_to: to || null });
      if (res) { ctx.state.deleting = null; ctx.state.zoneEdit = null; ctx.toast("Wash bin deleted"); setTimeout(() => ctx.reload(), 1500); }
    }
  },
  async saveZone(ctx, form) {
    const fd = new FormData(form);
    const settings = {};
    const text = (n) => (fd.get(n) ?? "").toString().trim();
    const fields = form.dataset.kind === "wash_bin"
      ? ["cycle", "water_temperature", "spin", "soil", "detergent", "softener", "notes"]
      : ["method", "cycle", "heat", "dryness", "instructions"];
    for (const f of fields) settings[f] = text(f);
    if (form.dataset.kind === "wash_bin") {
      settings.cycle_minutes = Number(text("cycle_minutes")) || 60;
      for (const f of ["bubble_soak", "extra_rinse", "wrinkle_prevent"]) settings[f] = fd.has(f);
    } else {
      settings.minutes = text("minutes") ? Number(text("minutes")) : null;
    }
    if (await ctx.ws("zone/settings", { zone_id: form.dataset.zone, settings })) { ctx.state.zoneEdit = null; ctx.toast("Settings saved"); ctx.reload(); }
  },
  async washerField(ctx, el) {
    const key = el.dataset.key;
    let value;
    if (el.type === "checkbox") value = el.checked;
    else if (el.type === "number") value = Number(el.value);
    else value = el.value || null;
    if (el.type === "number" && !(value > 0)) { ctx.toast("Enter a number", true); return; }
    if (await ctx.ws("washer/config", { [key]: value })) { ctx.toast("Saved"); ctx.reload(); }
  },
  async washerMode(ctx, el) {
    if (await ctx.ws("washer/config", { mode: el.dataset.mode })) { ctx.toast("Saved"); ctx.reload(); }
  },
  async findWasher(ctx) {
    ctx.update({ sheet: { kind: "washerFind", busy: true } });
    try {
      const res = await ctx.hass.callWS({ type: "laundry_hub/washer/devices" });
      ctx.update({ sheet: { kind: "washerFind", devices: res.devices || [], others: res.others || [], reason: res.reason } });
    } catch (err) {
      console.error("Laundry Hub: washer search failed", err);
      ctx.update({ sheet: { kind: "washerFind", error: ctx.lib.errorText(err) } });
    }
  },
  toggleOtherWashers(ctx) {
    ctx.update({ sheet: { ...ctx.state.sheet, showOthers: !ctx.state.sheet.showOthers } });
  },
  async useManual(ctx) {
    ctx.state.sheet = null;
    if (await ctx.ws("washer/config", { mode: "manual" })) { ctx.toast("Using Manual mode"); ctx.reload(); }
  },
  async pickWasher(ctx, el) {
    ctx.state.sheet = null;
    const res = await ctx.ws("washer/config", { device_id: el.dataset.device, mode: "device" });
    if (!res) return;
    ctx.state.washerDetect = null;  // v0.3.13: roles stay behind the Roles button
    ctx.toast(`Linked ${res.device_name || "the washer"} (${res.profile_name || "Generic"})`);
    ctx.reload();
  },
  async calibrate(ctx, el) {
    const res = await ctx.ws("washer/calibrate", { action: el.dataset.step });
    if (!res) return;
    ctx.toast({ start: "The next load's drying will be measured", apply: "Drying level saved", discard: "Discarded", cancel: "Calibration canceled", from_load: "Measured from this load" }[el.dataset.step] || "Done");
    ctx.reload();
  },
  async usePower(ctx, el) {
    if (await ctx.ws("washer/config", { mode: "power", power_entity: el.dataset.entity })) { ctx.toast("Using the power sensor"); ctx.reload(); }
  },
  async detectWasher(ctx) {
    if (ctx.state.washerDetect) { ctx.update({ washerDetect: null }); return; }
    const det = await ctx.ws("washer/detect", { device_id: ctx.data.washer.device_id });
    if (det) ctx.update({ washerDetect: det });
  },
  async saveRoles(ctx, form) {
    const fd = new FormData(form);
    const roles = {};
    for (const [k, v] of fd.entries()) if (k.startsWith("role_")) roles[k.slice(5)] = v || null;
    if (await ctx.ws("washer/config", { roles })) { ctx.toast("Roles saved"); ctx.reload(); }
  },
  async assignAllUnowned(ctx, el) {
    const owner = el.closest("[data-section=stats-note]")?.querySelector("select")?.value;
    if (!owner) return;
    const n = ctx.data.unowned_garments;
    if (!window.confirm(`Give all ${n} garments without an owner to ${ctx.personName(owner)}?`)) return;
    const res = await ctx.ws("garment/assign_unowned", { owner });
    if (res) { ctx.toast(`${res.updated} garments assigned`); ctx.reload(); }
  },
  reviewUnowned(ctx) {
    const base = { owner: ["__none"], location: [], bin: [], needsPhoto: false, needsReview: false, tax: {}, q: "" };
    ctx.state.filters = { ...ctx.state.filters, ...base };
    ctx.go("closet");
  },
  async deleteCareRule(ctx, el) {
    if (!window.confirm("Forget this care rule?")) return;
    if (await ctx.ws("care/rule_delete", { rule_id: el.dataset.rule })) { ctx.toast("Rule deleted"); ctx.reload(); }
  },
  async saveSchedule(ctx, form) {
    const fd = new FormData(form);
    const text = (n) => (fd.get(n) || "").toString().trim();
    const week = {};
    for (const [d] of DAYS) week[d] = text(`week_${d}`) || "off";
    const pattern = text("rotation").split(/[\s,]+/).map((x) => x.toLowerCase()).filter(Boolean);
    const valid = ["work", "off", "uniform", "away"];
    if (pattern.some((p) => !valid.includes(p))) { ctx.toast("Rotation days are work, off, uniform or away", true); return; }
    const schedule = {
      source: text("source") || "schedule",
      calendar: text("calendar") || null,
      week,
      rotation: pattern.length ? { anchor: text("anchor") || new Date().toISOString().slice(0, 10), pattern } : null,
      shift_start: text("shift_start") || "07:00",
      shift_hours: Number(text("shift_hours")) || 12,
      uniform: fd.has("uniform"),
      deliver: text("deliver") || "off",
      morning: text("morning") || "07:00",
      evening: text("evening") || "21:00",
    };
    if (text("override_day") && text("override_type")) schedule.overrides = { [text("override_day")]: text("override_type") };
    if (await ctx.ws("owner/settings", { owner: form.dataset.owner, schedule })) { ctx.toast("Saved"); ctx.reload(); }
  },
  async removeOverride(ctx, el) {
    const schedule = { overrides: { [el.dataset.day]: null } };
    if (await ctx.ws("owner/settings", { owner: el.dataset.owner, schedule })) ctx.reload();
  },
  async saveWearFit(ctx, form) {
    const fd = new FormData(form);
    const measurements = {};
    for (const key of ["chest", "waist", "hips", "inseam", "height"]) {
      const v = (fd.get(`m_${key}`) || "").toString().trim();
      measurements[key] = v ? Number(v) : null;
    }
    const text = (name) => (fd.get(name) || "").toString().trim() || null;
    const payload = {
      owner: form.dataset.owner,
      fit_enabled: fd.has("fit_enabled"),
      child: fd.has("child"),
      show_fit_scores: fd.has("show_fit_scores"),
      measurements,
      notify: text("notify"),
      pile_reminder: { enabled: fd.has("pile_enabled"), time: text("pile_time") || "20:00" },
    };
    if (!fd.has("child")) payload.weight_entity = text("weight_entity");
    if (await ctx.ws("owner/settings", payload)) { ctx.toast("Saved"); ctx.reload(); }
  },
  async saveOwner(ctx, form) {
    const label = new FormData(form).get("work_label").toString().trim();
    if (await ctx.ws("owner/update", { owner: form.dataset.owner, work_label: label })) ctx.toast("Saved");
  },
};
