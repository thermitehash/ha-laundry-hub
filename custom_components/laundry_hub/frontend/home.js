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

function outfitRow(ctx, owner, o) {
  const { lib } = ctx;
  const items = o.garment_ids.map((id) => ctx.garment(id)).filter(Boolean);
  const thumbs = items.map((g) => {
    const url = lib.coverThumb(g);
    return `<button type="button" class="thumb" data-act="openGarment" data-id="${g.id}" aria-label="${lib.esc(g.name)}">${url ? `<img src="${lib.esc(url)}" alt="" loading="lazy">` : `<span aria-hidden="true">${lib.esc(lib.initials(g.name))}</span>`}</button>`;
  }).join("");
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
  const outfits = answer?.outfits?.length ? answer.outfits.map((o) => outfitRow(ctx, owner, o)).join("")
    : answer ? `<span class="hint">Nothing suitable is clean right now.</span>` : "";
  const busy = state.busy?.suggest;
  return `<div class="card stack" data-section="today">${who}
    <div class="row"><strong style="flex:1">${head}</strong></div>${details}${outfits}
    <div class="row wrap">${CONTEXTS.map(([c, label]) => `<button type="button" class="btn small ${c === "auto" ? "primary" : ""}" data-act="suggest" data-owner="${lib.esc(owner)}" data-context="${c}" ${busy ? "disabled" : ""}>${busy === c ? "Thinking…" : c === "auto" ? (answer ? "Suggest again" : "Suggest an outfit") : label}</button>`).join("")}</div></div>`;
}

function stillWantCards(ctx, garments) {
  const { lib } = ctx;
  return garments.filter((g) => g.still_want).slice(0, 2).map((g) => `<div class="card stack" data-section="still-want">
    <strong>Still want the ${lib.esc(g.name)}?</strong>
    <span class="sub">Skipped ${g.still_want.skips} times and not worn in ${g.still_want.eligible_days} days.</span>
    <div class="row wrap">${[["keep", "Keep"], ["store", "Store"], ["donate", "Donate"], ["sell", "Sell"]].map(([c, label]) => `<button type="button" class="btn small" data-act="stillWant" data-garment="${g.id}" data-choice="${c}">${label}</button>`).join("")}</div></div>`).join("");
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
  const missing = garments.filter((g) => g.missing);
  const attention = missing.length
    ? `<button type="button" class="card attention" data-act="drill" data-filters='{"location":["missing"]}'>
        <span class="badge">${lib.ICON.alert}</span>
        <span style="flex:1;display:flex;flex-direction:column;gap:2px"><strong>Missing (not seen in ${data.missing_after_days} days) · ${missing.length}</strong>
        <span class="sub">${lib.esc(missing.slice(0, 3).map((g) => g.name).join(", "))}${missing.length > 3 ? "…" : ""}</span></span>${lib.ICON.chevron}</button>`
    : "";

  const closets = ["closet_1", "closet_2"].map((c) => {
    const items = garments.filter((g) => g.state === "put_away" && g.location === c);
    return tileBtn(ctx, { name: lib.STATION_LABEL[c], count: items.length, items, filters: { location: [c] } });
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
  // One fit question at a time (the oldest), answered right here.
  const asking = garments.filter((g) => g.fit_question).sort((a, b) => String(a.fit_question.asked_at).localeCompare(String(b.fit_question.asked_at)));
  const fit = asking.length ? ctx.mods.detail.fitCard(ctx, asking[0]) : "";
  const retire = garments.filter((g) => g.retire_suggested).slice(0, 1).map((g) => ctx.mods.detail.retireCard(ctx, g)).join("");

  return `${head}
    <div class="stack">${purchases}${attention}${todayCard(ctx)}${fit}${retire}${stillWantCards(ctx, garments)}</div>
    <div class="two-col">
      <section><h2 class="section-label">Closets</h2><div class="tiles">${closets}${outTile}</div>
        <h2 class="section-label">Drying</h2><div class="tiles">${dryTile}</div></section>
      <section><h2 class="section-label">In the wash</h2><div class="tiles">${bins}</div></section>
    </div>`;
}

export const actions = {
  suggestWho: (ctx, el) => ctx.update({ suggestOwner: el.dataset.owner }),
  async suggest(ctx, el) {
    ctx.state.busy = { ...(ctx.state.busy || {}), suggest: el.dataset.context };
    ctx.render();
    const res = await ctx.ws("suggest/get", { owner: el.dataset.owner, context: el.dataset.context });
    ctx.state.busy = { ...(ctx.state.busy || {}), suggest: null };
    if (res) ctx.reload(); else ctx.render();
  },
  async suggestRespond(ctx, el) {
    const res = await ctx.ws("suggest/respond", { owner: el.dataset.owner, outfit_id: el.dataset.outfit, response: el.dataset.response });
    if (res) { ctx.toast(el.dataset.response === "skip" ? "Skipped" : "Enjoy!"); ctx.reload(); }
  },
  async stillWant(ctx, el) {
    const res = await ctx.ws("garment/still_want", { garment_id: el.dataset.garment, choice: el.dataset.choice });
    if (res) { ctx.toast({ keep: "Kept", store: "Stored", donate: "Marked for donation", sell: "Listing written" }[el.dataset.choice]); ctx.reload(); }
  },
  openPurchases(ctx) {
    ctx.state.filters = { ...ctx.state.filters, purchases: true, archivedPurchases: false };
    ctx.go("closet");
  },
  drill(ctx, el) {
    const filters = JSON.parse(el.dataset.filters || "{}");
    const base = { owner: [], location: [], bin: [], needsPhoto: false, needsReview: false, tax: {}, q: "" };
    ctx.state.filters = { ...ctx.state.filters, ...base, ...filters };
    ctx.go("closet");
  },
};
