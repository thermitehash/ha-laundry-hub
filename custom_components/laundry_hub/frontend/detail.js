// Garment detail: photo carousel, status, bin/dry type, wardrobe details and
// description (with per-field locks and "Reset to AI"), recent taps, ⋯ menu.

const DESC_SINGLE = ["type", "subtype", "pattern", "sleeve_length", "neckline", "length", "fit", "rise"];
const DESC_MULTI = ["colors", "material", "seasons", "occasions"];
const DESC_SCALE = ["formality", "warmth"];
const EVENT_LABEL = { in_wash: "Into the wash", drying: "To drying", put_away: "Put away", unknown: "Tapped", wearing: "Taken out", pile: "On the pile" };
// v0.3.0 fit steps: two-sided, 0 = just right. Wording stays neutral.
const TIGHT = [[-2, "Tight"], [-1, "Snug"], [0, "Just right"], [1, "Loose"], [2, "Baggy"]];
const LONG = [[-2, "Short"], [-1, "A bit short"], [0, "Just right"], [1, "A bit long"], [2, "Long"]];
const LOOK = [[1, "1"], [2, "2"], [3, "3"], [4, "4"], [5, "5"]];

// The fit question for one garment (Home and the garment page). Tightness
// first; then an optional follow-up card for length and look & feel.
export function fitCard(ctx, g) {
  const { lib } = ctx;
  const q = g.fit_question;
  if (!q) return "";
  const btns = (field, steps) => `<div class="seg" role="group">${steps.map(([v, label]) => `<button type="button" class="btn small" data-act="fitAnswer" data-garment="${g.id}" data-field="${field}" data-value="${v}">${lib.esc(label)}</button>`).join("")}</div>`;
  let body;
  if (q.stage === "still_fits") {
    body = `<div class="row wrap"><button type="button" class="btn small" data-act="fitAnswer" data-garment="${g.id}" data-field="still_fits" data-value="1">Yes</button>
      <button type="button" class="btn small" data-act="fitAnswer" data-garment="${g.id}" data-field="still_fits" data-value="0">No</button></div>`;
  } else if (q.stage === "details") {
    const label = (q.length_label || "length").replace(/^./, (c) => c.toUpperCase());
    body = `<span class="sub">${lib.esc(label)}</span>${btns("length", LONG)}<span class="sub">Look &amp; feel (1–5)</span>${btns("look", LOOK)}`;
  } else {
    body = btns("tightness", TIGHT);
  }
  return `<div class="card stack" data-section="fit-question"><strong>${lib.esc(q.stage === "details" ? `A bit more about the ${g.name}? (optional)` : q.text)}</strong>${body}
    <div class="row wrap"><button type="button" class="link" data-act="fitSkip" data-garment="${g.id}">${q.stage === "details" ? "Done" : "Skip"}</button>
      <button type="button" class="link" data-act="fitPause" data-owner="${lib.esc(g.owner || "")}">Pause 30 days</button></div></div>`;
}

// After two extreme ratings: a suggestion only, never automatic.
export function retireCard(ctx, g) {
  const { lib } = ctx;
  return `<div class="card stack" data-section="retire"><strong>Time to retire the ${lib.esc(g.name)}?</strong>
    <span class="sub">The last two fit checks weren't great. Nothing changes unless you decide.</span>
    <div class="row wrap"><button type="button" class="btn small" data-act="openGarment" data-id="${g.id}">Open</button>
      <button type="button" class="btn small" data-act="fitKeep" data-garment="${g.id}">Keep it</button></div></div>`;
}

function statusChip(ctx, g) {
  const where = ctx.lib.whereLabel(g, ctx.zoneName);
  const text = g.state === "put_away" && g.location ? `In ${where.text}` : where.long || where.text;
  return `<span class="status-chip ${g.missing ? "warn" : ""}">${ctx.lib.esc(g.missing ? `Missing · ${text}` : text)}</span>`;
}

function hero(ctx, g) {
  const { lib } = ctx;
  const photos = g.photo_urls || [];
  const slides = photos.length
    ? photos.map((p, i) => `<div class="slide"><img src="${lib.esc(p.full)}" alt="${lib.esc(g.name)} photo ${i + 1}"></div>`).join("")
    : `<div class="slide">${lib.tile(g, ctx.zone(g.wash_bin))}</div>`;
  // v0.3.27: where it is now comes first, at the top of the page.
  // v0.3.29: a garment that isn't active says so beside where it is.
  const life = ctx.wardrobe && (g.lifecycle || "active") !== "active"
    ? `<span class="life-inline" data-section="lifecycle-badge">${lib.esc(LIFE_LABEL[g.lifecycle] || g.lifecycle)}</span>` : "";
  return `<div class="hero-wrap"><div class="where" data-section="location">${statusChip(ctx, g)}${life}${g.tagged === false ? `<span class="notag-inline">No tag</span>` : ""}</div>
    <div class="hero" aria-label="Photos">${slides}</div>
    <button type="button" class="icon-btn glass back" data-act="closeGarment" aria-label="Back">${lib.ICON.back}</button>
    <button type="button" class="icon-btn glass menu-btn" data-act="toggleMenu" aria-label="More actions" aria-expanded="${ctx.state.menu}">${lib.ICON.more}</button>
    ${photos.length > 1 ? `<span class="counter">${photos.length} photos · swipe</span>` : ""}
    ${ctx.state.menu ? `<div class="menu" role="menu"><button type="button" role="menuitem" data-act="editBasics">Edit</button>
      ${statusMenu(ctx, g)}
      <button type="button" role="menuitem" class="danger" data-act="deleteGarment">Delete</button></div>` : ""}</div>`;
}

// v0.3.29 (Heather 2026-12-23): Active / Stored / … is set rarely, so it lives
// in the ⋯ menu instead of a card on the page.
function statusMenu(ctx, g) {
  if (!ctx.wardrobe) return "";
  const now = g.lifecycle || "active";
  const items = LIFE.map(([v, label]) => v === "returned"
    ? `<button type="button" role="menuitemradio" aria-checked="${now === v}" data-act="${now === v ? "toggleMenu" : "returnedIt"}" data-garment="${g.id}" data-section="status-${v}">${now === v ? "✓ " : ""}${label}</button>`
    : `<button type="button" role="menuitemradio" aria-checked="${now === v}" data-act="${now === v ? "toggleMenu" : "setLifecycle"}" data-garment="${g.id}" data-value="${v}" data-section="status-${v}">${now === v ? "✓ " : ""}${label}</button>`).join("");
  return `<div class="menu-group" role="group" aria-label="Status" data-section="status-menu"><span class="menu-label">Status</span>${items}</div>`;
}

function basicsForm(ctx, g) {
  const { lib, data } = ctx;
  const opt = (items, sel) => items.map((i) => `<option value="${lib.esc(i.id)}" ${i.id === sel ? "selected" : ""}>${lib.esc(i.name)}</option>`).join("");
  const people = [{ id: "", name: "No owner" }, ...data.persons.map((p) => ({ id: p.entity_id, name: p.name }))];
  const locs = [{ id: "", name: "Leave as is" }, ...lib.closetsFor(g).map((c) => ({ id: c.id, name: c.name })), ...["in_wash", "drying"].map((l) => ({ id: l, name: lib.LOCATION_LABEL[l] }))];
  return `<form data-submit="saveGarmentBasics" data-garment="${g.id}" class="card stack">
    <label class="field">Name<input class="input" name="name" required maxlength="100" value="${lib.esc(g.name)}"></label>
    <label class="field">Owner<select class="input" name="owner">${opt(people, g.owner || "")}</select></label>
    <div class="row wrap"><label class="field" style="flex:1 1 140px">Wash bin<select class="input" name="wash_bin">${opt(data.wash_bins, g.wash_bin)}</select></label>
      <label class="field" style="flex:1 1 140px">Dry type<select class="input" name="dry_type">${opt(data.dry_types, g.dry_type)}</select></label></div>
    <label class="field">Set location<select class="input" name="location">${opt(locs, "")}</select></label>
    <label class="field">Notes<textarea class="input" name="notes" maxlength="1000">${lib.esc(g.notes || "")}</textarea></label>
    <div class="field">Tags<div class="chips wrap">${g.uids.map((u) => `<span class="chip static">${lib.esc(u)}${g.uids.length > 1 ? ` <button type="button" class="link" data-act="removeUid" data-garment="${g.id}" data-uid="${lib.esc(u)}" aria-label="Remove tag ${lib.esc(u)}">✕</button>` : ""}</span>`).join("")}</div>
      <input class="input" name="add_uid" placeholder="Add a replacement tag ID" autocomplete="off"></div>
    <div class="row"><button type="button" class="btn" data-act="cancelEdit">Cancel</button><span class="spacer"></span><button class="btn primary">Save</button></div></form>`;
}

function descChips(ctx, g) {
  const { lib } = ctx;
  const d = g.description || {};
  const prov = g.description_provenance || {};
  const lock = (f) => (prov[f] === "user" ? ` ${lib.ICON.lock}<span class="sr-only">set by you</span>` : "");
  const chips = [];
  const add = (field, html) => chips.push(`<span class="chip static">${html}${lock(field)}</span>`);
  if (d.type) add("type", lib.esc([d.type, d.subtype].filter(Boolean).map(lib.capitalize).join(" · ")));
  (d.colors || []).forEach((c) => add("colors", `<span class="dot round" style="background:${lib.esc(c.hex)}"></span>${lib.esc(lib.capitalize(c.name))}`));
  if (d.pattern && d.pattern !== "solid") add("pattern", lib.esc(lib.capitalize(d.pattern)));
  if (d.sleeve_length && d.sleeve_length !== "n/a") add("sleeve_length", `${lib.esc(lib.capitalize(d.sleeve_length))} sleeve`);
  if (d.neckline && d.neckline !== "n/a") add("neckline", lib.esc(lib.capitalize(d.neckline)));
  if (d.fit && d.fit !== "n/a") add("fit", `${lib.esc(lib.capitalize(d.fit))} fit`);
  if (d.length && d.length !== "n/a") add("length", `${lib.esc(lib.capitalize(d.length))} length`);
  if (d.rise && d.rise !== "n/a") add("rise", `${lib.esc(lib.capitalize(d.rise))} rise`);
  if ((d.material || []).length) add("material", lib.esc(d.material.map(lib.capitalize).join(" · ")));
  if ((d.seasons || []).length) add("seasons", lib.esc(d.seasons.map(lib.capitalize).join(" · ")));
  if ((d.occasions || []).length) add("occasions", lib.esc(d.occasions.map(lib.capitalize).join(" · ")));
  const dots = (n) => `<span class="dots" aria-hidden="true">${[1, 2, 3, 4, 5].map((i) => `<i class="${i <= n ? "on" : ""}"></i>`).join("")}</span>`;
  if (d.formality) add("formality", `Formality ${dots(d.formality)}<span class="sr-only">${d.formality} of 5</span>`);
  if (d.warmth) add("warmth", `Warmth ${dots(d.warmth)}<span class="sr-only">${d.warmth} of 5</span>`);
  if (g.size?.label) chips.push(`<span class="chip static">Size ${lib.esc(g.size.label)}${g.size.cut && !["n/a", "regular"].includes(g.size.cut) ? ` ${lib.esc(g.size.cut)}` : ""}</span>`);
  if (g.wear_for && g.wear_for !== "any") {
    const work = ctx.data.owners?.[g.owner]?.work_label || "Work";
    chips.push(`<span class="chip static">${lib.esc(g.wear_for === "work" ? work : lib.WEAR_FOR_LABEL[g.wear_for])}${g.uniform ? " · uniform" : ""}</span>`);
  }
  return chips.join("") || `<span class="hint">Not described yet.</span>`;
}

function descForm(ctx, g) {
  const { lib, data } = ctx;
  const tax = data.taxonomy || {};
  const d = g.description || {};
  const prov = g.description_provenance || {};
  const ai = g.description_ai || {};
  const reset = (f) => (prov[f] === "user" && ai[f] !== undefined ? `<button type="button" class="link" data-act="resetField" data-garment="${g.id}" data-field="${f}">Reset to AI</button>` : "");
  const options = (f) => (f === "type" ? tax.types : f === "subtype" ? (tax.subtypes || {})[d.type] || [...new Set(Object.values(tax.subtypes || {}).flat())] : f === "colors" ? (tax.colors || []).map((c) => c.name) : tax[f] || []);
  const single = DESC_SINGLE.map((f) => `<label class="field">${lib.FIELD_LABEL[f]} ${prov[f] === "user" ? lib.ICON.lock : ""} ${reset(f)}
    <select class="input" name="${f}"><option value="">Not set</option>${options(f).map((v) => `<option value="${lib.esc(v)}" ${d[f] === v ? "selected" : ""}>${lib.esc(lib.capitalize(v))}</option>`).join("")}</select></label>`).join("");
  const current = (f) => (f === "colors" ? (d.colors || []).map((c) => c.name) : d[f] || []);
  const multi = DESC_MULTI.map((f) => `<fieldset class="field" style="border:none;padding:0;margin:0"><legend>${lib.FIELD_LABEL[f]} ${prov[f] === "user" ? lib.ICON.lock : ""} ${reset(f)}</legend>
    <div class="chips wrap">${options(f).map((v) => `<label class="chip"><input type="checkbox" name="${f}" value="${lib.esc(v)}" ${current(f).includes(v) ? "checked" : ""}> ${lib.esc(lib.capitalize(v))}</label>`).join("")}</div></fieldset>`).join("");
  const scale = DESC_SCALE.map((f) => `<label class="field">${lib.FIELD_LABEL[f]} ${prov[f] === "user" ? lib.ICON.lock : ""} ${reset(f)}
    <select class="input" name="${f}"><option value="">Not set</option>${[1, 2, 3, 4, 5].map((n) => `<option value="${n}" ${d[f] === n ? "selected" : ""}>${n}</option>`).join("")}</select></label>`).join("");
  return `<form data-submit="saveDesc" data-garment="${g.id}" class="stack">
    <p class="hint" style="margin:0">Fields you change are locked ${lib.ICON.lock}: re-describing never overwrites them.</p>
    <div class="row wrap" style="align-items:stretch">${single}</div>${scale}${multi}
    <label class="field">Summary ${prov.summary === "user" ? lib.ICON.lock : ""} ${reset("summary")}<textarea class="input" name="summary" maxlength="200">${lib.esc(d.summary || "")}</textarea></label>
    <div class="row"><button type="button" class="btn" data-act="cancelEdit">Cancel</button><span class="spacer"></span><button class="btn primary">Save</button></div></form>`;
}

// v0.3.29 (garment_structured): Edit opens the review's pickers with what is
// saved; the fields the review doesn't have stay below them.
const structuredOn = (ctx, g) => Boolean(ctx.data.review_vocabulary && g.structured && ctx.state.review?.garmentId === g.id);
const REST_SINGLE = ["subtype"];
const REST_MULTI = ["seasons", "occasions"];

function structuredForm(ctx, g) {
  const { lib, data } = ctx;
  const rv = ctx.mods.review;
  const r = ctx.state.review;
  const tax = data.taxonomy || {};
  const d = g.description || {};
  const prov = g.description_provenance || {};
  const lock = (f) => (prov[f] === "user" ? lib.ICON.lock : "");
  const subtypes = (tax.subtypes || {})[r.sv.kind || d.type] || [];
  const single = REST_SINGLE.map((f) => `<label class="field">${lib.FIELD_LABEL[f]} ${lock(f)}
    <select class="input" name="${f}"><option value="">Not set</option>${subtypes.map((v) => `<option value="${lib.esc(v)}" ${d[f] === v ? "selected" : ""}>${lib.esc(lib.capitalize(v))}</option>`).join("")}</select></label>`).join("");
  const multi = REST_MULTI.map((f) => `<fieldset class="field" style="border:none;padding:0;margin:0"><legend>${lib.FIELD_LABEL[f]} ${lock(f)}</legend>
    <div class="chips wrap">${(tax[f] || []).map((v) => `<label class="chip"><input type="checkbox" name="${f}" value="${lib.esc(v)}" ${(d[f] || []).includes(v) ? "checked" : ""}> ${lib.esc(lib.capitalize(v))}</label>`).join("")}</div></fieldset>`).join("");
  return `<form data-submit="saveStructured" data-garment="${g.id}" class="stack" data-section="garment-structured">
    <p class="hint" style="margin:0">The same pickers as the purchase review. Only what you change is saved, and locked ${lib.ICON.lock}.</p>
    ${rv.kindSection(ctx, r)}${rv.sizeSection(ctx, r)}${rv.colorSection(ctx, r)}${rv.materialSection(ctx, r)}${rv.shapeSection(ctx, r)}
    <section class="rv-section">${rv.careSymbols(ctx, r)}</section>
    <details class="more"><summary>More details</summary><div class="stack">${single}${multi}
      <label class="field">Formality ${lock("formality")}<select class="input" name="formality"><option value="">Not set</option>${[1, 2, 3, 4, 5].map((n) => `<option value="${n}" ${d.formality === n ? "selected" : ""}>${n}</option>`).join("")}</select></label>
      <label class="field">Summary ${lock("summary")}<textarea class="input" name="summary" maxlength="200">${lib.esc(d.summary || "")}</textarea></label></div></details>
    <div class="row"><button type="button" class="btn" data-act="cancelEdit">Cancel</button><span class="spacer"></span><button class="btn primary">Save</button></div></form>`;
}

function wardrobeSection(ctx, g) {
  const { lib, data, state } = ctx;
  const p = g.purchase || {};
  const editing = state.editing;
  const ai = data.wardrobe?.ai_entity;
  const photos = (g.photo_urls || []).map((ph, i) => `<div class="ph"><img src="${lib.esc(ph.thumb)}" alt="Photo ${i + 1}">
    <div class="ph-actions">${i > 0 ? `<button type="button" data-act="makeCover" data-garment="${g.id}" data-photo="${lib.esc(ph.name)}" aria-label="Make cover">★</button>` : "<span></span>"}
      <button type="button" data-act="removePhoto" data-garment="${g.id}" data-photo="${lib.esc(ph.name)}" aria-label="Delete photo ${i + 1}">✕</button></div></div>`).join("");
  return `<div class="card stack"><div class="row"><strong style="flex:1">Photos</strong><span class="sub">${(g.photos || []).length} / ${data.wardrobe.photo_limit}</span></div>
      ${photos ? `<div class="photo-strip">${photos}</div>` : ""}
      ${(g.photos || []).length < data.wardrobe.photo_limit ? ctx.mods.add.photoInputs(ctx, g.id) : ""}${ctx.mods.add.importBlock(ctx, g.id)}</div>
    <div class="card stack"><div class="row"><strong style="flex:1">Details</strong>
        ${editing === "desc" ? "" : `<button type="button" class="link" data-act="editDesc">Edit</button>`}</div>
      ${editing === "desc" ? (structuredOn(ctx, g) ? structuredForm(ctx, g) : descForm(ctx, g)) : `<div class="chips wrap">${descChips(ctx, g)}</div>
        ${g.description?.summary ? `<span>${lib.esc(g.description.summary)}</span>` : ""}
        <span class="sub">${g.description_model ? `Described by AI ${lib.esc(lib.timeAgo(g.description_updated))}` : "Not described by AI"} · ${lib.ICON.lock} = set by you</span>
        ${ai ? `<button type="button" class="btn" data-act="describe" data-garment="${g.id}" ${state.busy.describe ? "disabled" : ""}>${lib.ICON.sparkle}${state.busy.describe ? "Describing…" : g.description_model ? "Re-describe" : "Describe from photos"}</button>`
          : `<span class="hint">Choose an AI Task entity in Laundry Hub's settings to describe garments from photos.</span>`}`}</div>
    <div class="card stack"><div class="row"><strong style="flex:1">Purchase &amp; fit</strong>
        ${editing === "purchase" ? "" : `<button type="button" class="link" data-act="editPurchase">Edit</button>`}</div>
      ${editing === "purchase" ? ctx.mods.add.purchaseForm(ctx, g, "savePurchase") : `
        ${p.source === "email" && p.store ? `<div class="origin">${lib.ICON.sparkle}<span>From your ${lib.esc(p.store)} order${p.purchased_on ? `, ${lib.esc(lib.shortDate(p.purchased_on))}` : ""}${p.product_url ? ` · <a href="${lib.esc(p.product_url)}" target="_blank" rel="noopener noreferrer">View product</a>` : ""}</span></div>` : ""}
        <div class="kv"><span>Bought</span><span>${lib.esc([p.store, p.purchased_on, lib.money(p.price, p.currency)].filter(Boolean).join(" · ") || "—")}</span></div>
        <div class="kv"><span>Brand</span><span>${lib.esc(g.brand || "—")}</span></div>
        <div class="kv"><span>Size</span><span>${lib.esc(g.size ? [g.size.label, g.size.system, g.size.brand_size_note].filter(Boolean).join(" · ") : "—")}</span></div>
        ${p.product_url ? `<div class="kv"><span>Link</span><span><a href="${lib.esc(p.product_url)}" target="_blank" rel="noopener noreferrer">Product page</a></span></div>
          <button type="button" class="btn small" style="align-self:flex-start" data-act="refreshLink" data-garment="${g.id}" ${state.busy?.refresh ? "disabled" : ""}>${state.busy?.refresh ? "Reading…" : "Refresh from link"}</button>` : ""}
        ${g.care ? `<div class="kv"><span>Care</span><span>${lib.esc(g.care)}</span></div>` : ""}`}</div>
    ${storePage(ctx, g)}`;
}

// v0.3.8: wash bin and dry type can be confirmed one at a time.
function careFields(ctx, g) {
  const { lib } = ctx;
  const done = g.care_confirmed || {};
  const row = (field, label) => done[field]
    ? `<span class="sub">${lib.esc(label)}: ${lib.esc(ctx.zoneName(g[field]))} ✓</span>`
    : `<span class="row"><span class="sub" style="flex:1">${lib.esc(label)}: ${lib.esc(ctx.zoneName(g[field]))} (suggested)</span><button type="button" class="link" data-act="careFieldYes" data-garment="${g.id}" data-field="${field}">Right</button></span>`;
  return `<div class="stack" style="gap:2px" data-section="care-fields">${row("wash_bin", "Wash bin")}${row("dry_type", "Dry type")}</div>`;
}

// v0.3.7: "Darks · Hang dry — right?" while care is still a suggestion.
function careCard(ctx, g) {
  const { lib, data, state } = ctx;
  if (g.care_status !== "to_confirm") return "";
  const s = g.care_suggestion || {};
  const editing = state.careEdit === g.id;
  const pick = state.carePick || {};
  const chips = (field, zones) => `<div class="chips wrap">${zones.map((z) => `<button type="button" class="chip small" data-act="careDetailPick" data-field="${field}" data-value="${z.id}" aria-pressed="${(pick[field] || g[field]) === z.id}">${lib.esc(z.name)}</button>`).join("")}</div>`;
  return `<div class="card stack" data-section="care-card"><strong>${lib.esc(s.label || "")} — right?</strong>
    <span class="sub">Suggested${s.source === "rule" ? " by your care rule" : s.source === "ai" ? " by AI" : ""}${s.confidence != null ? ` · ${Math.round(s.confidence * 100)}% sure` : ""}${(s.reasons || []).length ? ` · ${lib.esc(s.reasons.join(", "))}` : ""}</span>
    ${editing ? `${chips("wash_bin", data.wash_bins)}${chips("dry_type", data.dry_types)}
      <div class="row wrap"><button type="button" class="btn small primary" data-act="careDetailSave" data-garment="${g.id}">Save</button><button type="button" class="link" data-act="careDetailCancel">Cancel</button></div>`
      : `${careFields(ctx, g)}<div class="row wrap"><button type="button" class="btn small primary" data-act="careDetailYes" data-garment="${g.id}">Yes</button>
      <button type="button" class="btn small" data-act="careDetailChange" data-garment="${g.id}">Change</button>
      <button type="button" class="link" data-act="careDetailLater">Decide later</button></div>`}</div>`;
}

// v0.3.4: how the store styles it, and its "Complete the look" products.
function storePage(ctx, g) {
  const { lib } = ctx;
  const related = g.related_items || [];
  if (!g.styling_notes && !related.length) return "";
  const owned = (g.styled_owned || []).map((o) => `<span class="sub">You already own ${lib.esc(o.descriptor)}: <button type="button" class="link" data-act="openGarment" data-id="${o.id}">${lib.esc(o.name)}</button></span>`).join("");
  return `<div class="card stack" data-section="store-page"><strong>From the store page</strong>
    ${g.styling_notes ? `<span>${lib.esc(g.styling_notes)}</span>` : ""}
    ${(g.styled_with || []).length ? `<div class="chips wrap">${g.styled_with.map((d) => `<span class="chip static small">${lib.esc(d)}</span>`).join("")}</div>` : ""}${owned}
    ${related.map((r) => `<div class="row"><span class="chip static small">${r.kind === "pairs_with" ? "Pairs with" : "Similar"}</span>
      <span style="flex:1">${r.url ? `<a href="${lib.esc(r.url)}" target="_blank" rel="noopener noreferrer">${lib.esc(r.name || "Product")}</a>` : lib.esc(r.name || "")}${r.price != null ? ` · ${lib.esc(lib.money(r.price, r.currency))}` : ""}</span>
      ${r.owned_like ? `<span class="sub">You have: ${lib.esc(r.owned_like.name)}</span>` : ""}</div>`).join("")}</div>`;
}

// v0.2.8: tags are optional. Untagged garments get quick actions; any
// garment can attach (next unknown tap within 2 minutes, or a typed ID),
// replace or remove a tag.
function quickActions(ctx, g) {
  const { lib } = ctx;
  const untagged = g.tagged === false;
  const when = g.state_updated ? `Set by hand ${lib.timeAgo(g.state_updated)}` : "Not set yet";
  const stale = g.state_updated && g.state_confidence < 1 ? " · may be out of date" : "";
  const worn = [
    g.wear_count ? `Worn ${g.wear_count} time${g.wear_count === 1 ? "" : "s"} · last ${lib.timeAgo(g.last_worn)}` : "Not worn yet",
    g.cost_per_wear != null ? `${lib.money(g.cost_per_wear, g.purchase?.currency)} a wear` : "",
    g.wash_count ? `washed ${g.wash_count}×` : "",
  ].filter(Boolean).join(" · ");
  const out = g.state === "wearing" && g.out
    ? `<div class="row wrap" data-section="out"><span style="flex:1">${g.out.pile ? "Out (could wear again)" : "Wearing"} since ${lib.esc(lib.timeAgo(g.out.since))}</span>
        <button type="button" class="btn small" data-act="pileAction" data-garment="${g.id}" data-action="closet">Back to closet</button>
        <button type="button" class="btn small" data-act="pileAction" data-garment="${g.id}" data-action="laundry">To laundry</button></div>` : "";
  const hints = (g.fit_hints || []).includes("shrinkage")
    ? `<span class="hint" data-section="shrinkage">Shorter after a few washes? Try a cooler wash and air drying.</span>` : "";
  // v0.3.27: one compact row of tiles. What can't be used now (the closet it's
  // already in, To laundry while in the wash) isn't shown.
  const tile = (icon, label, attrs, cls = "") => `<button type="button" class="act-tile ${cls}" ${attrs}>${icon}<span>${lib.esc(label)}</span></button>`;
  const manual = (action, closet) => `data-act="manualState" data-garment="${g.id}" data-action="${action}"${closet ? ` data-closet="${lib.esc(closet)}"` : ""}`;
  const active = (g.lifecycle || "active") === "active";
  const tiles = [tile(lib.ICON.check, "Wore it", `data-act="woreIt" data-garment="${g.id}" aria-pressed="${Boolean(g.worn_since)}"`, "primary")];
  if (active && !(g.state === "wearing" && g.out?.pile)) tiles.push(tile(lib.ICON.tshirt, "Standby pile", `data-act="standby" data-garment="${g.id}" data-section="standby"`));
  let picker = "";
  if (untagged) {
    const offered = lib.closetsFor(g);
    const owned = Boolean(g.owner) && offered.some((c) => (c.people || []).includes(g.owner));
    const places = offered.filter((c) => !(g.state === "put_away" && g.location === c.id)).map((c) => [c.id, c.name]);
    if (!owned && !(g.state === "put_away" && !g.location)) places.push(["", "Clean, not put away"]);
    if (places.length === 1 && !out) tiles.push(tile(lib.ICON.hanger, places[0][1], manual("put_away", places[0][0])));
    else if (places.length > 1) {
      const open = ctx.state.putAway === g.id;
      tiles.push(tile(lib.ICON.hanger, "Put away", `data-act="togglePutAway" data-garment="${g.id}" aria-expanded="${open}"`));
      if (open) picker = `<div class="chips wrap" data-section="put-away">${places.map(([id, name]) => `<button type="button" class="chip" ${manual("put_away", id)}>${lib.esc(name)}</button>`).join("")}</div>`;
    }
    if (g.state !== "in_wash" && !out) tiles.push(tile(lib.ICON.hamper, "To laundry", manual("to_laundry")));
  }
  return `<div class="card stack compact" data-section="quick-actions"><div class="act-tiles">${tiles.join("")}</div>${picker}
      <span class="sub">${lib.esc(untagged ? `${worn} · ${when}${stale}` : worn)}</span>${out}${hints}</div>
    ${fitCard(ctx, g)}${g.retire_suggested ? retireCard(ctx, g) : ""}${g.fit ? `<div class="kv" data-section="fit-score"><span>Fit</span><span>${g.fit.score} / 100${g.fit.confidence < 0.5 ? " · needs a check" : ""}</span></div>` : ""}`;
}

// v0.3.1: where the garment is in its life, and its sale listing.
const LIFE = [["active", "Active"], ["stored", "Stored"], ["for_sale", "For sale"], ["sold", "Sold"], ["donated", "Donated"], ["returned", "Returned"]];
const LIFE_LABEL = Object.fromEntries(LIFE);
function lifecycleSection(ctx, g) {
  const { lib } = ctx;
  if (!ctx.wardrobe) return "";
  const l = g.listing;
  const listing = l ? `<div class="stack" data-section="listing"><strong>${lib.esc(l.title)}</strong><span>${lib.esc(l.text)}</span>
      <span class="sub">${l.price != null ? `Suggested price ${lib.esc(lib.money(l.price, l.currency))}` : "No price estimate"} · ${l.method === "ai" ? "written by AI" : "written by Laundry Hub"}</span>
      <div class="row wrap"><button type="button" class="btn small" data-act="copyListing" data-garment="${g.id}">Copy</button>
        <button type="button" class="btn small" data-act="rewriteListing" data-garment="${g.id}">Rewrite</button></div></div>`
    : g.lifecycle === "for_sale" ? `<button type="button" class="btn small" data-act="rewriteListing" data-garment="${g.id}">Write a listing</button>` : "";
  // v0.3.29: the status itself is set from the ⋯ menu; this card shows only
  // what goes with a status that isn't Active (and a sale listing).
  const life = g.lifecycle || "active";
  if (life === "active" && !listing && !g.tried_before) return "";
  return `<div class="card stack" data-section="lifecycle"><strong>${lib.esc(LIFE_LABEL[life] || life)}</strong>
    ${["sold", "donated", "returned"].includes(life) ? `<span class="hint">Its tag was freed for another garment.</span>` : life !== "active" ? `<span class="hint">Change it from the ⋯ menu.</span>` : ""}
    ${g.tried_before ? `<span class="tried" data-section="tried-before">${lib.esc(lib.triedText(g.tried_before))}</span>` : ""}
    ${listing}</div>`;
}

function tagSection(ctx, g) {
  const { lib, data, state } = ctx;
  const waiting = data.link && data.link.garment_id === g.id;
  const other = data.link && data.link.garment_id !== g.id ? data.link : null;
  const conflict = state.tagConflict && state.tagConflict.garment === g.id ? state.tagConflict : null;
  const tags = (g.uids || []).map((u) => `<span class="chip static" style="font-family:monospace">${lib.esc(u)}</span>`).join("");
  const body = waiting
    ? `<div class="tagbox"><strong>Waiting for a tap${data.link.by ? ` (${lib.esc(data.link.by)})` : ""}…</strong><span class="hint">Tap the tag on any station or with the app (until ${lib.esc(new Date(data.link.expires).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }))}).</span>
        <div class="row wrap"><button type="button" class="btn" data-act="cancelAttach" data-garment="${g.id}">Cancel</button></div>
        <details class="more"><summary>Advanced: type a tag ID</summary>
          <form data-submit="typedTag" data-garment="${g.id}" class="row wrap"><input class="input" name="uid" placeholder="Tag ID" autocomplete="off" style="flex:1 1 160px"><button class="btn">Attach</button></form></details></div>`
    : g.tagged === false
      ? `<div class="row wrap"><span class="notag-inline">No tag</span><span class="spacer"></span>
          <button type="button" class="btn" data-act="openSheet" data-kind="moveTag" data-field="${g.id}">Move tag here</button>
          <button type="button" class="btn primary" data-act="attachTag" data-garment="${g.id}">Attach tag</button></div>`
      : `<div class="row wrap">${tags}<span class="spacer"></span>
          <button type="button" class="btn" data-act="attachTag" data-garment="${g.id}" data-replace="1">Replace tag</button>
          <button type="button" class="btn" data-act="openSheet" data-kind="moveTag" data-field="${g.id}">Move tag here</button>
          <button type="button" class="btn" data-act="removeTag" data-garment="${g.id}">Remove tag</button></div>`;
  const move = conflict ? `<div class="row wrap"><span style="flex:1">That tag belongs to <strong>${lib.esc(conflict.name)}</strong>.</span>
      <button type="button" class="btn primary" data-act="moveTag" data-garment="${g.id}">Move tag here</button></div>` : "";
  const busy = other ? `<span class="hint" data-section="link-busy">Waiting for ${lib.esc(other.by || "someone")} to tap a tag on another garment.</span>` : "";
  return `<div class="card stack" data-section="tag"><strong>Tag</strong>${busy}${body}${move}</div>`;
}

// v0.3.29: the care label's symbols near the top of the page (Heather 2026-12-21).
function careIcons(ctx, g) {
  const codes = g.details?.care_symbols || [];
  const vocab = ctx.data.review_vocabulary;
  if (!codes.length || !vocab) return "";
  const label = (c) => vocab.care.symbols.find((s) => s.code === c)?.label || c;
  return `<div class="care-icons" data-section="care-icons" role="img" aria-label="Care: ${ctx.lib.esc(codes.map(label).join(", "))}">${codes.map((c) => `<span title="${ctx.lib.esc(label(c))}">${ctx.mods.review.careSvg(c, 26)}</span>`).join("")}</div>`;
}

export function render(ctx) {
  const { lib, state } = ctx;
  const g = ctx.garment(state.garment);
  if (!g) {
    return `<div class="detail" role="dialog" aria-modal="true"><div class="detail-body"><button type="button" class="btn" data-act="closeGarment">Back</button>
      <p>That garment no longer exists.</p></div></div>`;
  }
  const owner = g.owner ? ctx.personName(g.owner) : "No owner";
  const bin = ctx.zone(g.wash_bin);
  const photosOff = !ctx.wardrobe ? `<div class="card stack"><strong>Photo</strong>${ctx.mods.add.photoInputs(ctx, g.id, { importLink: false })}
      ${(g.photos || []).length ? `<button type="button" class="btn danger" data-act="removePhoto" data-garment="${g.id}" data-photo="${lib.esc(g.photos[0])}">Remove photo</button>` : ""}</div>` : "";
  const taps = (g.recent_taps || []).slice().reverse();
  return `<div class="detail" role="dialog" aria-modal="true" aria-label="${lib.esc(g.name)}">${hero(ctx, g)}
    <div class="detail-body">
      <div class="stack" style="gap:4px;min-width:0"><h1 style="margin:0;font-size:24px">${lib.esc(g.name)}</h1>
          <span class="sub">${lib.esc(owner)} · <span class="dot" style="display:inline-block;vertical-align:middle;background:${lib.rgb(bin?.color)}"></span> ${lib.esc(ctx.zoneName(g.wash_bin))} · ${lib.esc(ctx.zoneName(g.dry_type))}${g.care_status === "to_confirm" ? " (suggested)" : ""}</span>
          ${careIcons(ctx, g)}</div>
      ${/* v0.3.3: the app's section order: quick actions, actions, description,
           details, purchase, tag, recent taps. */ ""}
      ${careCard(ctx, g)}${quickActions(ctx, g)}${lifecycleSection(ctx, g)}
      ${state.editing === "basics" ? basicsForm(ctx, g) : ""}
      ${ctx.wardrobe ? wardrobeSection(ctx, g) : photosOff}
      ${g.notes && state.editing !== "basics" ? `<div class="card"><span class="sub">Notes</span><p style="margin:4px 0 0">${lib.esc(g.notes)}</p></div>` : ""}
      ${tagSection(ctx, g)}
      <div class="card"><strong>Recent taps</strong>${taps.length ? `<ul class="events">${taps.map((t) => `<li><span>${lib.esc(EVENT_LABEL[t.event] || t.event)}${t.repeat ? " (again)" : ""} · ${lib.esc(lib.stationLabel(t.station))}</span><span class="sub">${lib.esc(lib.timeAgo(t.time))}</span></li>`).join("")}</ul>`
        : `<p class="hint" style="margin:6px 0 0">No taps yet.</p>`}</div>
    </div></div>`;
}

function endStructured(ctx) {
  return ctx.state.review?.garmentId ? { review: ctx.state.reviewStash || null, reviewStash: null } : {};
}

function readDesc(form, g) {
  const fd = new FormData(form);
  const d = g.description || {};
  const out = {};
  for (const f of DESC_SINGLE) { const v = fd.get(f) || null; if ((d[f] || null) !== v) out[f] = v; }
  for (const f of DESC_SCALE) { const v = fd.get(f) ? Number(fd.get(f)) : null; if ((d[f] ?? null) !== v) out[f] = v; }
  for (const f of DESC_MULTI) {
    const v = fd.getAll(f).map(String);
    const cur = f === "colors" ? (d.colors || []).map((c) => c.name) : d[f] || [];
    if (v.join("|") !== cur.join("|")) out[f] = v.length ? v : null;
  }
  const summary = (fd.get("summary") || "").toString().trim() || null;
  if ((d.summary || null) !== summary) out.summary = summary;
  return out;
}

async function attachCall(ctx, payload) {
  // Called directly so a "tag_in_use" answer can offer "Move tag here".
  try {
    return await ctx.hass.callWS({ type: "laundry_hub/garment/attach_tag", ...payload });
  } catch (err) {
    console.error("Laundry Hub: laundry_hub/garment/attach_tag failed", err);
    if (err && err.code === "tag_in_use") {
      ctx.state.tagConflict = { garment: payload.garment_id, uid: payload.uid, replace: Boolean(payload.replace), name: ctx.lib.errorText(err, "").replace(/^That tag belongs to (.*?);.*$/, "$1") };
      ctx.render();
      return null;
    }
    ctx.toast(ctx.lib.errorText(err), true);
    return null;
  }
}

export const actions = {
  closeGarment: (ctx) => ctx.close(),
  async fitAnswer(ctx, el) {
    const { field, value } = el.dataset;
    const payload = { garment_id: el.dataset.garment };
    payload[field] = field === "still_fits" ? value === "1" : Number(value);
    const res = await ctx.ws("fit/answer", payload);
    if (!res) return;
    if (!res.follow_up) ctx.toast("Thanks");
    ctx.reload();
  },
  async fitSkip(ctx, el) {
    if (await ctx.ws("fit/skip", { garment_id: el.dataset.garment })) ctx.reload();
  },
  async fitPause(ctx, el) {
    const payload = el.dataset.owner ? { owner: el.dataset.owner } : {};
    if (await ctx.ws("fit/pause", payload)) { ctx.toast("Fit checks paused for 30 days"); ctx.reload(); }
  },
  async fitKeep(ctx, el) {
    if (await ctx.ws("fit/retire_dismiss", { garment_id: el.dataset.garment })) ctx.reload();
  },
  async setLifecycle(ctx, el) {
    ctx.state.menu = false;
    const g = ctx.garment(el.dataset.garment);
    const value = el.dataset.value;
    if (g && ["sold", "donated", "returned"].includes(value) && g.tagged !== false && !window.confirm(`Mark ${g.name} as ${value}? Its tag is freed for another garment.`)) return;
    if (await ctx.ws("garment/lifecycle", { garment_id: el.dataset.garment, lifecycle: value })) { ctx.toast("Saved"); ctx.reload(); }
  },
  async careDetailYes(ctx, el) {
    if (await ctx.ws("care/confirm", { garment_id: el.dataset.garment })) { ctx.toast("Care confirmed"); ctx.reload(); }
  },
  async careFieldYes(ctx, el) {
    if (await ctx.ws("care/confirm", { garment_id: el.dataset.garment, fields: [el.dataset.field] })) ctx.reload();
  },
  careDetailChange: (ctx, el) => ctx.update({ careEdit: el.dataset.garment, carePick: {} }),
  careDetailCancel: (ctx) => ctx.update({ careEdit: null, carePick: {} }),
  careDetailLater: (ctx) => { ctx.toast("Saved as suggested; confirm it any time"); ctx.close(); },
  careDetailPick(ctx, el) { ctx.update({ carePick: { ...(ctx.state.carePick || {}), [el.dataset.field]: el.dataset.value } }); },
  async careDetailSave(ctx, el) {
    const res = await ctx.ws("care/confirm", { garment_id: el.dataset.garment, ...(ctx.state.carePick || {}) });
    if (!res) return;
    ctx.state.careEdit = null;
    ctx.state.carePick = {};
    ctx.toast(res.rule ? `Saved · learned: ${res.rule.text}` : "Care confirmed");
    ctx.reload();
  },
  async refreshLink(ctx, el) {
    ctx.state.busy = { ...(ctx.state.busy || {}), refresh: true };
    ctx.render();
    const res = await ctx.ws("garment/refresh_from_link", { garment_id: el.dataset.garment });
    ctx.state.busy = { ...(ctx.state.busy || {}), refresh: false };
    if (res) ctx.toast(res.filled?.length ? `Filled in: ${res.filled.join(", ")}` : "Nothing new on the page");
    ctx.reload();
  },
  async returnedIt(ctx, el) {
    ctx.state.menu = false;
    const g = ctx.garment(el.dataset.garment);
    if (!g || !window.confirm(`Mark ${g.name} as returned? It moves to Tried & returned${g.tagged !== false ? " and its tag is freed" : ""}.`)) return;
    const res = await ctx.ws("garment/returned", { garment_id: g.id });
    if (!res) return;
    ctx.toast("Returned", false, { label: "Add a reason", run: () => { ctx.close(); ctx.state.filters.tryons = true; ctx.go("closet"); } });
    ctx.reload();
  },
  async rewriteListing(ctx, el) {
    if (await ctx.ws("garment/listing", { garment_id: el.dataset.garment })) { ctx.toast("Listing written"); ctx.reload(); }
  },
  async copyListing(ctx, el) {
    const l = ctx.garment(el.dataset.garment)?.listing;
    if (!l) return;
    const text = `${l.title}\n\n${l.text}${l.price != null ? `\n\n${ctx.lib.money(l.price, l.currency)}` : ""}`;
    try { await navigator.clipboard.writeText(text); ctx.toast("Copied"); } catch (_e) { ctx.toast("Couldn't copy", true); }
  },
  async pileAction(ctx, el) {
    const res = await ctx.ws("garment/pile_action", { garment_id: el.dataset.garment, action: el.dataset.action });
    if (res) { ctx.toast(el.dataset.action === "closet" ? "Back in the closet" : "In the laundry"); ctx.reload(); }
  },
  // v0.3.20: on the standby pile by hand (any garment, tagged or not).
  async standby(ctx, el) {
    const res = await ctx.ws("garment/standby", { garment_id: el.dataset.garment });
    if (res) { ctx.toast("On the standby pile"); ctx.reload(); }
  },
  async manualState(ctx, el) {
    const { garment, action, closet } = el.dataset;
    const res = await ctx.ws("garment/manual_state", { garment_id: garment, action, ...(closet ? { closet } : {}) });
    if (!res) return;
    ctx.state.putAway = null;
    ctx.toast(action === "to_laundry" ? "In the laundry" : closet ? `In ${ctx.lib.closetName(closet)}` : "Clean");
    ctx.reload();
  },
  togglePutAway: (ctx, el) => ctx.update({ putAway: ctx.state.putAway === el.dataset.garment ? null : el.dataset.garment }),
  async woreIt(ctx, el) {
    const res = await ctx.ws("garment/wear", { garment_id: el.dataset.garment });
    if (!res) return;
    ctx.reload();
    ctx.toast(`Wore ${res.garment.name}`, false, {
      label: "Undo",
      run: async () => {
        if (await ctx.ws("garment/wear_undo", { garment_id: res.garment.id, wear_id: res.wear.id })) { ctx.toast("Wear undone"); ctx.reload(); }
      },
    });
  },
  async attachTag(ctx, el) {
    ctx.state.tagConflict = null;
    const res = await attachCall(ctx, { garment_id: el.dataset.garment, replace: el.dataset.replace === "1" });
    if (res) ctx.reload();
  },
  async typedTag(ctx, form) {
    const uid = new FormData(form).get("uid").toString().trim();
    if (!uid) return;
    const replace = Boolean(ctx.data.link?.replace);
    const res = await attachCall(ctx, { garment_id: form.dataset.garment, uid, replace });
    if (res) { ctx.toast("Tag attached"); ctx.reload(); }
  },
  async moveTag(ctx, el) {
    const c = ctx.state.tagConflict;
    if (!c) return;
    const res = await attachCall(ctx, { garment_id: el.dataset.garment, uid: c.uid, replace: c.replace, move: true });
    if (res) { ctx.state.tagConflict = null; ctx.toast("Tag moved here"); ctx.reload(); }
  },
  async cancelAttach(ctx, el) {
    if (await ctx.ws("garment/attach_cancel", { garment_id: el.dataset.garment })) ctx.reload();
  },
  async removeTag(ctx, el) {
    const g = ctx.garment(el.dataset.garment);
    if (!g || !window.confirm(`Remove the tag from ${g.name}? Its history is kept, and its laundry state is then set by hand.`)) return;
    if (await ctx.ws("garment/remove_tag", { garment_id: g.id })) { ctx.toast("Tag removed"); ctx.reload(); }
  },
  toggleMenu: (ctx) => ctx.update({ menu: !ctx.state.menu }),
  editBasics: (ctx) => ctx.update({ editing: "basics", menu: false }),
  editDesc(ctx) {
    const g = ctx.garment(ctx.state.garment);
    // v0.3.29: the review's pickers work on state.review; a purchase review left
    // open is kept aside and comes back on Cancel / Save.
    if (g && g.structured && ctx.data.review_vocabulary) {
      const stash = ctx.state.review && !ctx.state.review.garmentId ? ctx.state.review : ctx.state.reviewStash || null;
      ctx.update({ editing: "desc", review: ctx.mods.review.fromGarment(g), reviewStash: stash });
    } else ctx.update({ editing: "desc" });
  },
  editPurchase: (ctx) => ctx.update({ editing: "purchase" }),
  cancelEdit: (ctx) => ctx.update({ editing: null, ...endStructured(ctx) }),
  async deleteGarment(ctx) {
    const g = ctx.garment(ctx.state.garment);
    if (!g || !window.confirm(`Delete ${g.name}? Its tag becomes unknown again.`)) return;
    if (await ctx.ws("garment/delete", { garment_id: g.id })) { ctx.toast("Deleted"); ctx.close(); }
  },
  async saveGarmentBasics(ctx, form) {
    const g = ctx.garment(form.dataset.garment);
    const fd = new FormData(form);
    const payload = { garment_id: g.id, name: fd.get("name").toString().trim(), owner: fd.get("owner") || null, wash_bin: fd.get("wash_bin"), dry_type: fd.get("dry_type"), notes: fd.get("notes").toString() };
    const addUid = fd.get("add_uid").toString().trim();
    if (addUid) payload.add_uid = addUid;
    if (!(await ctx.ws("garment/update", payload))) return;
    const loc = fd.get("location");
    if (loc && !(await ctx.ws("garment/set_location", { garment_id: g.id, location: loc }))) return;
    ctx.toast("Saved");
    ctx.state.editing = null;
    ctx.reload();
  },
  async removeUid(ctx, el) {
    if (await ctx.ws("garment/update", { garment_id: el.dataset.garment, remove_uid: el.dataset.uid })) ctx.reload();
  },
  async saveDesc(ctx, form) {
    const g = ctx.garment(form.dataset.garment);
    const fields = readDesc(form, g);
    if (Object.keys(fields).length && !(await ctx.ws("garment/describe_fields", { garment_id: g.id, fields }))) return;
    ctx.state.editing = null;
    ctx.toast("Saved");
    ctx.reload();
  },
  async saveStructured(ctx, form) {
    const g = ctx.garment(form.dataset.garment);
    const r = ctx.state.review;
    if (!g || r?.garmentId !== g.id) return;
    const rv = ctx.mods.review;
    if (!(await ctx.ws("garment/structured", { garment_id: g.id, review: rv.payload(r) }))) return;
    // The fields the review doesn't have: only what changed (no wipe).
    const fd = new FormData(form);
    const d = g.description || {};
    const fields = {};
    for (const f of REST_SINGLE) { const v = fd.get(f) || null; if ((d[f] || null) !== v) fields[f] = v; }
    for (const f of REST_MULTI) { const v = fd.getAll(f).map(String); if (JSON.stringify(v) !== JSON.stringify(d[f] || [])) fields[f] = v.length ? v : null; }
    const formality = fd.get("formality") ? Number(fd.get("formality")) : null;
    if ((d.formality ?? null) !== formality) fields.formality = formality;
    const summary = (fd.get("summary") || "").toString().trim() || null;
    if ((d.summary || null) !== summary) fields.summary = summary;
    if (Object.keys(fields).length && !(await ctx.ws("garment/describe_fields", { garment_id: g.id, fields }))) return;
    Object.assign(ctx.state, { editing: null, ...endStructured(ctx) });
    ctx.toast("Saved");
    ctx.reload();
  },
  async resetField(ctx, el) {
    if (await ctx.ws("garment/reset_field", { garment_id: el.dataset.garment, field: el.dataset.field })) ctx.reload();
  },
  async savePurchase(ctx, form) {
    const g = ctx.garment(form.dataset.garment);
    const payload = ctx.mods.add.readPurchaseForm(form, g.purchase?.currency || ctx.data.wardrobe.currency);
    if (await ctx.ws("garment/wardrobe", { garment_id: g.id, ...payload })) { ctx.state.editing = null; ctx.toast("Saved"); ctx.reload(); }
  },
  async describe(ctx, el) {
    ctx.state.busy.describe = true;
    ctx.render();
    const res = await ctx.ws("garment/describe", { garment_id: el.dataset.garment });
    ctx.state.busy.describe = false;
    if (res) ctx.toast("Description updated");
    ctx.reload();
  },
  async removePhoto(ctx, el) {
    if (await ctx.ws("photo/remove", { garment_id: el.dataset.garment, photo: el.dataset.photo })) ctx.reload();
  },
  async makeCover(ctx, el) {
    const g = ctx.garment(el.dataset.garment);
    const order = [el.dataset.photo, ...g.photos.filter((p) => p !== el.dataset.photo)];
    if (await ctx.ws("photo/reorder", { garment_id: g.id, photos: order })) ctx.reload();
  },
};
