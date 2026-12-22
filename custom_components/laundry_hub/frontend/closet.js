// Closet: search, filter chips (with counts), photo grid, Select mode with bulk actions.

const LIST_FIELDS = ["colors", "material", "seasons", "occasions"];
const ENUM_FIELDS = ["type", "subtype", "pattern", "sleeve_length", "neckline", "length", "fit", "rise"];
const RANGE_FIELDS = ["formality", "warmth"];
const FACETS = ["type", "subtype", "colors", "sleeve_length", "neckline", "length", "fit", "rise", "material", "pattern", "seasons", "occasions", "wear_for", "uniform", "size"];
// v0.3.19: the closets come first, from the server (lib.closetIds()).
const OTHER_LOCATIONS = ["laundry", "put_away", "wearing", "in_wash", "drying", "new", "missing"];
const BULK_SET_FIELDS = ["wear_for", "uniform", "type", "subtype", "colors", "pattern", "sleeve_length", "neckline", "length", "fit", "rise", "material", "formality", "warmth", "seasons", "occasions"];

const locKey = (g) => (g.state === "put_away" ? g.location || "put_away" : ["in_wash", "drying", "wearing"].includes(g.state) ? g.state : "new");

// Values a garment has for a facet (always an array of strings).
function values(g, field) {
  const desc = g.description || {};
  if (field === "colors") return (desc.colors || []).map((c) => c.name);
  if (LIST_FIELDS.includes(field)) return desc[field] || [];
  if (ENUM_FIELDS.includes(field)) return desc[field] ? [desc[field]] : [];
  if (field === "wear_for") return [g.wear_for || "any"];
  if (field === "uniform") return g.uniform ? ["yes"] : ["no"];
  if (field === "size") return g.size?.label ? [`${g.size.system}:${g.size.label}`] : [];
  return [];
}

function haystack(ctx, g) {
  const desc = g.description || {};
  const parts = [g.name, g.notes, ...(g.uids || []), g.brand, g.size?.label, g.purchase?.store,
    ctx.personName(g.owner), ctx.zoneName(g.wash_bin), ctx.lib.LOCATION_LABEL[locKey(g)]];
  for (const field of Object.keys(desc)) {
    const value = desc[field];
    if (Array.isArray(value)) parts.push(...value.map((v) => (typeof v === "object" ? v.name : v)));
    else if (value !== null && value !== undefined) parts.push(String(value));
  }
  if (desc.sleeve_length) parts.push(`${desc.sleeve_length} sleeve`);
  return parts.filter(Boolean).join(" ").toLowerCase();
}

// v0.3.15: flow steps (the server sets each garment's `flow`).
const FLOW_LABEL = { standby: "Standby pile", bin: "Laundry bin", drying: "Drying", closet: "Closet" };

export function matches(ctx, g, filters, skip = null) {
  const f = filters;
  if (!f.archived && (g.lifecycle || "active") !== "active") return false;
  // A flow step shows only the signed-in person's own garments in it.
  if (f.flow && (g.owner !== ctx.data.me || g.flow !== f.flow)) return false;
  if (skip !== "owner" && f.owner.length && !f.owner.includes(g.owner || "__none")) return false;
  if (skip !== "location" && f.location.length) {
    const keys = [locKey(g), ...(g.missing ? ["missing"] : [])];
    if (!f.location.some((l) => keys.includes(l))) return false;
  }
  if (skip !== "bin" && f.bin.length && !f.bin.includes(g.wash_bin)) return false;
  if (skip !== "tag" && f.tag && (f.tag === "tagged") !== (g.tagged !== false)) return false;
  if (f.needsPhoto && (g.photos || []).length) return false;
  if (f.needsReview && !g.needs_review) return false;
  for (const [field, wanted] of Object.entries(f.tax || {})) {
    if (field === skip) continue;
    if (RANGE_FIELDS.includes(field)) {
      const value = (g.description || {})[field];
      if (value === null || value === undefined || value < wanted[0] || value > wanted[1]) return false;
    } else if (wanted.length && !values(g, field).some((v) => wanted.includes(v))) {
      return false;
    }
  }
  if (f.q.trim()) {
    const text = haystack(ctx, g);
    if (!f.q.toLowerCase().split(/\s+/).filter(Boolean).every((word) => text.includes(word))) return false;
  }
  return true;
}

function countFor(ctx, field, value) {
  return ctx.data.garments.filter((g) => {
    if (!matches(ctx, g, ctx.state.filters, field)) return false;
    if (field === "owner") return (g.owner || "__none") === value;
    if (field === "location") return locKey(g) === value || (value === "missing" && g.missing);
    if (field === "bin") return g.wash_bin === value;
    if (field === "tag") return (value === "tagged") === (g.tagged !== false);
    return values(g, field).includes(value);
  }).length;
}

const taxCount = (filters) => Object.values(filters.tax || {}).filter((v) => v.length).length;

function chip(ctx, { label, act, attrs = "", on, count, dot }) {
  const { esc } = ctx.lib;
  return `<button type="button" class="chip" data-act="${act}" ${attrs} aria-pressed="${on ? "true" : "false"}">
    ${dot ? `<span class="dot" style="background:${dot}"></span>` : ""}${esc(label)}${count !== undefined ? ` <span class="count">${count}</span>` : ""}${on ? " ✕" : ""}</button>`;
}

function chipRow(ctx) {
  const { lib, data, state } = ctx;
  const f = state.filters;
  const owners = [...new Set(data.garments.map((g) => g.owner).filter(Boolean))];
  const out = [];
  if (ctx.wardrobe && data.purchases && (data.purchases.connected || lib.unmatchedCards(data).length)) {
    out.push(chip(ctx, { label: "Purchases", act: "togglePurchases", on: f.purchases, count: lib.unmatchedCards(data).length }));
  }
  if (ctx.wardrobe && data.tryons && Object.values(data.tryons).some((t) => t.count || t.tried_in_store.length)) {
    const n = Object.values(data.tryons).reduce((a, t) => a + t.count, 0);
    out.push(chip(ctx, { label: "Tried & returned", act: "toggleTryons", on: f.tryons, count: n }));
  }
  // v0.3.10: garments without an owner, to give them one ("Review one by one").
  const noOwner = countFor(ctx, "owner", "__none");
  if (noOwner || f.owner.includes("__none")) out.push(chip(ctx, { label: "No owner", act: "toggleFilter", attrs: 'data-field="owner" data-value="__none"', on: f.owner.includes("__none"), count: noOwner }));
  for (const owner of owners) {
    const n = countFor(ctx, "owner", owner);
    if (n || f.owner.includes(owner)) out.push(chip(ctx, { label: ctx.personName(owner), act: "toggleFilter", attrs: `data-field="owner" data-value="${lib.esc(owner)}"`, on: f.owner.includes(owner), count: n }));
  }
  for (const loc of [...lib.closetIds(), ...OTHER_LOCATIONS]) {
    const n = countFor(ctx, "location", loc);
    if (n || f.location.includes(loc)) out.push(chip(ctx, { label: lib.LOCATION_LABEL[loc], act: "toggleFilter", attrs: `data-field="location" data-value="${loc}"`, on: f.location.includes(loc), count: n }));
  }
  for (const bin of data.wash_bins) {
    const n = countFor(ctx, "bin", bin.id);
    if (n || f.bin.includes(bin.id)) out.push(chip(ctx, { label: bin.name, act: "toggleFilter", attrs: `data-field="bin" data-value="${bin.id}"`, on: f.bin.includes(bin.id), count: n, dot: lib.rgb(bin.color) }));
  }
  const toConfirm = data.garments.filter((g) => g.care_status === "to_confirm" && (g.lifecycle || "active") === "active").length;
  if (toConfirm) out.push(chip(ctx, { label: "Care to confirm", act: "toggleCareConfirm", on: f.careConfirm, count: toConfirm }));
  if (data.garments.some((g) => g.tagged === false)) {
    for (const [value, label] of [["tagged", "Tagged"], ["untagged", "No tag"]]) {
      out.push(chip(ctx, { label, act: "tagFilter", attrs: `data-value="${value}"`, on: f.tag === value, count: countFor(ctx, "tag", value) }));
    }
  }
  if (ctx.wardrobe) {
    out.push(chip(ctx, { label: "Needs photo", act: "toggleFlag", attrs: 'data-flag="needsPhoto"', on: f.needsPhoto }));
    out.push(chip(ctx, { label: "Needs review", act: "toggleFlag", attrs: 'data-flag="needsReview"', on: f.needsReview }));
    const n = taxCount(f);
    out.push(`<button type="button" class="chip" data-act="openSheet" data-kind="filters" aria-pressed="${n ? "true" : "false"}">${lib.ICON.filter} Filters${n ? ` · ${n}` : ""}</button>`);
  }
  if (data.garments.some((g) => (g.lifecycle || "active") !== "active")) {
    out.push(chip(ctx, { label: "Archived", act: "toggleFlag", attrs: 'data-flag="archived"', on: f.archived }));
  }
  return `<div class="chips" role="group" aria-label="Filters">${out.join("")}</div>`;
}

function activeTaxChips(ctx) {
  const { lib, state } = ctx;
  const chips = [];
  for (const [field, wanted] of Object.entries(state.filters.tax || {})) {
    if (RANGE_FIELDS.includes(field)) {
      chips.push(`<button type="button" class="chip on" data-act="clearTax" data-field="${field}">${lib.FIELD_LABEL[field]} ${wanted[0]}–${wanted[1]} ✕</button>`);
      continue;
    }
    for (const value of wanted) {
      const label = field === "size" ? value.split(":")[1] : field === "wear_for" ? lib.WEAR_FOR_LABEL[value] : field === "uniform" ? (value === "yes" ? "Uniform" : "Not uniform") : lib.capitalize(value);
      chips.push(`<button type="button" class="chip on" data-act="toggleTax" data-field="${field}" data-value="${lib.esc(value)}">${lib.esc(lib.FIELD_LABEL[field] || field)}: ${lib.esc(label)} ✕</button>`);
    }
  }
  return chips.length ? `<div class="chips wrap" aria-label="Active filters">${chips.join("")}</div>` : "";
}

export function card(ctx, g, selectable = false, selected = false) {
  const { lib } = ctx;
  const bin = ctx.zone(g.wash_bin);
  const url = lib.coverThumb(g);
  const where = lib.whereLabel(g, ctx.zoneName);
  const owner = g.owner ? ctx.personName(g.owner) : null;
  return `<button type="button" class="gcard" data-act="${selectable ? "toggleSelect" : "openGarment"}" data-id="${g.id}" ${selectable ? `aria-pressed="${selected}"` : ""} aria-label="${lib.esc(g.name)}, ${lib.esc(where.text)}">
    <div class="media">${url ? `<img src="${lib.esc(url)}" alt="" loading="lazy">` : lib.tile(g, bin)}
      <span class="where ${where.warn ? "warn" : ""}">${lib.esc(where.text)}</span>
      ${g.tagged === false ? `<span class="notag">No tag</span>` : ""}
      ${g.care_status === "to_confirm" ? `<span class="notag care-badge">Confirm care</span>` : ""}
      ${selectable ? `<span class="check" aria-hidden="true">${selected ? lib.ICON.check : ""}</span>` : ""}</div>
    <div class="body"><span class="name">${lib.esc(g.name)}</span>
      <span class="meta">${owner ? `<span class="avatar" title="${lib.esc(owner)}">${lib.esc(lib.initials(owner))}</span>` : ""}
        <span class="dot round" style="background:${lib.rgb(bin?.color)}" aria-hidden="true"></span><span>${lib.esc(bin?.name || "—")}</span></span></div>
  </button>`;
}

export function filtered(ctx) {
  return ctx.data.garments.filter((g) => matches(ctx, g, ctx.state.filters)).sort((a, b) => a.name.localeCompare(b.name));
}

// The purchase inbox (Purchases chip): match, dismiss or "not clothing";
// "Archived" shows dismissed and auto-archived cards with Restore.
function uniformOffers(ctx) {
  const { lib, data } = ctx;
  return (data.purchases?.uniform_offers || []).map((o) => `<div class="card row wrap offer">
      <span style="flex:1">${lib.esc(o.count)} matched garment${o.count === 1 ? "" : "s"} from ${lib.esc(o.store)} ${o.count === 1 ? "isn't" : "aren't"} marked as uniform.</span>
      <button type="button" class="btn primary" data-act="markUniform" data-store="${lib.esc(o.store_key)}">Mark all matched garments from ${lib.esc(o.store)} as uniform</button>
      <button type="button" class="btn" data-act="declineUniform" data-store="${lib.esc(o.store_key)}">No thanks</button></div>`).join("");
}

// v0.2.6: one card per item with "×N", purchase history (Split), quantity
// stepper, assignment (with suggestions), Merge, and bulk "Assign to…".
function ownerFilterChips(ctx, cards) {
  const { lib, data, state } = ctx;
  const pick = state.filters.purchaseOwner || "all";
  const count = (o) => cards.filter((c) => (o === "all" ? true : o === "none" ? !c.owner : c.owner === o)).length;
  const opts = [["all", "All"], ["none", "Unassigned"], ...(data.persons || []).map((p) => [p.entity_id, p.name])];
  return `<div class="chips" role="group" aria-label="Assigned to">${opts.map(([v, l]) => `<button type="button" class="chip" data-act="purchaseOwner" data-owner="${lib.esc(v)}" aria-pressed="${pick === v}">${lib.esc(l)} <span class="count">${count(v)}</span></button>`).join("")}</div>`;
}

function historyList(ctx, c) {
  const { lib } = ctx;
  const lines = c.history || [];
  if (lines.length < 2 && Number(c.quantity || 1) < 2) return "";
  return `<ul class="history" aria-label="Purchases">${lines.map((h) => `<li><span>${lib.esc([lib.shortDate(h.order_date), h.store, h.order_ref ? `#${h.order_ref}` : null, lib.money(h.unit_price, h.currency || c.currency), `×${h.quantity || 1}`].filter(Boolean).join(" · "))}</span>
    ${lines.length > 1 ? `<button type="button" class="btn small" data-act="splitPurchase" data-card="${lib.esc(c.id)}" data-line="${lib.esc(h.id)}">Split</button>` : ""}</li>`).join("")}</ul>`;
}

function groupControls(ctx, c) {
  const { lib } = ctx;
  const qty = Number(c.quantity || 1);
  const floor = (c.matches || []).reduce((n, m) => n + Number(m.units || 0), 0);
  return `<div class="row wrap"><span class="sub">Quantity</span>
      <span class="stepper"><button type="button" class="icon-btn" data-act="purchaseQty" data-card="${lib.esc(c.id)}" data-qty="${qty - 1}" aria-label="One fewer" ${qty <= Math.max(1, floor) ? "disabled" : ""}>−</button>
        <span class="value" aria-live="polite">${qty}</span>
        <button type="button" class="icon-btn" data-act="purchaseQty" data-card="${lib.esc(c.id)}" data-qty="${qty + 1}" aria-label="One more">+</button></span>
      ${c.quantity_locked ? `<span class="sub">Set by you</span><button type="button" class="btn small" data-act="purchaseQtyReset" data-card="${lib.esc(c.id)}">Use the emails' count</button>` : ""}
</div>
    ${historyList(ctx, c)}`;
}

// v0.3.7: "Care to confirm": one screen, photo + suggestion + quick chips per row.
function careConfirmView(ctx) {
  const { lib, data, state } = ctx;
  const rows = data.garments.filter((g) => g.care_status === "to_confirm" && (g.lifecycle || "active") === "active");
  const picks = state.carePicks || {};
  const sure = rows.filter((g) => (g.care_suggestion?.confidence || 0) >= 0.75).length;
  if (!rows.length) return `<div class="card empty"><strong>All care confirmed</strong><span class="hint">New garments get a suggested wash bin and dry type; confirm them here or when they first reach the laundry.</span></div>`;
  const chips = (g, field, zones) => `<div class="chips wrap">${zones.map((z) => `<button type="button" class="chip small" data-act="carePick" data-garment="${g.id}" data-field="${field}" data-value="${z.id}" aria-pressed="${((picks[g.id] || {})[field] || g[field]) === z.id}">${lib.esc(z.name)}</button>`).join("")}</div>`;
  return `<div class="row wrap" style="margin:8px 0"><span class="sub" style="flex:1">${rows.length} to confirm · ${sure} suggested with high confidence</span>
      ${sure ? `<button type="button" class="btn primary" data-act="careAcceptAll">Accept all suggestions (${sure})</button>` : ""}</div>
    <div class="stack" data-section="care-confirm">${rows.map((g) => {
      const url = lib.coverThumb(g);
      const s = g.care_suggestion || {};
      return `<div class="card stack" data-care="${g.id}"><div class="row">${url ? `<img src="${lib.esc(url)}" alt="" style="width:56px;height:56px;object-fit:cover;border-radius:10px">` : `<span class="avatar lg">${lib.esc(lib.initials(g.name))}</span>`}
        <div class="stack" style="gap:2px;flex:1"><strong>${lib.esc(g.name)}</strong><span class="sub">Suggested: ${lib.esc(s.label || "")}${s.confidence != null ? ` · ${Math.round(s.confidence * 100)}% sure` : ""}${s.source === "rule" ? " · your rule" : ""}</span></div>
        <button type="button" class="btn small primary" data-act="careConfirmRow" data-garment="${g.id}">${picks[g.id] ? "Save" : "Accept"}</button></div>
        ${chips(g, "wash_bin", data.wash_bins)}${chips(g, "dry_type", data.dry_types)}</div>`;
    }).join("")}</div>`;
}

// v0.3.16: review one card at a time (its own Review button, or the photo /
// title), or every "To review" card (the top Review). Steps: whose is it
// (admins; members skip) → size and care → Tag it now / Wardrobe only. Each
// pass adds one garment; ×N cards and multi-item orders offer "Next item in
// this order". Done returns to Purchases where you were.
const reviewCards = (ctx) => ctx.lib.unmatchedCards(ctx.data);

function nextInOrder(ctx, r) {
  const cards = reviewCards(ctx);
  const same = cards.find((c) => c.id === r.cardId && (c.remaining ?? c.quantity ?? 1) > 0);
  if (same) return same;
  return r.orderKey ? cards.find((c) => c.order_key === r.orderKey && !(r.seen || []).includes(c.id)) || null : null;
}

function reviewStepFor(ctx) {
  return ctx.data.role === "member" ? "details" : "owner";
}

// v0.3.16: the review's values, prefilled from what the email gave
// (card.review_fields, each with its source); unknown ones stay blank.
const REVIEW_TEXT = ["name", "brand", "size", "color", "material", "care"];
function prefillFrom(fields) {
  const f = fields || {};
  const values = Object.fromEntries(REVIEW_TEXT.map((k) => [k, f[k] ? String(f[k].value) : ""]));
  const src = Object.fromEntries([...REVIEW_TEXT, "wash_bin", "dry_type"].filter((k) => f[k]).map((k) => [k, f[k].source]));
  return { ...values, wash_bin: f.wash_bin ? f.wash_bin.value : "", dry_type: f.dry_type ? f.dry_type.value : "", src };
}

function freshReview(ctx, card, extra = {}) {
  // Q1: the owner picked last stays picked for the rest of this review session.
  const me = ctx.data.role === "member" ? ctx.data.me : (ctx.data.me || null);
  const owner = ctx.data.role === "member" ? me : ("owner" in extra ? extra.owner : me);
  return {
    cardId: card.id, orderKey: card.order_key || null, step: reviewStepFor(ctx),
    ...prefillFrom(card.review_fields), later: false, busy: false, added: 0, touched: [], ...extra, owner,
    // v0.3.18: structured pickers when the server offers them.
    ...(ctx.mods.review.enabled(ctx, card) ? ctx.mods.review.initial(card) : { sv: null }),
  };
}

function purchaseReview(ctx) {
  const { lib, data, state } = ctx;
  const r = state.review;
  const cards = reviewCards(ctx);
  const c = cards.find((x) => x.id === r.cardId);
  const head = (label) => `<div class="row" data-section="review-head"><span class="sub" style="flex:1">${label}</span><button type="button" class="link" data-act="reviewDone">Done</button></div>`;
  if (r.step === "tag" || r.step === "added") {
    const next = nextInOrder(ctx, r);
    const link = data.link && r.garmentId && data.link.garment_id === r.garmentId;
    const body = r.step === "tag"
      ? `<div class="card stack" data-section="review-tag"><strong>${link ? "Tap the tag now" : "Tag linked or waiting"}</strong>
          <span class="hint">${link ? `Hold the new tag to a station or your phone. Waiting until ${lib.esc(new Date(data.link.expires).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }))}.` : `${lib.esc(r.garmentName || "The garment")} is in the closet. If the tag wasn't tapped in time, attach it later from the garment.`}</span></div>`
      : `<div class="card stack" data-section="review-added"><strong>${lib.esc(r.garmentName || "Garment")} added to the closet</strong><span class="hint">No tag yet: attach one any time from the garment.</span></div>`;
    return `<div class="stack" data-section="review">${head(`${r.added} added`)}${body}
      ${next ? `<button type="button" class="btn block primary" data-act="reviewNextInOrder">Next item in this order</button>` : ""}
      ${!next && r.all && cards.some((x) => !(r.seen || []).includes(x.id)) ? `<button type="button" class="btn block primary" data-act="reviewSkip">Next card</button>` : ""}
      <button type="button" class="btn block" data-act="reviewDone">Done</button></div>`;
  }
  if (!c) {
    return `<div class="card empty" data-section="review-done"><strong>All reviewed</strong><span class="hint">Nothing else is waiting.</span>
      <button type="button" class="btn" data-act="reviewDone">Done</button></div>`;
  }
  const left = c.remaining ?? c.quantity ?? 1;
  const position = r.all ? `${Math.min(cards.findIndex((x) => x.id === c.id) + 1, cards.length)} of ${cards.length}` : "Review";
  const qty = left > 1 ? ` · ${left} left on this card` : "";
  const cardView = `<div class="card inbox-item review-card">${lib.purchaseCard(c, { ownerName: ctx.personName })}</div>`;
  const steps = data.role === "member" ? ["details", "care", "finish"] : ["owner", "details", "care", "finish"];
  const dots = `<div class="row" style="gap:6px" aria-label="Step ${steps.indexOf(r.step) + 1} of ${steps.length}">${steps.map((s) => `<span class="step-dot${s === r.step ? " on" : ""}"></span>`).join("")}</div>`;
  const badge = (k) => (r.src || {})[k] ? `<span class="src-badge ${r.src[k]}" data-src="${r.src[k]}">${r.src[k] === "email" ? "from email" : "suggested"}</span>` : "";
  const chipRowOf = (field, zones) => `<div class="chips wrap" role="group">${[{ id: "", name: "Suggest for me" }, ...zones].map((z) => `<button type="button" class="chip" data-act="reviewPick" data-field="${field}" data-value="${lib.esc(z.id)}" aria-pressed="${(r[field] || "") === z.id}">${lib.esc(z.name)}</button>`).join("")}</div>`;
  let body = "";
  if (r.step === "owner") {
    const people = [...(data.persons || []).map((p) => [p.entity_id, p.name]), ["", "No owner"]];
    body = `<div class="card stack" data-section="review-owner"><strong>Whose is it?</strong>
        <div class="chips wrap" role="group">${people.map(([id, name]) => `<button type="button" class="chip tall" data-act="reviewOwner" data-owner="${lib.esc(id)}" aria-pressed="${(r.owner || "") === id}">${lib.esc(name)}</button>`).join("")}</div></div>
      <button type="button" class="btn block primary" data-act="reviewStep" data-step="details">Next</button>`;
  } else if (r.step === "details" && r.sv) {
    body = ctx.mods.review.detailsStep(ctx, r, c, steps);
  } else if (r.step === "details") {
    const input = (k, label, max, ph = "") => `<label class="field"><span class="row" style="gap:6px">${label}${badge(k)}</span><input class="input" name="${k}" maxlength="${max}" value="${lib.esc(r[k] || "")}" placeholder="${lib.esc(ph)}"></label>`;
    body = `<form class="card stack" data-section="review-details" data-submit="reviewDetails">
        ${input("name", "Name", 100)}${input("brand", "Brand", 60)}${input("size", "Size", 20, "e.g. M Tall, 32x30, 8.5 W")}
        ${input("color", "Color", 40)}${input("material", "Material", 80, "e.g. 100% cotton")}${input("care", "Care", 200, "e.g. machine wash cold")}
        <button class="btn block primary">Next</button></form>
      ${steps[0] === "details" ? "" : `<button type="button" class="btn block" data-act="reviewStep" data-step="owner">Back</button>`}`;
  } else if (r.step === "care") {
    body = `<form class="card stack" data-section="review-care" data-submit="reviewCare">
        ${r.sv ? ctx.mods.review.careSymbols(ctx, r) : ""}
        <span class="row" style="gap:6px"><span class="sub">Wash bin</span>${badge("wash_bin")}</span>${chipRowOf("wash_bin", data.wash_bins)}
        <span class="row" style="gap:6px"><span class="sub">Dry type</span>${badge("dry_type")}</span>${chipRowOf("dry_type", data.dry_types)}
        <label class="check"><input type="checkbox" name="later" ${r.later ? "checked" : ""}> Decide care later</label>
        <button class="btn block primary">Next</button></form>
      <button type="button" class="btn block" data-act="reviewStep" data-step="details">Back</button>`;
  } else {
    body = `<div class="card stack" data-section="review-finish"><strong>Add it to the closet</strong>
        <span class="hint">${lib.esc(r.name || "")} · ${lib.esc(ctx.personName(r.owner) || "No owner")} · size ${lib.esc((r.sv ? ctx.mods.review.sizeLabel(data.review_vocabulary, r.sv.size) : r.size) || "not set")} · ${r.later ? "care later" : lib.esc([r.wash_bin ? ctx.zoneName(r.wash_bin) : "suggested bin", r.dry_type ? ctx.zoneName(r.dry_type) : "suggested drying"].join(" · "))}</span></div>
      <button type="button" class="btn block primary" data-act="reviewAdd" data-tag="1" ${r.busy ? "disabled" : ""}>Tag it now</button>
      <button type="button" class="btn block" data-act="reviewAdd" ${r.busy ? "disabled" : ""}>Wardrobe only</button>
      <button type="button" class="btn block" data-act="reviewStep" data-step="care">Back</button>`;
  }
  const other = r.step === steps[0] ? `<div class="row wrap" data-section="review-other">
      <button type="button" class="btn small" data-act="openSheet" data-kind="matchPurchase" data-field="${lib.esc(c.id)}">It's a garment I have</button>
      <button type="button" class="btn small" data-act="reviewNotClothing" data-card="${lib.esc(c.id)}">Not clothing</button>
      ${r.all ? `<button type="button" class="btn small" data-act="reviewSkip">Skip</button>` : ""}</div>` : "";
  return `<div class="stack" data-section="review">${head(`${position}${qty}`)}${cardView}${dots}${body}${other}</div>`;
}

function purchasesInbox(ctx) {
  const { lib, data, state } = ctx;
  if (state.review) return purchaseReview(ctx);
  const status = data.purchases || {};
  const archivedView = Boolean(state.filters.archivedPurchases);
  const archived = status.archived || [];
  const waiting = lib.unmatchedCards(data);
  const pick = state.filters.purchaseOwner || "all";
  const byOwner = (c) => (pick === "all" ? true : pick === "none" ? !c.owner : c.owner === pick);
  const cards = (archivedView ? archived : waiting).filter(byOwner);
  const psel = state.pselect || { on: false, ids: new Set() };
  const line = status.connected
    ? `Checked ${lib.esc(lib.timeAgo(status.last_check))}${status.last_error ? ` · last problem: ${lib.esc(status.last_error)}` : ""}`
    : "Purchase emails aren't connected. Connect them in Laundry Hub → Configure → Purchase emails.";
  const actionsFor = (c) => archivedView
    ? `<div class="row wrap"><span class="sub" style="flex:1">${c.status === "dismissed" ? "Dismissed" : "Archived"} ${lib.esc(lib.timeAgo(c.status_changed))}</span>
        <button type="button" class="btn primary" data-act="restorePurchase" data-card="${lib.esc(c.id)}">Restore</button></div>`
    : `${groupControls(ctx, c)}<div class="row wrap"><button type="button" class="btn primary" data-act="reviewOne" data-card="${lib.esc(c.id)}">Review</button>
        <button type="button" class="btn" data-act="triedReturning" data-card="${lib.esc(c.id)}">Tried — returning</button>
        <button type="button" class="btn" data-act="openSheet" data-kind="matchPurchase" data-field="${lib.esc(c.id)}">Match to garment</button>
        <button type="button" class="btn" data-act="openSheet" data-kind="mergePurchase" data-field="${lib.esc(c.id)}">Merge…</button>
        <button type="button" class="btn" data-act="dismissPurchase" data-card="${lib.esc(c.id)}">Dismiss</button>
        <button type="button" class="btn" data-act="notClothing" data-card="${lib.esc(c.id)}">Not clothing</button></div>`;
  const empty = archivedView
    ? `<div class="card empty"><strong>Nothing archived</strong><span class="hint">Dismissed cards and cards archived after a while show up here.</span></div>`
    : `<div class="card empty"><strong>No purchases waiting</strong><span class="hint">New orders from the stores you chose show up here.</span></div>`;
  const item = (c) => psel.on && !archivedView
    ? `<div class="card inbox-item">${lib.purchaseCard(c, { act: "togglePurchaseSelect", pressed: psel.ids.has(c.id), ownerName: ctx.personName })}</div>`
    : `<div class="card inbox-item">${lib.purchaseCard(c, archivedView ? { ownerName: ctx.personName } : { act: "reviewOne", attrs: `aria-label="Review ${lib.esc(c.name)}"`, ownerName: ctx.personName })}${actionsFor(c)}</div>`;
  const list = cards.length ? `<div class="inbox">${cards.map(item).join("")}</div>` : empty;
  const chips = `<div class="chips" role="group" aria-label="Purchase views">
      <button type="button" class="chip" data-act="purchasesView" data-view="new" aria-pressed="${!archivedView}">To review <span class="count">${waiting.length}</span></button>
      <button type="button" class="chip" data-act="purchasesView" data-view="archived" aria-pressed="${archivedView}">Archived <span class="count">${archived.length}</span></button>
      ${archivedView ? "" : `<button type="button" class="chip" data-act="togglePurchaseSelectMode" aria-pressed="${psel.on}">${psel.on ? "Done" : "Select"}</button>`}
      ${archivedView || !waiting.length ? "" : `<button type="button" class="chip" data-act="reviewStart">Review</button>`}</div>`;
  const bar = psel.on && !archivedView ? `<div class="actionbar" role="region" aria-label="Selection actions">
      <div class="row wrap"><strong>${psel.ids.size} selected</strong><span class="spacer"></span>
      <button type="button" class="chip tall" data-act="openSheet" data-kind="assignPurchase" data-field="__selected" ${psel.ids.size ? "" : "disabled"}>Assign to…</button></div></div>` : "";
  return `${chips}${ownerFilterChips(ctx, archivedView ? archived : waiting)}<div class="row wrap" style="margin:8px 0"><span class="sub" style="flex:1">${line}</span>
      ${status.connected && !archivedView ? `<button type="button" class="btn" data-act="checkPurchases" ${state.busy?.check ? "disabled" : ""}>${state.busy?.check ? "Checking…" : "Check now"}</button>` : ""}</div>
    ${archivedView ? "" : uniformOffers(ctx)}${list}${bar}`;
}

// v0.3.2: Tried & returned (with totals and size notes) and the in-store add.
const REASONS = ["too_small", "too_big", "too_short", "too_long", "fit", "quality", "colour", "not_as_pictured", "changed_mind", "other"];
function tryonsView(ctx) {
  const { lib, data, state } = ctx;
  const owners = Object.keys(data.tryons || {});
  const owner = owners.includes(state.tryonOwner) ? state.tryonOwner : owners[0] || null;
  const t = owner ? data.tryons[owner] : null;
  const cur = data.wardrobe?.currency;
  const who = owners.length > 1 ? `<div class="chips">${owners.map((o) => `<button type="button" class="chip" data-act="tryonWho" data-owner="${lib.esc(o)}" aria-pressed="${o === owner}">${lib.esc(ctx.personName(o))}</button>`).join("")}</div>` : "";
  const reasonChips = (rec) => `<div class="chips wrap">${REASONS.map((r) => `<button type="button" class="chip small" data-act="tryonReason" data-tryon="${rec.id}" data-reason="${r}" aria-pressed="${(rec.reasons || []).includes(r)}">${lib.REASON_LABEL[r]}</button>`).join("")}</div>`;
  const item = (rec) => `<div class="card stack" data-tryon="${rec.id}">
      <div class="row"><strong style="flex:1">${lib.esc(rec.name || "Item")}</strong><span class="status-chip">${lib.OUTCOME_LABEL[rec.outcome] || rec.outcome}</span></div>
      <span class="sub">${lib.esc([rec.store, rec.brand && rec.brand !== rec.store ? rec.brand : null, rec.size ? `size ${rec.size}` : null, lib.money(rec.price, rec.currency), lib.shortDate(rec.at)].filter(Boolean).join(" · "))}${rec.refund ? ` · refunded ${lib.esc(lib.money(rec.refund.amount, rec.refund.currency))}` : ""}</span>
      ${reasonChips(rec)}
      <div class="row wrap">${rec.outcome === "returning" ? `<button type="button" class="btn small" data-act="tryonOutcome" data-tryon="${rec.id}" data-outcome="returned">Sent back</button>` : ""}
        ${rec.outcome !== "refunded" ? `<button type="button" class="btn small" data-act="tryonOutcome" data-tryon="${rec.id}" data-outcome="refunded">Refunded</button>` : ""}
        <button type="button" class="btn small" data-act="tryonOutcome" data-tryon="${rec.id}" data-outcome="kept">Kept it after all</button>
        <button type="button" class="link" data-act="tryonDelete" data-tryon="${rec.id}">Remove</button></div></div>`;
  const list = t && t.items.length ? t.items.map(item).join("") : `<div class="card empty"><strong>Nothing tried and returned</strong><span class="hint">Use “Tried — returning” on a purchase, or “Returned it” on a garment.</span></div>`;
  const totals = t ? `<div class="card row wrap" data-section="tryon-totals"><span style="flex:1"><strong>${t.count}</strong> returned or returning</span>
      <span>Waiting for refunds: <strong>${lib.esc(lib.money(t.waiting_refund, cur) || "—")}</strong></span><span>Refunded: <strong>${lib.esc(lib.money(t.refunded, cur) || "—")}</strong></span>
      ${t.overdue ? `<span class="state problem">${t.overdue} still returning after 14 days</span>` : ""}</div>` : "";
  const notes = t ? Object.entries(t.size_notes || {}) : [];
  const sizeNotes = notes.length ? `<h2 class="section-label">Size notes</h2><div class="card stack" data-section="size-notes">${notes.map(([brand, rows]) => `<div class="kv"><span>${lib.esc(brand)}</span><span>${rows.slice(0, 4).map((r) => `${lib.esc(r.size)}: ${lib.esc((lib.OUTCOME_LABEL[r.outcome] || r.outcome).toLowerCase())}${r.reasons.length ? ` (${lib.esc(r.reasons.map((x) => lib.REASON_LABEL[x]).join(", ").toLowerCase())})` : ""}`).join(" · ")}</span></div>`).join("")}</div>` : "";
  const a = state.instore || {};
  const ai = data.wardrobe?.ai_entity;
  const form = `<h2 class="section-label">Tried in a store</h2><form class="card stack" data-submit="instoreAdd" data-section="instore">
      ${ai ? `<label class="btn" style="align-self:flex-start">${lib.ICON.camera}${state.busy?.label ? "Reading…" : "Read a label or price tag"}<input type="file" accept="image/*" capture="environment" data-change="readLabel" hidden></label>
        <span class="hint" style="margin:0">The photo is only read, then deleted.</span>` : ""}
      ${a.tried_before ? `<span class="tried" data-section="instore-tried">${lib.esc(lib.triedText(a.tried_before))}</span>` : ""}
      <div class="row wrap"><label class="field" style="flex:1 1 140px">Store<input class="input" name="store" value="${lib.esc(a.store || "")}"></label>
        <label class="field" style="flex:1 1 140px">Brand<input class="input" name="brand" value="${lib.esc(a.brand || "")}"></label></div>
      <label class="field">What<input class="input" name="name" value="${lib.esc(a.name || "")}"></label>
      <div class="row wrap"><label class="field" style="flex:1 1 90px">Size<input class="input" name="size" value="${lib.esc(a.size || "")}"></label>
        <label class="field" style="flex:1 1 90px">Price<input class="input" name="price" type="number" step="0.01" min="0" inputmode="decimal" value="${lib.esc(a.price ?? "")}"></label></div>
      <div class="chips wrap">${REASONS.slice(0, 6).map((r) => `<label class="chip small"><input type="checkbox" name="reason" value="${r}" hidden ${(a.reasons || []).includes(r) ? "checked" : ""}>${lib.REASON_LABEL[r]}</label>`).join("")}</div>
      <div class="row wrap"><button class="btn" name="outcome" value="not_bought">Left it there</button><button class="btn primary" name="outcome" value="kept">Bought it</button></div></form>`;
  return `${who}${totals}${list}${sizeNotes}${form}`;
}

export function render(ctx) {
  const { lib, state } = ctx;
  if (state.filters.careConfirm) {
    return `<div class="page-head"><h1>Care to confirm</h1>
        <button type="button" class="btn" data-act="toggleCareConfirm">${lib.ICON.back}All garments</button></div>${careConfirmView(ctx)}`;
  }
  if (state.filters.tryons && ctx.wardrobe) {
    return `<div class="page-head"><h1>Tried &amp; returned</h1>
        <button type="button" class="btn" data-act="toggleTryons">${lib.ICON.back}All garments</button></div>${tryonsView(ctx)}`;
  }
  if (state.filters.purchases && ctx.wardrobe) {
    return `<div class="page-head"><h1>Purchases</h1>
        <button type="button" class="btn" data-act="togglePurchases">${lib.ICON.back}All garments</button></div>
      <span class="hint">From the order emails of the stores you chose. Nothing is matched automatically.</span>${purchasesInbox(ctx)}`;
  }
  const list = filtered(ctx);
  const sel = state.select;
  const review = ctx.wardrobe ? list.filter((g) => g.needs_review).length : 0;
  const flow = state.filters.flow;
  const cards = (items) => `<div class="grid">${items.map((g) => card(ctx, g, sel.on, sel.ids.has(g.id))).join("")}</div>`;
  let grid = list.length
    ? cards(list)
    : `<div class="card empty" style="margin-top:12px"><strong>No garments match</strong><button type="button" class="btn" data-act="clearFilters">Clear filters</button></div>`;
  // v0.3.15: Drying groups "Drying" and "To put away".
  if (flow === "drying" && list.length) {
    const groups = [["Drying", list.filter((g) => !g.to_put_away), "drying"], ["To put away", list.filter((g) => g.to_put_away), "put-away"]];
    grid = groups.filter(([, items]) => items.length).map(([label, items, key]) => `<section class="flow-group" data-section="flow-group-${key}"><h2 class="section-label">${label} · ${items.length}</h2>${cards(items)}</section>`).join("");
  }
  if (flow && !list.length) grid = `<div class="card empty" style="margin-top:12px"><strong>Nothing here right now</strong></div>`;
  const untracked = flow && ctx.data.flow && ctx.data.flow.untracked
    ? `<p class="hint" data-section="flow-untracked">${ctx.data.flow.untracked} garment${ctx.data.flow.untracked === 1 ? "" : "s"} without a tracked state ${ctx.data.flow.untracked === 1 ? "isn't" : "aren't"} shown.</p>` : "";
  const bar = sel.on ? `<div class="actionbar" role="region" aria-label="Selection actions">
      <div class="row"><strong>${sel.ids.size} selected</strong><span class="spacer"></span>
        <button type="button" class="link" data-act="selectAll">Select all in this filter</button></div>
      <div class="chips">
        <button type="button" class="chip tall" data-act="openSheet" data-kind="bulk" data-field="wash_bin" ${sel.ids.size ? "" : "disabled"}>Move to bin</button>
        <button type="button" class="chip tall" data-act="openSheet" data-kind="bulk" data-field="dry_type" ${sel.ids.size ? "" : "disabled"}>Change dry type</button>
        <button type="button" class="chip tall" data-act="openSheet" data-kind="bulk" data-field="owner" ${sel.ids.size ? "" : "disabled"}>Change owner</button>
        ${ctx.wardrobe ? `<button type="button" class="chip tall" data-act="openSheet" data-kind="setfield" ${sel.ids.size ? "" : "disabled"}>Set field…</button>` : ""}
        <button type="button" class="chip tall" data-act="openSheet" data-kind="confirmDelete" style="color:var(--hub-problem)" ${sel.ids.size ? "" : "disabled"}>Delete</button>
      </div></div>` : "";
  const head = flow
    ? `<div class="page-head"><h1>${lib.esc(FLOW_LABEL[flow] || "Closet")}</h1>
      <button type="button" class="btn" data-act="flowBack">${lib.ICON.back}Home</button></div>`
    : `<div class="page-head"><h1>Closet</h1>
      <button type="button" class="btn" data-act="toggleSelectMode" aria-pressed="${sel.on}">${sel.on ? "Done" : "Select"}</button></div>`;
  const flowChip = flow ? chip(ctx, { label: `Yours · ${FLOW_LABEL[flow]}`, act: "clearFlow", on: true }) : "";
  return `${head}
    <div class="stack">
      <label class="search">${lib.ICON.search}<span class="sr-only">Search garments</span>
        <input type="search" data-input="search" data-keep="search" placeholder="${ctx.wardrobe ? "Search “navy long sleeve”" : "Search name, tag or notes"}" value="${lib.esc(state.filters.q)}"></label>
      ${flowChip ? `<div class="chips" data-section="flow-chip">${flowChip}</div>` : ""}${chipRow(ctx)}${activeTaxChips(ctx)}
      <span class="sub">${list.length} garment${list.length === 1 ? "" : "s"}${ctx.wardrobe && review ? ` · ${review} need review` : ""}</span>
    </div>
    ${grid}${untracked}
    ${sel.on ? bar : `<button type="button" class="fab" data-act="tab" data-tab="add" aria-label="Add garment">${lib.ICON.plus}</button>`}`;
}

// --- sheets ---------------------------------------------------------------------

function facetOptions(ctx, field) {
  const tax = ctx.data.taxonomy || {};
  if (field === "type") return tax.types || [];
  if (field === "subtype") {
    const types = ctx.state.filters.tax.type || [];
    return types.flatMap((t) => (tax.subtypes || {})[t] || []);
  }
  if (field === "colors") return (tax.colors || []).map((c) => c.name);
  if (field === "wear_for") return tax.wear_for || [];
  if (field === "uniform") return ["yes", "no"];
  if (field === "size") return [...new Set(ctx.data.garments.flatMap((g) => values(g, "size")))].sort();
  return tax[field] || [];
}

function filtersSheet(ctx) {
  const { lib, state } = ctx;
  const tax = ctx.data.taxonomy || {};
  const sections = FACETS.map((field) => {
    if (field === "subtype" && !(state.filters.tax.type || []).length) return "";
    const selected = state.filters.tax[field] || [];
    const options = facetOptions(ctx, field)
      .map((value) => ({ value, n: countFor(ctx, field, value), on: selected.includes(value) }))
      .filter((o) => o.n || o.on);
    if (!options.length) return "";
    const colorHex = Object.fromEntries((tax.colors || []).map((c) => [c.name, c.hex]));
    const label = (v) => (field === "size" ? `${v.split(":")[1]} (${v.split(":")[0]})` : field === "wear_for" ? lib.WEAR_FOR_LABEL[v] : field === "uniform" ? (v === "yes" ? "Uniform" : "Not uniform") : lib.capitalize(v));
    return `<div class="facet"><h3>${lib.esc(lib.FIELD_LABEL[field] || "Size")}</h3><div class="chips wrap">${options.map((o) => `
      <button type="button" class="chip" data-act="toggleTax" data-field="${field}" data-value="${lib.esc(o.value)}" aria-pressed="${o.on}">
        ${field === "colors" ? `<span class="dot round" style="background:${colorHex[o.value]}"></span>` : ""}${lib.esc(label(o.value))} <span class="count">${o.n}</span></button>`).join("")}</div></div>`;
  }).join("");
  const ranges = RANGE_FIELDS.map((field) => {
    const [lo, hi] = state.filters.tax[field] || [1, 5];
    const opts = (sel) => [1, 2, 3, 4, 5].map((n) => `<option value="${n}" ${n === sel ? "selected" : ""}>${n}</option>`).join("");
    return `<div class="facet"><h3>${lib.FIELD_LABEL[field]}</h3><div class="row">
      <label class="field" style="flex:1">From<select class="input" data-change="range" data-field="${field}" data-end="0">${opts(lo)}</select></label>
      <label class="field" style="flex:1">To<select class="input" data-change="range" data-field="${field}" data-end="1">${opts(hi)}</select></label></div></div>`;
  }).join("");
  return `<div class="sheet-head"><h2>Filters</h2><button type="button" class="icon-btn plain" data-act="closeSheet" aria-label="Close">${lib.ICON.close}</button></div>
    ${sections}${ranges}
    <div class="row"><button type="button" class="btn" data-act="clearTax">Clear</button><span class="spacer"></span>
      <button type="button" class="btn primary" data-act="closeSheet">Show ${filtered(ctx).length}</button></div>`;
}

function bulkSheet(ctx, field) {
  const { lib, data } = ctx;
  const opts = field === "owner"
    ? [{ id: "", name: "No owner" }, ...data.persons.map((p) => ({ id: p.entity_id, name: p.name }))]
    : (field === "wash_bin" ? data.wash_bins : data.dry_types);
  const title = { wash_bin: "Move to bin", dry_type: "Change dry type", owner: "Change owner" }[field];
  return `<div class="sheet-head"><h2>${title}</h2><button type="button" class="icon-btn plain" data-act="closeSheet" aria-label="Close">${lib.ICON.close}</button></div>
    <div class="swatches">${opts.map((o) => `<button type="button" class="swatch-btn" data-act="bulkApply" data-field="${field}" data-value="${lib.esc(o.id)}">
      ${o.color ? `<span class="sw" style="background:${lib.rgb(o.color)}"></span>` : field === "owner" ? `<span class="avatar">${lib.esc(lib.initials(o.name))}</span>` : ""}${lib.esc(o.name)}</button>`).join("")}</div>`;
}

function setFieldSheet(ctx) {
  const { lib, state } = ctx;
  const sheet = state.sheet;
  const tax = ctx.data.taxonomy || {};
  if (!sheet.field) {
    return `<div class="sheet-head"><h2>Set field…</h2><button type="button" class="icon-btn plain" data-act="closeSheet" aria-label="Close">${lib.ICON.close}</button></div>
      <p class="hint" style="margin:0">Applies to ${state.select.ids.size} garment(s). Values you set are locked: re-describing won't change them.</p>
      <div class="chips wrap">${BULK_SET_FIELDS.map((f) => `<button type="button" class="chip tall" data-act="pickSetField" data-field="${f}">${lib.esc(lib.FIELD_LABEL[f])}</button>`).join("")}</div>`;
  }
  const field = sheet.field;
  let options;
  if (field === "uniform") options = [{ v: true, l: "Uniform" }, { v: false, l: "Not uniform" }];
  else if (field === "wear_for") options = (tax.wear_for || []).map((v) => ({ v, l: lib.WEAR_FOR_LABEL[v] }));
  else if (RANGE_FIELDS.includes(field)) options = [1, 2, 3, 4, 5].map((v) => ({ v, l: String(v) }));
  else if (field === "subtype") options = [...new Set(Object.values(tax.subtypes || {}).flat())].map((v) => ({ v, l: lib.capitalize(v) }));
  else if (field === "colors") options = (tax.colors || []).map((c) => ({ v: c.name, l: lib.capitalize(c.name), hex: c.hex }));
  else options = (field === "type" ? tax.types : tax[field] || []).map((v) => ({ v, l: lib.capitalize(v) }));
  const multi = LIST_FIELDS.includes(field);
  const picked = sheet.picked || [];
  return `<div class="sheet-head"><button type="button" class="icon-btn plain" data-act="pickSetField" data-field="" aria-label="Back">${lib.ICON.back}</button>
      <h2 style="flex:1">${lib.esc(lib.FIELD_LABEL[field])}</h2><button type="button" class="icon-btn plain" data-act="closeSheet" aria-label="Close">${lib.ICON.close}</button></div>
    <div class="chips wrap">${options.map((o) => `<button type="button" class="chip tall" data-act="${multi ? "pickSetValue" : "applySetField"}" data-value='${lib.esc(JSON.stringify(o.v))}' aria-pressed="${picked.includes(o.v)}">
      ${o.hex ? `<span class="dot round" style="background:${o.hex}"></span>` : ""}${lib.esc(o.l)}</button>`).join("")}</div>
    ${multi ? `<button type="button" class="btn primary block" data-act="applySetField" data-value='${lib.esc(JSON.stringify(picked))}'>Set ${picked.length || "none"}</button>` : ""}`;
}

function matchSheet(ctx) {
  const { lib, data, state } = ctx;
  const card = (data.purchases?.cards || []).find((c) => c.id === state.sheet.field);
  if (!card) return `<p>That purchase is gone.</p>`;
  const q = (state.sheet.q || "").toLowerCase().trim();
  const garments = data.garments
    .filter((g) => !q || `${g.name} ${g.brand || ""} ${ctx.personName(g.owner)}`.toLowerCase().includes(q))
    .sort((a, b) => a.name.localeCompare(b.name))
    .slice(0, 40);
  const left = Number(card.remaining ?? card.quantity ?? 1);
  const one = state.sheet.units === 1;
  const units = left > 1 ? `<div class="chips" role="group" aria-label="How many">
      <button type="button" class="chip" data-act="matchUnits" data-units="all" aria-pressed="${!one}">All ${left} for one garment</button>
      <button type="button" class="chip" data-act="matchUnits" data-units="1" aria-pressed="${one}">1 of ${left} (one garment each)</button></div>` : "";
  return `<div class="sheet-head"><h2>Match “${lib.esc(card.name)}”</h2><button type="button" class="icon-btn plain" data-act="closeSheet" aria-label="Close">${lib.ICON.close}</button></div>
    ${units}<label class="search">${lib.ICON.search}<span class="sr-only">Search garments</span>
      <input type="search" data-input="matchSearch" data-keep="matchSearch" placeholder="Search garments" value="${lib.esc(state.sheet.q || "")}"></label>
    <div class="stack">${garments.map((g) => `<button type="button" class="pick-row" data-act="matchPurchase" data-card="${lib.esc(card.id)}" data-id="${g.id}">
      <span class="avatar">${lib.esc(lib.initials(g.name))}</span><span style="flex:1;text-align:left">${lib.esc(g.name)}</span><span class="sub">${lib.esc(ctx.personName(g.owner))}</span></button>`).join("") || `<span class="hint">No garments match.</span>`}</div>`;
}

function assignSheet(ctx) {
  const { lib, data, state } = ctx;
  const target = state.sheet.field;
  const bulk = target === "__selected";
  const card = bulk ? null : (data.purchases?.cards || []).find((c) => c.id === target);
  if (!bulk && !card) return `<p>That purchase is gone.</p>`;
  const title = bulk ? `Assign ${state.pselect?.ids?.size || 0} purchases` : `Assign “${lib.esc(card.name)}”`;
  const current = card?.owner ?? null;
  const people = [{ entity_id: "", name: "Unassigned" }, ...(data.persons || [])];
  return `<div class="sheet-head"><h2>${title}</h2><button type="button" class="icon-btn plain" data-act="closeSheet" aria-label="Close">${lib.ICON.close}</button></div>
    <div class="stack">${people.map((p) => `<button type="button" class="pick-row" data-act="assignPurchase" data-owner="${lib.esc(p.entity_id)}" aria-pressed="${(current || "") === p.entity_id}">
      <span class="avatar">${lib.esc(lib.initials(p.name))}</span><span style="flex:1;text-align:left">${lib.esc(p.name)}</span>${card?.suggested_owner === p.entity_id ? `<span class="sub">Suggested</span>` : ""}</button>`).join("")}</div>`;
}

// v0.3.9: "Tried — returning" on an unassigned card: whose was it?
function tryonWhoSheet(ctx) {
  const { lib, data, state } = ctx;
  const card = [...(data.purchases?.cards || []), ...(data.purchases?.archived || [])].find((c) => c.id === state.sheet.field);
  if (!card) return `<p>That purchase is gone.</p>`;
  const people = [...(data.persons || [])].sort((a, b) => (b.entity_id === data.me) - (a.entity_id === data.me));
  return `<div class="sheet-head"><h2>Whose was this?</h2><button type="button" class="icon-btn plain" data-act="closeSheet" aria-label="Close">${lib.ICON.close}</button></div>
    <p class="sub" style="margin:0 0 8px">${lib.esc(card.name)}: tried and going back.</p>
    <div class="stack" data-section="tryon-who">${people.map((p) => `<button type="button" class="pick-row" data-act="triedReturning" data-card="${lib.esc(card.id)}" data-owner="${lib.esc(p.entity_id)}" aria-pressed="${state.sheet.picked === p.entity_id}">
      <span class="avatar">${lib.esc(lib.initials(p.name))}</span><span style="flex:1;text-align:left">${lib.esc(p.name)}</span>${p.entity_id === data.me ? '<span class="sub">You</span>' : ""}</button>`).join("")}</div>`;
}

function mergeSheet(ctx) {
  const { lib, data, state } = ctx;
  const card = (data.purchases?.cards || []).find((c) => c.id === state.sheet.field);
  if (!card) return `<p>That purchase is gone.</p>`;
  const others = [...(data.purchases?.cards || []), ...(data.purchases?.archived || [])].filter((c) => c.id !== card.id && c.status !== "matched");
  return `<div class="sheet-head"><h2>Merge “${lib.esc(card.name)}” with…</h2><button type="button" class="icon-btn plain" data-act="closeSheet" aria-label="Close">${lib.ICON.close}</button></div>
    <span class="hint">The two cards become one, with both purchases and quantities.</span>
    <div class="stack">${others.map((o) => lib.purchaseCard(o, { act: "mergePurchase", attrs: `data-other="${lib.esc(o.id)}"` })).join("") || `<span class="hint">No other cards to merge with.</span>`}</div>`;
}

// v0.2.8: link an unknown tag to a garment without one, most likely first.
function linkTagSheet(ctx) {
  const { lib, data, state } = ctx;
  const uid = state.sheet.field;
  const list = state.sheet.candidates || (data.garments || []).filter((g) => g.tagged === false);
  const desc = (g) => [g.description?.type, (g.description?.colors || [])[0]?.name, ctx.personName(g.owner)].filter(Boolean).join(" · ");
  return `<div class="sheet-head"><h2>Link tag …${lib.esc(String(uid || "").slice(-6))} to</h2><button type="button" class="icon-btn plain" data-act="closeSheet" aria-label="Close">${lib.ICON.close}</button></div>
    <span class="hint">Garments without a tag, most likely first.</span>
    <div class="stack">${list.map((g) => `<button type="button" class="pick-row" data-act="linkTag" data-id="${g.id}">
      <span class="avatar">${lib.esc(lib.initials(g.name))}</span><span style="flex:1;text-align:left">${lib.esc(g.name)}</span><span class="sub">${lib.esc(desc(g))}</span></button>`).join("") || `<span class="hint">Every garment has a tag.</span>`}</div>`;
}

export async function loadCandidates(ctx, uid) {
  const res = await ctx.ws("unknown/link_candidates", { uid });
  if (res && ctx.state.sheet?.kind === "linkTag") { ctx.state.sheet.candidates = res.garments; ctx.render(); }
}

// v0.2.8: "Move tag here" picks the garment the tag is on now (no typing).
function moveTagSheet(ctx) {
  const { lib, data, state } = ctx;
  const target = ctx.garment(state.sheet.field);
  if (!target) return `<p>That garment is gone.</p>`;
  const q = (state.sheet.q || "").toLowerCase().trim();
  const rows = [];
  for (const g of data.garments) {
    if (g.id === target.id || !(g.uids || []).length) continue;
    if (q && !`${g.name} ${ctx.personName(g.owner)} ${g.description?.type || ""}`.toLowerCase().includes(q)) continue;
    for (const uid of g.uids) rows.push({ g, uid, many: g.uids.length > 1 });
  }
  rows.sort((a, b) => a.g.name.localeCompare(b.g.name));
  return `<div class="sheet-head"><h2>Move a tag to “${lib.esc(target.name)}”</h2><button type="button" class="icon-btn plain" data-act="closeSheet" aria-label="Close">${lib.ICON.close}</button></div>
    <span class="hint">Pick the garment the tag is on now.</span>
    <label class="search">${lib.ICON.search}<span class="sr-only">Search garments</span>
      <input type="search" data-input="matchSearch" data-keep="matchSearch" placeholder="Search garments" value="${lib.esc(state.sheet.q || "")}"></label>
    <div class="stack">${rows.slice(0, 60).map(({ g, uid, many }) => {
      const url = lib.coverThumb(g);
      const meta = [ctx.personName(g.owner), g.description?.type, many ? `tag …${uid.slice(-6)}` : null].filter(Boolean).join(" · ");
      return `<button type="button" class="pick-row" data-act="pickMoveTag" data-id="${g.id}" data-uid="${lib.esc(uid)}">
        <span class="avatar">${url ? `<img src="${lib.esc(url)}" alt="" style="width:100%;height:100%;object-fit:cover;border-radius:inherit">` : lib.esc(lib.initials(g.name))}</span>
        <span style="flex:1;text-align:left">${lib.esc(g.name)}</span><span class="sub">${lib.esc(meta)}</span></button>`;
    }).join("") || `<span class="hint">No other garment has a tag.</span>`}</div>`;
}

export function renderSheet(ctx) {
  const { lib, state } = ctx;
  const sheet = state.sheet;
  let inner = "";
  if (sheet.kind === "filters") inner = filtersSheet(ctx);
  else if (sheet.kind === "bulk") inner = bulkSheet(ctx, sheet.field);
  else if (sheet.kind === "setfield") inner = setFieldSheet(ctx);
  else if (sheet.kind === "matchPurchase") inner = matchSheet(ctx);
  else if (sheet.kind === "assignPurchase") inner = assignSheet(ctx);
  else if (sheet.kind === "tryonWho") inner = tryonWhoSheet(ctx);
  else if (sheet.kind === "washerFind") inner = ctx.mods.settings.washerFindSheet(ctx);
  else if (sheet.kind === "wearing") inner = ctx.mods.home.wearingSheet(ctx);
  else if (sheet.kind === "linkTag") inner = linkTagSheet(ctx);
  else if (sheet.kind === "moveTag") inner = moveTagSheet(ctx);
  else if (sheet.kind === "mergePurchase") inner = mergeSheet(ctx);
  else if (sheet.kind === "confirmDelete") {
    inner = `<h2>Delete ${state.select.ids.size} garment(s)?</h2><p class="hint" style="margin:0">Their tags become unknown again. This can't be undone.</p>
      <div class="row"><button type="button" class="btn" data-act="closeSheet">Cancel</button><span class="spacer"></span><button type="button" class="btn primary" style="background:var(--hub-problem)" data-act="bulkDelete">Delete</button></div>`;
  }
  return `<div class="scrim" data-act="closeSheet"></div><div class="sheet" role="dialog" aria-modal="true">${inner}</div>`;
}

// --- actions ---------------------------------------------------------------------

const toggle = (list, value) => (list.includes(value) ? list.filter((v) => v !== value) : [...list, value]);

export const actions = {
  openGarment: (ctx, el) => ctx.open(el.dataset.id),
  toggleFilter(ctx, el) {
    const f = ctx.state.filters;
    f[el.dataset.field] = toggle(f[el.dataset.field], el.dataset.value);
    ctx.render();
  },
  toggleFlag(ctx, el) {
    ctx.state.filters[el.dataset.flag] = !ctx.state.filters[el.dataset.flag];
    ctx.render();
  },
  toggleTax(ctx, el) {
    const tax = ctx.state.filters.tax;
    const field = el.dataset.field;
    tax[field] = toggle(tax[field] || [], el.dataset.value);
    if (!tax[field].length) delete tax[field];
    if (field === "type" && !tax.type) delete tax.subtype;
    ctx.render();
  },
  clearTax(ctx, el) {
    if (el.dataset.field) delete ctx.state.filters.tax[el.dataset.field];
    else ctx.state.filters.tax = {};
    ctx.render();
  },
  clearFilters(ctx) {
    ctx.state.filters = { q: "", owner: [], location: [], bin: [], tag: null, needsPhoto: false, needsReview: false, careConfirm: false, archived: false, purchases: false, tax: {}, flow: null };
    ctx.render();
  },
  search(ctx, el) { ctx.state.filters.q = el.value; ctx.render(); },
  // v0.3.15: drop the flow filter (all garments), or go back to Home.
  clearFlow(ctx) { ctx.state.filters.flow = null; ctx.render(); },
  flowBack(ctx) { ctx.state.filters.flow = null; ctx.go("home"); },
  tagFilter(ctx, el) { ctx.state.filters.tag = ctx.state.filters.tag === el.dataset.value ? null : el.dataset.value; ctx.render(); },
  toggleCareConfirm(ctx) {
    ctx.state.filters.careConfirm = !ctx.state.filters.careConfirm;
    ctx.state.filters.purchases = false;
    ctx.state.filters.tryons = false;
    ctx.render();
  },
  carePick(ctx, el) {
    const picks = { ...(ctx.state.carePicks || {}) };
    picks[el.dataset.garment] = { ...(picks[el.dataset.garment] || {}), [el.dataset.field]: el.dataset.value };
    ctx.update({ carePicks: picks });
  },
  async careConfirmRow(ctx, el) {
    const pick = (ctx.state.carePicks || {})[el.dataset.garment] || {};
    const res = await ctx.ws("care/confirm", { garment_id: el.dataset.garment, ...pick });
    if (!res) return;
    const picks = { ...(ctx.state.carePicks || {}) };
    delete picks[el.dataset.garment];
    ctx.state.carePicks = picks;
    ctx.toast(res.rule ? `Saved · learned: ${res.rule.text}` : "Confirmed");
    ctx.reload();
  },
  async careAcceptAll(ctx) {
    const res = await ctx.ws("care/bulk_confirm", { accept_high: true });
    if (res) { ctx.toast(`${res.done.length} confirmed`); ctx.reload(); }
  },
  // v0.3.16: one card (its Review button, photo or title) or all of them.
  reviewOne(ctx, el) {
    const card = reviewCards(ctx).find((c) => c.id === el.dataset.card);
    if (!card) return;
    ctx.update({ review: freshReview(ctx, card, { all: false, scroll: window.scrollY || 0, seen: [card.id] }) });
    window.scrollTo?.(0, 0);
  },
  reviewStart(ctx) {
    const first = reviewCards(ctx)[0];
    if (!first) return;
    ctx.update({ review: freshReview(ctx, first, { all: true, scroll: window.scrollY || 0, seen: [first.id] }) });
    window.scrollTo?.(0, 0);
  },
  reviewDone(ctx) {
    const y = ctx.state.review?.scroll || 0;
    ctx.update({ review: null });
    setTimeout(() => window.scrollTo?.(0, y), 0);
  },
  reviewSkip(ctx) {
    const r = ctx.state.review;
    const cards = reviewCards(ctx);
    const i = cards.findIndex((c) => c.id === r.cardId);
    const next = cards.slice(i + 1).find((c) => !(r.seen || []).includes(c.id));
    if (!next) { ctx.update({ review: { ...r, cardId: null, step: "owner" } }); return; }
    ctx.update({ review: freshReview(ctx, next, { all: true, scroll: r.scroll, seen: [...(r.seen || []), next.id], added: r.added, owner: r.owner }) });
  },
  reviewOwner(ctx, el) { ctx.update({ review: { ...ctx.state.review, owner: el.dataset.owner || null } }); },
  async reviewStep(ctx, el) {
    const r = ctx.state.review;
    // Leaving the owner step: the wash bin / dry type suggestion for that person.
    if (r.step === "owner" && el.dataset.step === "details") {
      const res = await ctx.ws("purchases/review_values", { card_id: r.cardId, owner: r.owner || null });
      if (res) {
        const now = ctx.state.review;
        const touched = now.touched || [];
        const f = res.fields || {};
        const src = { ...(now.src || {}) };
        const next = { ...now };
        for (const k of ["wash_bin", "dry_type"]) {
          if (touched.includes(k)) continue;
          next[k] = f[k] ? f[k].value : "";
          if (f[k]) src[k] = f[k].source; else delete src[k];
        }
        ctx.update({ review: { ...next, src, step: "details" } });
        return;
      }
    }
    ctx.update({ review: { ...r, step: el.dataset.step } });
  },
  reviewPick(ctx, el) {
    const r = ctx.state.review;
    const src = { ...(r.src || {}) };
    if (src[el.dataset.field] === "suggested" && el.dataset.value !== r[el.dataset.field]) delete src[el.dataset.field];
    ctx.update({ review: { ...r, [el.dataset.field]: el.dataset.value, src, touched: [...new Set([...(r.touched || []), el.dataset.field])] } });
  },
  reviewDetails(ctx, form) {
    const fd = new FormData(form);
    const r = ctx.state.review;
    const next = { ...r, step: "care" };
    const src = { ...(r.src || {}) };
    for (const k of form.dataset.structured ? ["name", "brand"] : REVIEW_TEXT) {
      const v = String(fd.get(k) || "").trim();
      if (v !== (r[k] || "")) delete src[k]; // edited: no longer "from email"
      next[k] = v;
    }
    ctx.update({ review: { ...next, src } });
  },
  reviewCare(ctx, form) {
    const fd = new FormData(form);
    ctx.update({ review: { ...ctx.state.review, later: fd.get("later") === "on", step: "finish" } });
  },
  async reviewAdd(ctx, el) {
    const r = ctx.state.review;
    const care = r.later ? "later" : (r.wash_bin || r.dry_type)
      ? Object.fromEntries([["wash_bin", r.wash_bin], ["dry_type", r.dry_type]].filter(([, v]) => v))
      : "accept";
    // v0.3.18: the pickers' values go as `review`; color, material and care
    // text then come from them (the server writes the care words).
    const text = r.sv ? ["brand"] : ["brand", "color", "material", "care"];
    const fields = Object.fromEntries(text.map((k) => [k, r[k] || null]));
    if (r.name) fields.name = r.name;
    const payload = { card_id: r.cardId, care, size: r.sv ? null : r.size || null, fields };
    if (r.sv) payload.review = ctx.mods.review.payload(r);
    if (ctx.data.role !== "member") payload.owner = r.owner || null;
    ctx.update({ review: { ...r, busy: true } });
    const res = await ctx.ws("purchases/new_garment", payload);
    if (!res) { ctx.update({ review: { ...ctx.state.review, busy: false } }); return; }
    const tag = el.dataset.tag === "1";
    if (tag) await ctx.ws("garment/attach_tag", { garment_id: res.id });
    await ctx.reload();
    ctx = ctx.fresh ? ctx.fresh() : ctx; // the cards as they are now
    const done = { ...ctx.state.review, busy: false, added: r.added + 1, garmentId: res.id, garmentName: res.name };
    // The top Review moves on to the next card unless this order has more.
    if (r.all && !tag && !nextInOrder(ctx, done)) {
      const next = reviewCards(ctx).find((c) => !(done.seen || []).includes(c.id));
      ctx.toast(`${res.name} added to the closet`);
      ctx.update({ review: next ? freshReview(ctx, next, { all: true, scroll: r.scroll, seen: [...done.seen, next.id], added: done.added, owner: r.owner }) : { ...done, cardId: null } });
      return;
    }
    // One card, nothing else from this order, wardrobe only: back to Purchases.
    if (!r.all && !tag && !nextInOrder(ctx, done)) {
      ctx.toast(`${res.name} added to the closet`);
      ctx.state.review = done;
      actions.reviewDone(ctx);
      return;
    }
    ctx.update({ review: { ...done, step: tag ? "tag" : "added" } });
  },
  reviewNextInOrder(ctx) {
    const r = ctx.state.review;
    const next = nextInOrder(ctx, r);
    if (!next) { actions.reviewDone(ctx); return; }
    ctx.update({ review: freshReview(ctx, next, { all: r.all, scroll: r.scroll, seen: [...new Set([...(r.seen || []), next.id])], added: r.added, owner: r.owner }) });
  },
  async reviewNotClothing(ctx, el) {
    if (await ctx.ws("purchases/dismiss", { card_id: el.dataset.card, not_clothing: true })) {
      ctx.toast("Marked not clothing");
      await ctx.reload();
      ctx = ctx.fresh ? ctx.fresh() : ctx;
      if (ctx.state.review?.all) actions.reviewSkip(ctx); else actions.reviewDone(ctx);
    }
  },
  toggleTryons(ctx) {
    ctx.state.filters.tryons = !ctx.state.filters.tryons;
    ctx.state.filters.purchases = false;
    ctx.state.filters.careConfirm = false;
    ctx.render();
  },
  tryonWho: (ctx, el) => ctx.update({ tryonOwner: el.dataset.owner }),
  async triedReturning(ctx, el) {
    // v0.3.9: an unassigned card asks "Whose was this?" (the acting person first).
    const card = [...(ctx.data.purchases?.cards || []), ...(ctx.data.purchases?.archived || [])].find((c) => c.id === el.dataset.card);
    if (card && !card.owner && ctx.data.role !== "member" && !el.dataset.owner) {
      ctx.update({ sheet: { kind: "tryonWho", field: card.id, picked: ctx.data.me || null } });
      return;
    }
    const payload = { card_id: el.dataset.card };
    if (el.dataset.owner) payload.owner = el.dataset.owner;
    ctx.state.sheet = null;
    const res = await ctx.ws("tryon/from_card", payload);
    if (!res) return;
    ctx.toast("Added to Tried & returned", false, { label: "Add a reason", run: () => { ctx.state.filters.purchases = false; ctx.state.filters.tryons = true; ctx.render(); } });
    ctx.reload();
  },
  async tryonReason(ctx, el) {
    const owner = Object.values(ctx.data.tryons || {});
    const rec = owner.flatMap((t) => [...t.items, ...t.tried_in_store]).find((r) => r.id === el.dataset.tryon);
    if (!rec) return;
    const set = new Set(rec.reasons || []);
    if (set.has(el.dataset.reason)) set.delete(el.dataset.reason); else set.add(el.dataset.reason);
    if (await ctx.ws("tryon/update", { tryon_id: rec.id, reasons: [...set].slice(0, 5) })) ctx.reload();
  },
  async tryonOutcome(ctx, el) {
    if (await ctx.ws("tryon/update", { tryon_id: el.dataset.tryon, outcome: el.dataset.outcome })) ctx.reload();
  },
  async tryonDelete(ctx, el) {
    if (!window.confirm("Remove this from Tried & returned?")) return;
    if (await ctx.ws("tryon/delete", { tryon_id: el.dataset.tryon })) ctx.reload();
  },
  async readLabel(ctx, input) {
    const file = input.files && input.files[0];
    if (!file) return;
    ctx.state.busy = { ...(ctx.state.busy || {}), label: true };
    ctx.render();
    const small = await ctx.lib.downscaleIfHuge(file);
    const data = await new Promise((resolve) => { const r = new FileReader(); r.onload = () => resolve(String(r.result).split(",")[1]); r.readAsDataURL(small); });
    const owners = Object.keys(ctx.data.tryons || {});
    const owner = owners.includes(ctx.state.tryonOwner) ? ctx.state.tryonOwner : owners[0];
    const res = await ctx.ws("tryon/read_label", { content_type: small.type || "image/jpeg", data, ...(owner ? { owner } : {}) });
    ctx.state.busy = { ...(ctx.state.busy || {}), label: false };
    if (res) ctx.state.instore = { ...(ctx.state.instore || {}), ...Object.fromEntries(Object.entries(res).filter(([, v]) => v != null)), store: ctx.state.instore?.store || res.brand || "" };
    ctx.render();
  },
  async instoreAdd(ctx, form, ev) {
    const fd = new FormData(form);
    const outcome = ev?.submitter?.value || "not_bought";
    const text = (n) => (fd.get(n) || "").toString().trim();
    const owners = Object.keys(ctx.data.tryons || {});
    const owner = owners.includes(ctx.state.tryonOwner) ? ctx.state.tryonOwner : undefined;
    const payload = { outcome, reasons: fd.getAll("reason").map(String) };
    for (const k of ["store", "brand", "name", "size"]) if (text(k)) payload[k] = text(k);
    if (text("price")) payload.price = Number(text("price"));
    if (owner) payload.owner = owner;
    if (!payload.name && !payload.brand) { ctx.toast("Add what it was, or the brand", true); return; }
    const res = await ctx.ws("tryon/add", payload);
    if (!res) return;
    ctx.state.instore = {};
    ctx.toast(outcome === "kept" ? "Added to your closet (no tag yet)" : "Saved");
    ctx.reload();
  },
  togglePurchases(ctx) {
    ctx.state.filters.purchases = !ctx.state.filters.purchases;
    ctx.state.filters.archivedPurchases = false;
    ctx.state.filters.careConfirm = false;
    ctx.state.review = null;
    ctx.render();
  },
  purchasesView(ctx, el) { ctx.state.filters.archivedPurchases = el.dataset.view === "archived"; ctx.render(); },
  async restorePurchase(ctx, el) {
    const res = await ctx.ws("purchases/restore", { card_id: el.dataset.card });
    if (res) { ctx.toast(res.photos?.length ? "Restored" : "Restored (no photo)"); ctx.reload(); }
  },
  async markUniform(ctx, el) {
    const res = await ctx.ws("purchases/uniform", { store_key: el.dataset.store, accept: true });
    if (res) { ctx.toast(`Marked ${res.updated} garment(s) as uniform`); ctx.reload(); }
  },
  async declineUniform(ctx, el) {
    if (await ctx.ws("purchases/uniform", { store_key: el.dataset.store, accept: false })) ctx.reload();
  },
  matchSearch(ctx, el) { ctx.state.sheet.q = el.value; ctx.render(); },
  matchUnits(ctx, el) { ctx.state.sheet.units = el.dataset.units === "1" ? 1 : null; ctx.render(); },
  purchaseOwner(ctx, el) { ctx.state.filters.purchaseOwner = el.dataset.owner; ctx.render(); },
  togglePurchaseSelectMode(ctx) {
    const on = !(ctx.state.pselect?.on);
    ctx.state.pselect = { on, ids: new Set() };
    ctx.render();
  },
  togglePurchaseSelect(ctx, el) {
    const ids = ctx.state.pselect.ids;
    if (ids.has(el.dataset.card)) ids.delete(el.dataset.card); else ids.add(el.dataset.card);
    ctx.render();
  },
  async purchaseQty(ctx, el) {
    if (await ctx.ws("purchases/set_quantity", { card_id: el.dataset.card, quantity: Number(el.dataset.qty) })) ctx.reload();
  },
  async purchaseQtyReset(ctx, el) {
    if (await ctx.ws("purchases/set_quantity", { card_id: el.dataset.card, quantity: null })) ctx.reload();
  },
  async splitPurchase(ctx, el) {
    if (await ctx.ws("purchases/split", { card_id: el.dataset.card, purchase_id: el.dataset.line })) { ctx.toast("Split into its own card"); ctx.reload(); }
  },
  async mergePurchase(ctx, el) {
    const res = await ctx.ws("purchases/merge", { card_id: ctx.state.sheet.field, other_id: el.dataset.other });
    if (res) { ctx.toast(`Merged: ×${res.quantity}`); ctx.update({ sheet: null }); ctx.reload(); }
  },
  async assignPurchase(ctx, el) {
    const target = ctx.state.sheet.field;
    const ids = target === "__selected" ? [...(ctx.state.pselect?.ids || [])] : [target];
    const owner = el.dataset.owner || null;
    if (await ctx.ws("purchases/assign", { card_ids: ids, owner })) {
      ctx.toast(owner ? `Assigned to ${ctx.personName(owner)}` : "Unassigned");
      if (target === "__selected") ctx.state.pselect = { on: false, ids: new Set() };
      ctx.update({ sheet: null });
      ctx.reload();
    }
  },
  async matchPurchase(ctx, el) {
    const units = ctx.state.sheet?.units === 1 ? { units: 1 } : {};
    const res = await ctx.ws("purchases/match", { card_id: el.dataset.card, garment_id: el.dataset.id, ...units });
    if (res) { ctx.toast(`Matched to ${res.name}`); ctx.update({ sheet: null }); ctx.reload(); }
  },
  async dismissPurchase(ctx, el) {
    if (await ctx.ws("purchases/dismiss", { card_id: el.dataset.card })) { ctx.toast("Dismissed"); ctx.reload(); }
  },
  async notClothing(ctx, el) {
    if (await ctx.ws("purchases/dismiss", { card_id: el.dataset.card, not_clothing: true })) {
      ctx.toast("Got it — that product won't show up again");
      ctx.reload();
    }
  },
  async checkPurchases(ctx) {
    ctx.state.busy = { ...(ctx.state.busy || {}), check: true };
    ctx.render();
    const res = await ctx.ws("purchases/check", {});
    ctx.state.busy = { ...(ctx.state.busy || {}), check: false };
    if (res) ctx.toast(res.skipped ? "A check is already running" : `${res.new_cards || 0} new, ${res.updated_cards || 0} updated`);
    ctx.reload();
  },
  range(ctx, el) {
    const field = el.dataset.field;
    const current = ctx.state.filters.tax[field] || [1, 5];
    current[Number(el.dataset.end)] = Number(el.value);
    if (current[0] > current[1]) current.reverse();
    ctx.state.filters.tax[field] = current;
    if (current[0] === 1 && current[1] === 5) delete ctx.state.filters.tax[field];
    ctx.render();
  },
  toggleSelectMode(ctx) {
    ctx.state.select = { on: !ctx.state.select.on, ids: new Set() };
    ctx.render();
  },
  toggleSelect(ctx, el) {
    const ids = ctx.state.select.ids;
    if (ids.has(el.dataset.id)) ids.delete(el.dataset.id); else ids.add(el.dataset.id);
    ctx.render();
  },
  selectAll(ctx) {
    ctx.state.select.ids = new Set(filtered(ctx).map((g) => g.id));
    ctx.render();
  },
  openSheet(ctx, el) {
    ctx.update({ sheet: { kind: el.dataset.kind, field: el.dataset.field || null, picked: [] } });
    if (el.dataset.kind === "linkTag") loadCandidates(ctx, el.dataset.field);
  },
  async pickMoveTag(ctx, el) {
    const target = ctx.garment(ctx.state.sheet?.field);
    const source = ctx.garment(el.dataset.id);
    if (!target || !source) return;
    if (!window.confirm(`Move tag from ${source.name} to ${target.name}?`)) return;
    const res = await ctx.ws("garment/attach_tag", { garment_id: target.id, uid: el.dataset.uid, move: true });
    if (res) { ctx.toast(`Tag moved to ${target.name}`); ctx.update({ sheet: null }); ctx.reload(); }
  },
  async linkTag(ctx, el) {
    const uid = ctx.state.sheet?.field;
    const res = await ctx.ws("garment/attach_tag", { garment_id: el.dataset.id, uid });
    if (res) { ctx.toast(`Linked to ${res.garment.name}`); ctx.update({ sheet: null }); ctx.reload(); }
  },
  closeSheet(ctx) { ctx.update({ sheet: null }); },
  pickSetField(ctx, el) { ctx.update({ sheet: { ...ctx.state.sheet, field: el.dataset.field || null, picked: [] } }); },
  pickSetValue(ctx, el) {
    const value = JSON.parse(el.dataset.value);
    ctx.state.sheet.picked = toggle(ctx.state.sheet.picked || [], value);
    ctx.render();
  },
  async applySetField(ctx, el) {
    const ids = [...ctx.state.select.ids];
    const res = await ctx.ws("garment/set_field", { garment_ids: ids, field: ctx.state.sheet.field, value: JSON.parse(el.dataset.value) });
    if (res) { ctx.toast(`Updated ${res.updated} garment(s)`); ctx.update({ sheet: null }); }
  },
  async bulkApply(ctx, el) {
    const ids = [...ctx.state.select.ids];
    const field = el.dataset.field;
    const res = field === "owner"
      ? await ctx.ws("garment/set_field", { garment_ids: ids, field: "owner", value: el.dataset.value || null })
      : await ctx.ws("reassign", { field, to: el.dataset.value, garment_ids: ids });
    if (res) { ctx.toast(`Updated ${res.moved ?? res.updated} garment(s)`); ctx.update({ sheet: null }); }
  },
  async bulkDelete(ctx) {
    const ids = [...ctx.state.select.ids];
    let done = 0;
    for (const id of ids) if (await ctx.ws("garment/delete", { garment_id: id })) done += 1;
    ctx.state.select = { on: false, ids: new Set() };
    ctx.toast(`Deleted ${done} garment(s)`);
    ctx.update({ sheet: null });
  },
};
