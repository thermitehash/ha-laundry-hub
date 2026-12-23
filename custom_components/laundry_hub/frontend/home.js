// Home: overview tiles per closet and wash bin, drying, missing. Tiles drill into Closet.

const active = (g) => (g.lifecycle || "active") === "active";

function thumbs(ctx, items) {
  const { lib } = ctx;
  const shown = items.slice(0, 3);
  const more = items.length - shown.length;
  return `<div class="thumbs">${shown.map((g) => {
    const url = lib.coverThumb(g);
    const bin = ctx.zone(g.wash_bin);
    return `<div class="thumb">${url ? `<img src="${lib.esc(url)}" alt="" loading="lazy">` : lib.tile(g, bin)}</div>`;
  }).join("")}${more > 0 ? `<div class="thumb more">+${more}</div>` : ""}</div>`;
}

function tileBtn(ctx, { name, count, items, strip, filters, hint }) {
  const { lib } = ctx;
  return `<button type="button" class="tile" data-act="drill" data-filters='${lib.esc(JSON.stringify(filters))}'>
    ${strip ? `<span class="strip" style="background:${strip}" aria-hidden="true"></span>` : ""}
    <span class="tile-head"><span class="tile-name">${lib.esc(name)}</span><span class="tile-count">${count}</span></span>
    ${items.length ? thumbs(ctx, items) : `<span class="hint">${lib.esc(hint || "Empty")}</span>`}
  </button>`;
}

// v0.2.8: Purchases is easy to find: a top card whenever new cards wait.
function purchasesCard(ctx) {
  const { lib, data } = ctx;
  if (!ctx.wardrobe) return "";
  const cards = lib.unmatchedCards(data);
  if (!cards.length) return "";
  const shown = cards.slice(0, 3).map((c) => {
    const url = c.photo_urls?.[0]?.thumb;
    return `<div class="thumb">${url ? `<img src="${lib.esc(url)}" alt="" loading="lazy">` : `<span aria-hidden="true">${lib.esc(lib.initials(c.name))}</span>`}</div>`;
  }).join("");
  return `<button type="button" class="card attention purchases-card" data-act="openPurchases" data-section="purchases-card">
      <span style="flex:1;display:flex;flex-direction:column;gap:6px"><strong>Purchases · ${cards.length} to review</strong>
      <div class="thumbs">${shown}</div></span>${lib.ICON.chevron}</button>`;
}

// v0.3.1: today's suggestions for one person (members: themselves).
const DAY_LABEL = { work: "Work day", off: "Day off", uniform: "Uniform day", away: "Away" };
const CONTEXTS = [["auto", "Today"], ["occasion", "Occasion"], ["athletic", "Athletic"]];

function suggestOwner(ctx) {
  const owners = Object.keys(ctx.data.owners || {});
  return owners.includes(ctx.state.suggestOwner) ? ctx.state.suggestOwner : owners[0] || null;
}

function itemThumbs(ctx, items) {
  const { lib } = ctx;
  return items.map((g) => {
    const url = lib.coverThumb(g);
    return `<button type="button" class="thumb" data-act="openGarment" data-id="${g.id}" aria-label="${lib.esc(g.name)}">${url ? `<img src="${lib.esc(url)}" alt="" loading="lazy">` : `<span aria-hidden="true">${lib.esc(lib.initials(g.name))}</span>`}</button>`;
  }).join("");
}

const firstName = (ctx, owner) => String(ctx.personName(owner)).split(/\s+/)[0];

// v0.3.28: pick what a person has on: the Standby pile first, then the closet.
const WEAR_ROWS = 60; // per group; search finds the rest
export function wearingSheet(ctx) {
  const { lib, data, state } = ctx;
  const { owner, picked } = state.sheet;
  const mine = owner === data.me || Object.keys(data.owners || {}).length < 2;
  const q = (state.sheet.q || "").toLowerCase().trim();
  const garments = data.garments.filter((g) => active(g) && g.owner === owner
    && (!q || `${g.name} ${g.brand || ""} ${g.description?.type || ""} ${g.description?.subtype || ""}`.toLowerCase().includes(q)));
  garments.sort((a, b) => a.name.localeCompare(b.name));
  const where = (g) => (g.state === "put_away" ? (lib.isCloset(g.location) ? lib.closetName(g.location) : g.location === "laundry" ? lib.LOCATION_LABEL.laundry : "Clean") : lib.LOCATION_LABEL[g.state] || "");
  const row = (g, sub) => {
    const url = lib.coverThumb(g);
    const on = picked.includes(g.id);
    return `<button type="button" class="pick-row wear-row" data-act="wearingToggle" data-id="${g.id}" aria-pressed="${on}">
      <span class="avatar">${url ? `<img src="${lib.esc(url)}" alt="" loading="lazy" style="width:100%;height:100%;object-fit:cover;border-radius:inherit">` : lib.esc(lib.initials(g.name))}</span>
      <span style="flex:1;text-align:left;min-width:0">${lib.esc(g.name)}${sub ? `<br><span class="sub">${lib.esc(sub)}</span>` : ""}</span>
      <span class="wear-check" aria-hidden="true">${on ? lib.ICON.check : ""}</span></button>`;
  };
  const group = (id, title, list, sub) => (list.length ? `<h3 class="section-label">${title}</h3><div class="stack" data-section="wear-${id}">${list.slice(0, WEAR_ROWS).map((g) => row(g, sub ? where(g) : "")).join("")}${list.length > WEAR_ROWS ? `<span class="hint">${list.length - WEAR_ROWS} more: search by name.</span>` : ""}</div>` : "");
  // v0.3.31: what's on now isn't on the pile.
  const on = garments.filter((g) => g.flow === "wearing");
  const pile = garments.filter((g) => g.state === "wearing" && g.flow !== "wearing");
  const closet = garments.filter((g) => g.state === "put_away");
  const rest = garments.filter((g) => g.state !== "wearing" && g.state !== "put_away");
  const n = picked.length;
  const had = (data.wearing || {})[owner];
  return `<div class="sheet-head"><h2>${mine ? "What are you wearing?" : `What is ${lib.esc(firstName(ctx, owner))} wearing?`}</h2><button type="button" class="icon-btn plain" data-act="closeSheet" aria-label="Close">${lib.ICON.close}</button></div>
    <span class="hint" style="margin:0">The outfit card shows this until midnight.</span>
    <label class="search">${lib.ICON.search}<span class="sr-only">Search garments</span>
      <input type="search" data-input="matchSearch" data-keep="matchSearch" placeholder="Search garments" value="${lib.esc(state.sheet.q || "")}"></label>
    ${group("on", "Wearing now", on, false)}${group("pile", "Standby pile", pile, false)}${group("closet", "Closet", closet, true)}${group("rest", "Somewhere else", rest, true)}
    ${garments.length ? "" : `<span class="hint">No garments found.</span>`}
    <div class="wear-foot row"><button type="button" class="btn primary" style="flex:1" data-act="wearingSave" ${n ? "" : "disabled"}>${n ? `Wearing ${n === 1 ? "this" : `these ${n}`}` : "Pick what's on"}</button>
      ${had ? `<button type="button" class="btn" data-act="wearingClear">Clear</button>` : ""}</div>`;
}

// Start from what's on now, else today's chosen outfit.
export function openWearing(ctx, owner) {
  const chosen = ((ctx.data.suggestions || {})[owner]?.outfits || []).find((o) => o.response === "wear");
  const start = (ctx.data.wearing || {})[owner]?.garment_ids || chosen?.garment_ids || [];
  ctx.update({ sheet: { kind: "wearing", owner, q: "", picked: start.filter((id) => ctx.garment(id)) } });
}

async function saveWearing(ctx, ids) {
  const { owner } = ctx.state.sheet;
  const res = await ctx.ws("wearing/set", { owner, garment_ids: ids });
  if (!res) return;
  ctx.state.sheet = null;
  ctx.state.showIdeas = false;
  ctx.toast(ids.length ? "The outfit card shows what's on" : "Back to suggestions");
  ctx.reload();
}

function outfitRow(ctx, owner, o) {
  const { lib } = ctx;
  const items = o.garment_ids.map((id) => ctx.garment(id)).filter(Boolean);
  const thumbs = itemThumbs(ctx, items);
  const done = o.response ? `<span class="sub">${o.response === "skip" ? "Skipped" : "Chosen"}</span>` : `
      <button type="button" class="btn small" data-act="suggestRespond" data-owner="${lib.esc(owner)}" data-outfit="${o.id}" data-response="wear">Wear this</button>
      <button type="button" class="btn small" data-act="suggestRespond" data-owner="${lib.esc(owner)}" data-outfit="${o.id}" data-response="skip">Skip</button>`;
  return `<div class="outfit stack" data-outfit="${o.id}"><div class="thumbs">${thumbs}</div>
    <span>${lib.esc(items.map((g) => g.name).join(" + "))}${o.wildcard ? ' <span class="chip static small">Wildcard</span>' : ""}</span>
    ${o.note ? `<span class="sub">${lib.esc(o.note)}</span>` : ""}
    <div class="row wrap">${done}</div></div>`;
}

function todayCard(ctx) {
  const { lib, data, state } = ctx;
  if (!data.wardrobe?.enabled) return "";
  const owner = suggestOwner(ctx);
  if (!owner) return "";
  const answer = (data.suggestions || {})[owner];
  const owners = Object.keys(data.owners || {});
  const who = owners.length > 1 ? `<div class="chips">${owners.map((o) => `<button type="button" class="chip" data-act="suggestWho" data-owner="${lib.esc(o)}" aria-pressed="${o === owner}">${lib.esc(ctx.personName(o))}</button>`).join("")}</div>` : "";
  const w = answer?.weather;
  const temps = w && w.high_c != null && w.low_c != null && w.high_c !== w.low_c ? `${Math.round(w.low_c)}–${Math.round(w.high_c)}°C` : w && w.temperature_c != null ? `${Math.round(w.temperature_c)}°C` : "";
  const head = answer ? `${DAY_LABEL[answer.day_type] || answer.day_type}${temps ? ` · ${temps}${w.rain ? ", rain" : ""}` : ""}${answer.anchor ? ` · with ${lib.esc(ctx.garment(answer.anchor)?.name || "")}` : ""}` : "Nothing suggested yet";
  const details = answer?.window_label ? `<span class="sub" data-section="window">${lib.esc(answer.window_label)}${w?.source === "current" ? " · current conditions (no forecast)" : ""}</span>` : "";
  // v0.3.28: what you're wearing replaces the suggestions until midnight.
  const worn = (data.wearing || {})[owner];
  if (worn && !state.showIdeas) {
    const items = worn.garment_ids.map((id) => ctx.garment(id)).filter(Boolean);
    return `<div class="card stack" data-section="today">${who}
      <div class="row"><strong style="flex:1">${lib.ICON.check} Wearing today</strong></div>
      <div class="outfit stack" data-section="wearing"><div class="thumbs wrap">${itemThumbs(ctx, items)}</div>
        <span>${lib.esc(items.map((g) => g.name).join(" + "))}</span></div>
      <div class="row wrap"><button type="button" class="btn small primary" data-act="wearingPick" data-owner="${lib.esc(owner)}">Change</button>
        <button type="button" class="btn small" data-act="wearingIdeas" data-show="1">Show suggestions</button></div></div>`;
  }
  const outfits = answer?.outfits?.length ? answer.outfits.map((o) => outfitRow(ctx, owner, o)).join("")
    : answer ? `<span class="hint">Nothing suitable is clean right now.</span>` : "";
  const busy = state.busy?.suggest;
  const wearBtn = worn ? `<button type="button" class="btn small" data-act="wearingIdeas">Back to what I'm wearing</button>`
    : `<button type="button" class="btn small" data-act="wearingPick" data-owner="${lib.esc(owner)}">${owner === data.me || owners.length < 2 ? "Pick what I'm wearing" : `Pick what ${lib.esc(firstName(ctx, owner))} is wearing`}</button>`;
  return `<div class="card stack" data-section="today">${who}
    <div class="row"><strong style="flex:1">${head}</strong></div>${details}${outfits}
    <div class="row wrap">${wearBtn}</div>
    <div class="row wrap">${CONTEXTS.map(([c, label]) => `<button type="button" class="btn small ${c === "auto" ? "primary" : ""}" data-act="suggest" data-owner="${lib.esc(owner)}" data-context="${c}" ${busy ? "disabled" : ""}>${busy === c ? "Thinking…" : c === "auto" ? (answer ? "Suggest again" : "Suggest an outfit") : label}</button>`).join("")}</div></div>`;
}

function stillWantCards(ctx, garments) {
  const { lib } = ctx;
  return garments.filter((g) => g.still_want).slice(0, 2).map((g) => `<div class="card stack" data-section="still-want">
    <strong>Still want the ${lib.esc(g.name)}?</strong>
    <span class="sub">Skipped ${g.still_want.skips} times and not worn in ${g.still_want.eligible_days} days.</span>
    <div class="row wrap">${[["keep", "Keep"], ["store", "Store"], ["donate", "Donate"], ["sell", "Sell"]].map(([c, label]) => `<button type="button" class="btn small" data-act="stillWant" data-garment="${g.id}" data-choice="${c}">${label}</button>`).join("")}</div></div>`).join("");
}

// v0.3.8: "Wash a bin": the plan (wash settings, split by dry type) and the load.
const PHASE_LABEL = { washing: "Washing", drying: "Drying", done: "Done" };
const hhmm = (iso) => (iso ? new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "");

function refThumbs(ctx, refs) {
  const { lib, data } = ctx;
  return `<div class="row wrap" style="gap:6px">${refs.map((r) => {
    const g = data.garments.find((x) => x.id === r.id);
    const url = r.photo_url || (g ? lib.coverThumb(g) : null);
    return `<span class="chip small" title="${lib.esc(r.name)}">${url ? `<img src="${lib.esc(url)}" alt="" style="width:22px;height:22px;object-fit:cover;border-radius:6px">` : ""}${lib.esc(r.name)}${r.suggested ? ' <span class="sub">(suggested)</span>' : ""}</span>`;
  }).join("")}</div>`;
}

// v0.3.9: the washer dropped off: settings become steps to do by hand.
function offlineBanner(ctx) {
  const w = ctx.data.washer || {};
  return w.offline_text ? `<div class="banner warn" data-section="washer-offline">${ctx.lib.esc(w.offline_text)}</div>` : "";
}

function planBody(ctx, plan) {
  const { lib, data } = ctx;
  const manual = (data.washer || {}).mode !== "device";
  const steps = (plan.instructions || []).length && manual
    ? `<ul class="steps" data-section="wash-steps">${plan.instructions.map((l) => `<li>${lib.esc(l)}</li>`).join("")}</ul>` : "";
  const m = plan.machine;
  const t = plan.take_out;
  return `${offlineBanner(ctx)}<span class="sub" data-section="wash-settings">${lib.esc(plan.wash_summary)} · about ${plan.cycle_minutes} min</span>${steps}
    ${plan.notes ? `<span class="hint" style="margin:0">${lib.esc(plan.notes)}</span>` : ""}
    ${m.count ? `<strong>${lib.esc(m.text)}</strong>${m.reason ? `<span class="sub">${lib.esc(m.reason)}</span>` : ""}${m.by_hand ? `<span class="banner" data-section="dry-by-hand">${lib.esc(m.hand_text)} (this washer can't take drying settings)</span>` : ""}${refThumbs(ctx, m.garments)}` : ""}
    ${t.count ? `<strong>${lib.esc(t.text)}</strong>${t.groups.map((g) => `<span class="sub">${lib.esc(g.name)} (${g.count}): ${lib.esc(g.instructions)}</span>${refThumbs(ctx, g.garments)}`).join("")}` : ""}
    ${plan.suggested ? `<span class="hint" style="margin:0">${plan.suggested} with care still suggested</span>` : ""}`;
}

function washCard(ctx, inWash) {
  const { lib, data, state } = ctx;
  const load = data.load;
  if (load && load.phase !== "done") {
    const machine = load.machine || [];
    const take = load.take_out || [];
    const ends = load.phase === "washing" ? load.wash_ends : load.ends;
    return `<div class="card stack" data-section="load">
      <div class="row"><strong style="flex:1">${lib.esc(load.name)} · ${PHASE_LABEL[load.phase] || load.phase}</strong>
        ${ends ? `<span class="sub">until about ${lib.esc(hhmm(ends))}</span>` : ""}</div>
      <span class="sub">${load.mode === "manual" ? "Timer" : load.mode === "power" ? "Power sensor" : "Following the washer"}${load.combo ? " · washer-dryer" : ""}</span>
      ${machine.length ? `<span class="sub">Dry in machine: ${machine.length}${load.dry && load.dry.label ? ` (${lib.esc(load.dry.label)})` : ""}${load.dry && load.dry.reason ? ` · ${lib.esc(load.dry.reason)}` : ""}</span>${load.dry && load.dry.by_hand && !load.dry.hand_done ? `<span class="banner row wrap" data-section="dry-by-hand"><span style="flex:1 1 180px">${lib.esc(load.dry.hand_text)} (this washer can't take drying settings)</span><button type="button" class="btn small" data-act="drySet">Done, I set it</button></span>` : ""}${refThumbs(ctx, machine)}` : ""}
      ${take.length ? `<span class="sub">Take out before drying: ${take.length}${load.take_out_text ? ` — ${lib.esc(load.take_out_text)}` : ""}</span>${refThumbs(ctx, take)}` : ""}
      ${offlineBanner(ctx)}
      <div class="row wrap">
        ${load.can_pause ? `<button type="button" class="btn small" data-act="loadPause">Pause washer</button>` : ""}
        ${load.can_resume ? `<button type="button" class="btn small primary" data-act="loadPause" data-resume="1">Resume</button>` : ""}
        ${load.phase === "washing" && machine.length ? `<button type="button" class="btn small" data-act="loadDone" data-step="wash">Wash done</button>` : ""}
        <button type="button" class="btn small primary" data-act="loadDone" data-step="all">Load done</button>
        <button type="button" class="link" data-act="loadCancel">Cancel</button></div></div>`;
  }
  const bins = data.wash_bins.map((b) => ({ b, n: inWash.filter((g) => g.wash_bin === b.id).length })).filter((x) => x.n);
  const w = data.washer || {};
  const missed = load && load.phase === "done" && load.drying_missed && data.role !== "member"
    ? (w.calibration
      ? `<div class="banner" data-section="calibration">Drying draw ${w.calibration.median} W: set "Drying draws above" to <strong>${w.calibration.suggested} W</strong>?
          <div class="row wrap" style="margin-top:6px"><button type="button" class="btn small primary" data-act="calibrate" data-step="apply">Save</button><button type="button" class="btn small" data-act="calibrate" data-step="discard">Discard</button></div></div>`
      : `<div class="row wrap" data-section="drying-missed"><span class="sub" style="flex:1">Drying wasn't detected. Calibrate from this load?</span><button type="button" class="btn small" data-act="calibrate" data-step="from_load">Calibrate</button></div>`)
    : "";
  if (!bins.length) return load && load.phase === "done" ? `<div class="card stack" data-section="load"><div class="row"><span style="flex:1">${lib.esc(load.name)} is done.</span><button type="button" class="link" data-act="loadCancel">Dismiss</button></div>${missed}</div>` : "";
  const plan = state.washPlan;
  return `<div class="card stack" data-section="wash-bin"><strong>Wash a bin</strong>
    <div class="chips wrap">${bins.map(({ b, n }) => `<button type="button" class="chip" data-act="washPlan" data-bin="${b.id}" aria-pressed="${plan && plan.wash_bin === b.id}">${lib.esc(b.name)} · ${n}</button>`).join("")}</div>
    ${plan ? `${planBody(ctx, plan)}<div class="row wrap"><button type="button" class="btn primary" data-act="loadStart" data-bin="${plan.wash_bin}">Start load</button></div>` : `<span class="hint" style="margin:0">Pick a bin to see its washer settings and what dries how.</span>`}
    ${load && load.phase === "done" ? `<span class="sub">${lib.esc(load.name)} is done. <button type="button" class="link" data-act="loadCancel">Dismiss</button></span>${missed}` : ""}</div>`;
}

// v0.3.15: the signed-in person's own garments, Standby pile → Laundry bin →
// Drying → Closet. Counts come from the server (data.flow); each step opens
// the Closet filtered to it. A step at 0 is dimmed but still opens.
export const FLOW_STEPS = [
  { id: "standby", label: "Standby pile", icon: "tshirt" },
  { id: "bin", label: "Laundry bin", icon: "hamper" },
  { id: "drying", label: "Drying", icon: "dryer" },
  { id: "closet", label: "Closet", icon: "hanger" },
];

export function flowStrip(ctx) {
  const { lib, data } = ctx;
  const f = data.flow;
  if (!f) return "";
  const steps = FLOW_STEPS.map((s) => {
    const n = Number(f[s.id] || 0);
    const extra = s.id === "drying" && f.drying_put_away ? `<span class="flow-extra">+${f.drying_put_away} to put away</span>` : "";
    return `<button type="button" class="flow-step${n ? "" : " zero"}" data-act="flowOpen" data-step="${s.id}" data-flow="${s.id}" aria-label="${lib.esc(s.label)}: ${n}">
      <span class="flow-icon ${s.id}">${lib.ICON[s.icon]}<span class="flow-badge">${n}</span></span>
      <span class="flow-label">${lib.esc(s.label)}</span>${extra}</button>`;
  });
  const arrow = `<span class="flow-arrow" aria-hidden="true">${lib.ICON.chevron}</span>`;
  return `<nav class="flow card" data-section="flow" aria-label="Your laundry">${steps.join(arrow)}</nav>`;
}

export function render(ctx) {
  const { lib, data } = ctx;
  const garments = data.garments.filter(active);
  const inWash = garments.filter((g) => g.state === "in_wash");
  const head = `<div class="page-head"><div><h1>Laundry Hub</h1>
      <div class="sub">${garments.length} garment${garments.length === 1 ? "" : "s"} · ${inWash.length} in the wash</div></div>
      <button type="button" class="icon-btn" data-act="tab" data-tab="add" aria-label="Add garment">${lib.ICON.plus}</button></div>`;

  if (!garments.length) {
    return `${head}${purchasesCard(ctx)}<div class="card empty">
      <div class="ring"><div>${lib.ICON.tag}</div></div>
      <strong style="font-size:20px">No garments yet</strong>
      <p class="hint" style="margin:0;font-size:16px">Tap a new tag on any station to add your first one.</p>
      <button type="button" class="btn primary" data-act="tab" data-tab="add">Add a garment</button></div>`;
  }

  const purchases = purchasesCard(ctx);
  const flow = flowStrip(ctx);
  const missing = garments.filter((g) => g.missing);
  const attention = missing.length
    ? `<button type="button" class="card attention" data-act="drill" data-filters='{"location":["missing"]}'>
        <span class="badge">${lib.ICON.alert}</span>
        <span style="flex:1;display:flex;flex-direction:column;gap:2px"><strong>Missing (not seen in ${data.missing_after_days} days) · ${missing.length}</strong>
        <span class="sub">${lib.esc(missing.slice(0, 3).map((g) => g.name).join(", "))}${missing.length > 3 ? "…" : ""}</span></span>${lib.ICON.chevron}</button>`
    : "";

  const closets = lib.closetIds().map((c) => {
    const items = garments.filter((g) => g.state === "put_away" && g.location === c);
    return tileBtn(ctx, { name: lib.closetName(c), count: items.length, items, filters: { location: [c] } });
  }).join("");

  const bins = data.wash_bins.map((b) => {
    const items = inWash.filter((g) => g.wash_bin === b.id);
    return tileBtn(ctx, { name: b.name, count: items.length, items, strip: lib.rgb(b.color), filters: { location: ["in_wash"], bin: [b.id] } });
  }).join("");

  const drying = garments.filter((g) => g.state === "drying");
  const oldest = drying
    .map((g) => [...(g.recent_taps || [])].reverse().find((t) => t.event === "drying")?.time)
    .filter(Boolean).sort()[0];
  const dryTile = tileBtn(ctx, {
    name: "Drying", count: drying.length, items: drying, filters: { location: ["drying"] },
    hint: "Nothing drying",
  }).replace("</button>", `${drying.length && oldest ? `<span class="hint">Oldest: ${lib.esc(lib.timeAgo(oldest))}</span>` : ""}</button>`);

  // v0.3.0: out of the closet (wearing, or on the pile).
  const out = garments.filter((g) => g.state === "wearing");
  const outTile = out.length ? tileBtn(ctx, { name: "Out", count: out.length, items: out, filters: { location: ["wearing"] } }) : "";
  // v0.3.9: machine-dried after a load, waiting to be put away.
  const clean = garments.filter((g) => g.state === "put_away" && g.location === "laundry");
  const cleanTile = clean.length ? tileBtn(ctx, { name: "Clean (to put away)", count: clean.length, items: clean, filters: { location: ["laundry"] } }) : "";
  // One fit question at a time (the oldest), answered right here.
  const asking = garments.filter((g) => g.fit_question).sort((a, b) => String(a.fit_question.asked_at).localeCompare(String(b.fit_question.asked_at)));
  const fit = asking.length ? ctx.mods.detail.fitCard(ctx, asking[0]) : "";
  const retire = garments.filter((g) => g.retire_suggested).slice(0, 1).map((g) => ctx.mods.detail.retireCard(ctx, g)).join("");

  return `${head}${flow}
    <div class="stack">${purchases}${attention}${washCard(ctx, inWash)}${todayCard(ctx)}${fit}${retire}${stillWantCards(ctx, garments)}</div>
    <div class="two-col">
      <section><h2 class="section-label">Closets</h2><div class="tiles">${cleanTile}${closets}${outTile}</div>
        <h2 class="section-label">Drying</h2><div class="tiles">${dryTile}</div></section>
      <section><h2 class="section-label">In the wash</h2><div class="tiles">${bins}</div></section>
    </div>`;
}

export const actions = {
  async washPlan(ctx, el) {
    const plan = await ctx.ws("load/plan", { wash_bin: el.dataset.bin });
    if (plan) ctx.update({ washPlan: plan });
  },
  async loadStart(ctx, el) {
    // v0.3.11: remote start is for admins, and only after a confirm.
    const remote = Boolean((ctx.data.washer || {}).remote_start_allowed)
      && window.confirm("Start the washer remotely too? (Cancel starts the load without starting the machine.)");
    const res = await ctx.ws("load/start", { wash_bin: el.dataset.bin, confirm_remote_start: remote });
    if (res) { ctx.state.washPlan = null; ctx.toast(`${res.load.name}: load started`); ctx.reload(); }
  },
  async loadDone(ctx, el) {
    const res = await ctx.ws("load/done", { step: el.dataset.step });
    if (res) { ctx.toast(el.dataset.step === "wash" ? "Take out the air-dry garments" : "Load done"); ctx.reload(); }
  },
  // v0.3.14: drying was set by hand on the washer; hides the banner for this load.
  async drySet(ctx) {
    if (await ctx.ws("load/dry_set")) ctx.reload();
  },
  async loadPause(ctx, el) {
    const resume = Boolean(el.dataset.resume);
    if (await ctx.ws("load/pause", { resume })) { ctx.toast(resume ? "Washer resumed" : "Washer paused: take out the air-dry garments"); ctx.reload(); }
  },
  async calibrate(ctx, el) {
    const res = await ctx.ws("washer/calibrate", { action: el.dataset.step });
    if (res) { ctx.toast(el.dataset.step === "apply" ? "Drying level saved" : el.dataset.step === "from_load" ? "Measured from this load" : "Done"); ctx.reload(); }
  },
  async loadCancel(ctx) {
    if (await ctx.ws("load/cancel", {})) ctx.reload();
  },
  wearingPick: (ctx, el) => openWearing(ctx, el.dataset.owner),
  wearingIdeas: (ctx, el) => ctx.update({ showIdeas: Boolean(el.dataset.show) }),
  wearingToggle(ctx, el) {
    const { picked } = ctx.state.sheet;
    const { id } = el.dataset;
    ctx.state.sheet.picked = picked.includes(id) ? picked.filter((x) => x !== id) : [...picked, id];
    ctx.render();
  },
  wearingSave: (ctx) => saveWearing(ctx, ctx.state.sheet.picked),
  wearingClear: (ctx) => saveWearing(ctx, []),
  suggestWho: (ctx, el) => ctx.update({ suggestOwner: el.dataset.owner, showIdeas: false }),
  async suggest(ctx, el) {
    ctx.state.busy = { ...(ctx.state.busy || {}), suggest: el.dataset.context };
    ctx.render();
    const res = await ctx.ws("suggest/get", { owner: el.dataset.owner, context: el.dataset.context });
    ctx.state.busy = { ...(ctx.state.busy || {}), suggest: null };
    if (res) ctx.reload(); else ctx.render();
  },
  async suggestRespond(ctx, el) {
    const res = await ctx.ws("suggest/respond", { owner: el.dataset.owner, outfit_id: el.dataset.outfit, response: el.dataset.response });
    if (res) { if (el.dataset.response === "wear") ctx.state.showIdeas = false; ctx.toast(el.dataset.response === "skip" ? "Skipped" : "Enjoy!"); ctx.reload(); }
  },
  async stillWant(ctx, el) {
    const res = await ctx.ws("garment/still_want", { garment_id: el.dataset.garment, choice: el.dataset.choice });
    if (res) { ctx.toast({ keep: "Kept", store: "Stored", donate: "Marked for donation", sell: "Listing written" }[el.dataset.choice]); ctx.reload(); }
  },
  openPurchases(ctx) {
    ctx.state.filters = { ...ctx.state.filters, purchases: true, archivedPurchases: false };
    ctx.go("closet");
  },
  // v0.3.15: a flow step opens the Closet filtered to the caller's garments in it.
  flowOpen(ctx, el) {
    const base = { owner: [], location: [], bin: [], tag: null, needsPhoto: false, needsReview: false, careConfirm: false, purchases: false, tryons: false, archived: false, tax: {}, q: "" };
    ctx.state.filters = { ...ctx.state.filters, ...base, flow: el.dataset.step };
    ctx.go("closet");
  },
  drill(ctx, el) {
    const filters = JSON.parse(el.dataset.filters || "{}");
    const base = { owner: [], location: [], bin: [], needsPhoto: false, needsReview: false, tax: {}, q: "", flow: null };
    ctx.state.filters = { ...ctx.state.filters, ...base, ...filters };
    ctx.go("closet");
  },
};
