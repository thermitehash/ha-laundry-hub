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
    <label class="field">Weight sensor (optional)<input class="input" name="weight_entity" placeholder="sensor.weight" value="${lib.esc(s.weight_entity || "")}" ${s.child ? "disabled" : ""}></label>
    <details class="more"><summary>Body measurements (optional, cm)</summary><div class="row wrap">${num("chest", "Chest")}${num("waist", "Waist")}${num("hips", "Hips")}${num("inseam", "Inseam")}${num("height", "Height")}</div></details>
    <label class="field">Notify (for questions and reminders)<input class="input" name="notify" placeholder="notify.mobile_app_phone" value="${lib.esc(s.notify || "")}"></label>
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
    <label class="field">Calendar<input class="input" name="calendar" placeholder="calendar.work" value="${lib.esc(c.calendar || "")}"></label>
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

export function render(ctx) {
  const { lib, data } = ctx;
  const zoneRows = (zones) => zones.map((z) => `
    <div class="health"><span class="dot" style="background:${lib.rgb(z.color)}"></span><span>${lib.esc(z.name)}</span>
      <span class="state unknown">${z.light_entity ? lib.esc(z.light_entity) : "No light"} · ${z.usage} garment${z.usage === 1 ? "" : "s"}</span></div>`).join("");
  const stations = (data.station_health || []).map((s) => {
    const state = !s.configured ? ["unknown", "Not set up"] : s.online === true ? ["ok", "Online"] : s.online === false ? ["problem", "Offline"] : ["unknown", "Unknown"];
    return `<div class="health"><span>${lib.esc(lib.stationLabel(s.station))}</span>
      <span class="sub">Last tap ${lib.esc(lib.timeAgo(s.last_tap))}</span><span class="state ${state[0]}">${state[1]}</span></div>`;
  }).join("");
  const w = data.wardrobe || {};
  const owners = Object.entries(data.owners || {});
  return `<div class="page-head"><h1>Settings</h1>
      <a class="btn" href="${CONFIG_PATH}" data-act="openConfig">Change in HA</a></div>
    <div class="two-col">
      <section>
        <h2 class="section-label">Wash bins</h2><div class="card">${zoneRows(data.wash_bins) || '<span class="hint">None</span>'}</div>
        <h2 class="section-label">Dry types</h2><div class="card">${zoneRows(data.dry_types) || '<span class="hint">None</span>'}</div>
      </section>
      <section>
        <h2 class="section-label">Stations</h2><div class="card">${stations}</div>
        <h2 class="section-label">Wardrobe</h2><div class="card stack">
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
        <p class="hint">Laundry Hub ${lib.esc(data.version || "")}</p>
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
