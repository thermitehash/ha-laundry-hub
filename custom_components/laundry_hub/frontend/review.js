// v0.3.18: the purchase review's structured pickers. Kind of item, size by the
// way the item is sized, up to three colors (with shades, a pattern and a
// photo or camera match), materials, optional Fit & shape and the care
// symbols. The choices come from the server (data.review_vocabulary), which
// validates everything again; nothing here is free text except the name,
// brand and a size "as printed".

// --- care symbols (ISO 3758 shapes, viewBox 0 0 40 40, drawn in currentColor) ----
const SW = 'fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"';
const dots = (n, y, cx = 20, gap = 5.2, r = 1.9) => {
  const x0 = cx - (gap * (n - 1)) / 2;
  return Array.from({ length: n }, (_, i) => `<circle cx="${(x0 + i * gap).toFixed(1)}" cy="${y}" r="${r}" fill="currentColor"/>`).join("");
};
const bars = (n) => Array.from({ length: n }, (_, i) => `<line x1="9" y1="${35.5 + i * 3.2}" x2="31" y2="${35.5 + i * 3.2}" ${SW} stroke-width="1.8"/>`).join("");
const cross = `<line x1="6" y1="6" x2="34" y2="34" ${SW}/><line x1="34" y1="6" x2="6" y2="34" ${SW}/>`;
const TUB = `<path d="M5 13 q2.6 -3.4 5.2 0 t5.2 0 t5.2 0 t5.2 0 t5.2 0" ${SW}/><path d="M5 13 L9 30 H31 L35 13" ${SW}/>`;
const HAND = '<path d="M15.5 27 v-7.5 a1.2 1.2 0 0 1 2.4 0 v3 v-6 a1.2 1.2 0 0 1 2.4 0 v6 v-6.6 a1.2 1.2 0 0 1 2.4 0 v6.6 v-5 a1.2 1.2 0 0 1 2.4 0 v8 q0 3.5 -3.5 3.5 h-3 q-2 0 -3.1 -2" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>';
const TRI = `<path d="M20 6 L35 32 H5 Z" ${SW}/>`;
const SQ = `<rect x="6" y="6" width="28" height="28" rx="1.5" ${SW}/>`;
const CIRC = `<circle cx="20" cy="20" r="9.5" ${SW}/>`;
const IRON = `<path d="M5 29 H34 V21 q0 -6 -6 -6 H15 q-7 0 -10 14 Z" ${SW}/><path d="M14 15 q0 -5 5 -5 H31" ${SW}/>`;
const PRO = `<circle cx="20" cy="20" r="13" ${SW}/>`;
const letter = (ch) => `<text x="20" y="25.5" text-anchor="middle" font-family="-apple-system,Inter,Helvetica,Arial" font-weight="700" font-size="15" fill="currentColor">${ch}</text>`;
export const CARE_SVG = {
  hand: TUB + HAND,
  w30: TUB + dots(1, 23), w40: TUB + dots(2, 23), w50: TUB + dots(3, 23), w60: TUB + dots(4, 23),
  w70: TUB + dots(5, 23, 20, 4.4, 1.6), w95: TUB + dots(6, 23, 20, 3.8, 1.5),
  normal: TUB, perm: TUB + bars(1), gentle: TUB + bars(2), nowash: TUB + cross,
  bleach: TRI,
  nonchlor: TRI + `<line x1="16" y1="31" x2="23" y2="16" ${SW} stroke-width="1.8"/><line x1="22" y1="31" x2="27" y2="21" ${SW} stroke-width="1.8"/>`,
  nobleach: TRI + `<line x1="9" y1="11" x2="31" y2="33" ${SW}/><line x1="31" y1="11" x2="9" y2="33" ${SW}/>`,
  tnoheat: SQ + '<circle cx="20" cy="20" r="9.5" fill="currentColor"/>',
  tlow: SQ + CIRC + dots(1, 20), tmed: SQ + CIRC + dots(2, 20), thigh: SQ + CIRC + dots(3, 20), notumble: SQ + CIRC + cross,
  line: SQ + `<path d="M8 10 Q20 22 32 10" ${SW}/>`,
  drip: SQ + `<line x1="14" y1="11" x2="14" y2="29" ${SW}/><line x1="20" y1="11" x2="20" y2="29" ${SW}/><line x1="26" y1="11" x2="26" y2="29" ${SW}/>`,
  flat: SQ + `<line x1="11" y1="20" x2="29" y2="20" ${SW}/>`,
  shade: SQ + `<line x1="6" y1="16" x2="16" y2="6" ${SW} stroke-width="1.8"/><line x1="6" y1="22" x2="22" y2="6" ${SW} stroke-width="1.8"/>`,
  ilow: IRON + dots(1, 23, 21), imed: IRON + dots(2, 23, 21), ihigh: IRON + dots(3, 23, 21),
  nosteam: IRON + `<line x1="12" y1="31" x2="9" y2="37" ${SW} stroke-width="1.8"/><line x1="20" y1="31" x2="20" y2="37" ${SW} stroke-width="1.8"/><line x1="28" y1="31" x2="31" y2="37" ${SW} stroke-width="1.8"/><line x1="6" y1="38" x2="34" y2="31" ${SW} stroke-width="1.8"/>`,
  noiron: IRON + cross,
  dryclean: PRO, dcP: PRO + letter("P"), dcF: PRO + letter("F"), nodryclean: PRO + cross, wet: PRO + letter("W"), nowet: PRO + letter("W") + cross,
};
export const careSvg = (code, size = 28) => `<svg viewBox="0 0 40 40" width="${size}" height="${size}" aria-hidden="true">${CARE_SVG[code] || ""}</svg>`;

const ROW_LABEL = { temperature: "Temperature", cycle: "Cycle", tumble: "Tumble", natural: "Natural", "dry clean": "Dry clean", "wet clean": "Wet clean" };
const SYSTEM_LABEL = { letter: "Letter", numeric: "Number", "waist-inseam": "Waist × inseam", shoe: "Shoe", "one-size": "One size", other: "As printed" };

// --- state ---------------------------------------------------------------------
export const enabled = (ctx, card) => Boolean(ctx.data.review_vocabulary && card && card.review_structured);

/** The structured values a fresh review starts from (card.review_structured). */
export function initial(card) {
  const pre = card?.review_structured?.values || {};
  const val = (k, d) => (pre[k] ? structuredClone(pre[k].value) : d);
  const sv = {
    kind: val("kind", null), size: val("size", null), colors: val("colors", []), pattern: null,
    materials: val("materials", []), shape: val("shape", {}), care_symbols: val("care_symbols", []),
  };
  const ssrc = Object.fromEntries(Object.entries(pre).map(([k, v]) => [k, v.source]));
  return { sv, ssrc, colorFocus: sv.colors.length ? 0 : null, blend: sv.materials.some((m) => m.percent != null) };
}

const kindOf = (vocab, key) => (vocab.kinds || []).find((k) => k.key === key) || null;

/** What a size looks like in words ("M Tall", "32 × 30", "8.5 W"). */
export function sizeLabel(vocab, size) {
  if (!size) return "";
  const s = size;
  let label;
  if (s.system === "waist-inseam") label = s.waist && s.inseam ? `${s.waist} × ${s.inseam}` : "";
  else if (s.system === "one-size") label = "One size";
  else label = String(s.label || "");
  if (!label) return "";
  if (s.system === "shoe") {
    const width = (vocab.size.widths || []).find((w) => w.value === s.width)?.short;
    const g = (vocab.size.genders || []).find((x) => x.value === (s.gender || "womens"))?.label;
    return [g, label, s.region && s.region !== "US" ? s.region : null, width].filter(Boolean).join(" ");
  }
  if (s.system === "numeric" && s.region && s.region !== "US") label = `${label} ${s.region}`;
  if (s.length && s.length !== "regular") label = `${label} ${s.length[0].toUpperCase()}${s.length.slice(1)}`;
  return label;
}

const NUM = (x) => (Number.isInteger(x) ? String(x) : String(x));
function numericSizes(vocab, region) {
  const us = vocab.size.numeric_us || [];
  if (region === "US") return us;
  const add = vocab.size.conversions.numeric[region];
  return us.filter((n) => n !== "00").map((n) => NUM(Number(n) + add));
}
function shoeSizes(vocab, gender, region) {
  const us = vocab.size.shoe_sizes[gender] || [];
  if (region === "US" || gender === "kids") return us;
  const add = vocab.size.conversions[gender][region];
  const out = us.map((n) => {
    const v = Number(n) + add;
    return NUM(region === "EU" ? Math.round(v * 2) / 2 : v);
  });
  return [...new Set(out)].filter((x) => Number(x) > 0);
}

// --- view ----------------------------------------------------------------------
const chipBtn = (lib, act, attrs, label, on, extra = "") =>
  `<button type="button" class="chip${extra}" data-act="${act}" ${attrs} aria-pressed="${on ? "true" : "false"}">${label}</button>`;

export function sizeSection(ctx, r) {
  const { lib } = ctx;
  const vocab = ctx.data.review_vocabulary;
  const kind = kindOf(vocab, r.sv.kind);
  const systems = [...(kind?.size_systems || ["letter", "numeric"]), "other"].filter((v, i, a) => a.indexOf(v) === i);
  const size = r.sv.size || {};
  const system = systems.includes(size.system) ? size.system : null;
  const pick = (field, value, label, on, title = "") =>
    chipBtn(lib, "rvSize", `data-field="${field}" data-value="${lib.esc(value)}" ${title ? `title="${lib.esc(title)}"` : ""}`, lib.esc(label), on);
  const regionToggle = (regions) => `<div class="chips mini-toggle" role="group" aria-label="Country">${regions.map((x) => pick("region", x, x, (size.region || "US") === x)).join("")}</div>`;
  let body = "";
  if (system === "letter") {
    body = `<div class="chips wrap" role="group" aria-label="Size">${vocab.size.letters.map((l) => pick("label", l.value, l.value, size.label === l.value, l.label)).join("")}</div>`;
  } else if (system === "numeric") {
    const region = size.region || "US";
    body = `${regionToggle(vocab.size.regions)}<div class="chips wrap" role="group" aria-label="Size">${numericSizes(vocab, region).map((n) => pick("label", n, n, String(size.label) === n)).join("")}</div>`;
  } else if (system === "waist-inseam") {
    const sel = (field, list, label) => `<label class="field" style="flex:1"><span>${label}</span><select class="input" data-change="rvSizeSelect" data-field="${field}">
        <option value="">—</option>${list.map((n) => `<option value="${n}" ${size[field] === n ? "selected" : ""}>${n}″</option>`).join("")}</select></label>`;
    body = `<div class="row" style="gap:12px">${sel("waist", vocab.size.waist, "Waist")}${sel("inseam", vocab.size.inseam, "Inseam")}</div><span class="hint">Inches. The inseam is the length.</span>`;
  } else if (system === "shoe") {
    const gender = size.gender || "womens";
    const region = gender === "kids" ? "US" : size.region || "US";
    body = `<div class="chips" role="group" aria-label="Shoe sizing">${vocab.size.genders.map((g) => pick("gender", g.value, g.label, gender === g.value)).join("")}</div>
      ${gender === "kids" ? "" : regionToggle(vocab.size.regions)}
      <div class="chips wrap" role="group" aria-label="Size">${shoeSizes(vocab, gender, region).map((n) => pick("label", n, n, String(size.label).toUpperCase() === n.toUpperCase())).join("")}</div>
      <span class="sub">Width</span><div class="chips wrap" role="group" aria-label="Width">${vocab.size.widths.map((w) => pick("width", w.value, w.label, size.width === w.value)).join("")}</div>`;
  } else if (system === "other") {
    body = `<label class="field"><span>Size as printed</span><input class="input" maxlength="20" value="${lib.esc(size.label || "")}" data-input="rvSizeText" placeholder="e.g. 0/3M"></label>`;
  }
  const lengthRow = kind?.length && (system === "letter" || system === "numeric")
    ? `<span class="sub">Length</span><div class="chips" role="group" aria-label="Length">${vocab.size.lengths.map((l) => pick("length", l.value, l.label, (size.length || "regular") === l.value)).join("")}</div>`
    : "";
  const saved = sizeLabel(vocab, r.sv.size);
  return `<section class="rv-section" data-section="rv-size"><div class="rv-head"><strong>Size</strong>${badge(r, "size")}</div>
    <div class="chips wrap" role="group" aria-label="How it's sized">${systems.map((s) => pick("system", s, SYSTEM_LABEL[s] || s, system === s)).join("")}</div>
    ${body}${lengthRow}
    ${saved ? `<span class="hint" data-saved-size>Saved as ${lib.esc(saved)}</span>` : ""}</section>`;
}

export function colorSection(ctx, r) {
  const { lib } = ctx;
  const vocab = ctx.data.review_vocabulary;
  const fams = vocab.colors.families;
  const picked = r.sv.colors || [];
  const idx = (key) => picked.findIndex((c) => c.family === key);
  const swatches = fams.map((f) => {
    const i = idx(f.key);
    const fill = f.key === "multicolour" ? "conic-gradient(#d32f2f,#f9a825,#2e7d32,#1565c0,#6a1b9a,#d32f2f)" : f.hex;
    return `<button type="button" class="rv-swatch" data-act="rvColor" data-family="${lib.esc(f.key)}" aria-pressed="${i >= 0}" aria-label="${lib.esc(f.label)}${i === 0 ? ", main color" : ""}">
      <span class="rv-dot" style="background:${fill}"></span>${i === 0 ? '<span class="main-badge">MAIN</span>' : ""}<span class="name">${lib.esc(f.label)}</span></button>`;
  }).join("");
  const focus = r.colorFocus != null ? picked[r.colorFocus] : null;
  const fam = focus ? fams.find((f) => f.key === focus.family) : null;
  const shades = fam && fam.shades.length
    ? `<span class="sub">${lib.esc(fam.label)} shade (optional)</span><div class="chips wrap" role="group">${fam.shades.map((s) =>
      `<button type="button" class="chip" data-act="rvShade" data-shade="${lib.esc(s.key)}" aria-pressed="${focus.shade === s.key}"><span class="dot-sm" style="background:${s.hex}"></span>${lib.esc(s.label)}</button>`).join("")}</div>`
    : "";
  const store = picked.find((c) => c.name)?.name;
  const words = picked.map((c) => {
    const f = fams.find((x) => x.key === c.family);
    const s = f?.shades.find((x) => x.key === c.shade);
    return s ? s.label : f?.label;
  }).filter(Boolean);
  return `<section class="rv-section" data-section="rv-color"><div class="rv-head"><strong>Color</strong>${badge(r, "colors")}<span class="hint" style="margin-left:auto">Up to ${vocab.colors.max} · first is main</span></div>
    <div class="rv-swatches" role="group" aria-label="Colors">${swatches}</div>
    ${shades}
    ${words.length ? `<span class="hint">${lib.esc(words.join(", "))}${store ? ` · store calls it “${lib.esc(store)}”` : ""}</span>` : ""}
    <div class="row wrap" style="gap:8px">
      <label class="btn small"><input type="file" accept="image/*" capture="environment" hidden data-change="rvColorPhoto">Match with camera</label>
      <label class="btn small"><input type="file" accept="image/*" hidden data-change="rvColorPhoto">From a photo</label>
    </div>
    <span class="sub">Pattern</span><div class="chips wrap" role="group" aria-label="Pattern">${vocab.colors.patterns.map((p) => chipBtn(lib, "rvPattern", `data-value="${lib.esc(p.value)}"`, lib.esc(p.label), r.sv.pattern === p.value)).join("")}</div></section>`;
}

export function materialSection(ctx, r) {
  const { lib } = ctx;
  const vocab = ctx.data.review_vocabulary;
  const picked = r.sv.materials || [];
  const on = (v) => picked.some((m) => m.name === v);
  const groups = vocab.materials.groups.map((g) => `<span class="sub">${lib.esc(g.label)}</span><div class="chips wrap" role="group" aria-label="${lib.esc(g.label)}">${g.choices.map((c) =>
    chipBtn(lib, "rvMaterial", `data-value="${lib.esc(c.value)}"`, lib.esc(c.label), on(c.value))).join("")}</div>`).join("");
  const label = (v) => vocab.materials.groups.flatMap((g) => g.choices).find((c) => c.value === v)?.label || v;
  const total = picked.reduce((n, m) => n + (Number(m.percent) || 0), 0);
  const blend = r.blend && picked.length
    ? `<div class="stack" style="gap:6px">${picked.map((m) => `<label class="row" style="gap:8px"><span style="flex:1">${lib.esc(label(m.name))}</span>
        <input class="input" style="width:88px" type="number" min="1" max="100" inputmode="numeric" value="${m.percent ?? ""}" data-input="rvPercent" data-value="${lib.esc(m.name)}" aria-label="${lib.esc(label(m.name))} percent"> %</label>`).join("")}
        <span class="hint" data-blend-total>${total === 100 ? "Adds up to 100%" : `Adds up to ${total}% (needs 100%)`}</span></div>`
    : "";
  return `<section class="rv-section" data-section="rv-material"><div class="rv-head"><strong>Material</strong>${badge(r, "materials")}<span class="hint" style="margin-left:auto">Up to ${vocab.materials.max}</span></div>
    ${groups}
    ${picked.length ? `<label class="check"><input type="checkbox" data-change="rvBlend" ${r.blend ? "checked" : ""}> Add blend percentages</label>` : ""}${blend}</section>`;
}

export function shapeSection(ctx, r) {
  const { lib } = ctx;
  const kind = kindOf(ctx.data.review_vocabulary, r.sv.kind);
  if (!kind || !(kind.shape || []).length) return "";
  const shape = r.sv.shape || {};
  const count = Object.values(shape).filter(Boolean).length;
  const rows = kind.shape.map((row) => `<span class="sub">${lib.esc(row.label)}</span><div class="chips wrap" role="group" aria-label="${lib.esc(row.label)}">${row.choices.map((c) =>
    chipBtn(lib, "rvShape", `data-row="${lib.esc(row.key)}" data-value="${lib.esc(c.value)}"`, lib.esc(c.label), shape[row.key] === c.value)).join("")}</div>`).join("");
  return `<details class="more rv-section" data-section="rv-shape" ${r.shapeOpen || count ? "open" : ""}>
    <summary data-act="rvShapeOpen">Fit &amp; shape (optional)${count ? ` · ${count} set` : ""}${badge(r, "shape")}</summary>${rows}</details>`;
}

function badge(r, key) {
  const s = (r.ssrc || {})[key];
  if (!s) return "";
  const text = s === "email" ? "from email" : s === "name" ? "from name" : s === "store" ? "from store" : "suggested";
  return `<span class="src-badge ${s === "email" ? "email" : "suggested"}" data-src="${s}">${text}</span>`;
}

function suggestionRow(ctx, r, card) {
  const { lib } = ctx;
  const opt = card.review_structured?.options || {};
  const vocab = ctx.data.review_vocabulary;
  const parts = [];
  for (const s of opt.size || []) parts.push(`<button type="button" class="chip small-chip" data-act="rvUseSize" data-value='${lib.esc(JSON.stringify(s.value))}'>Size ${lib.esc(s.label)}</button>`);
  for (const c of opt.colors || []) {
    const f = vocab.colors.families.find((x) => x.key === c.family);
    const sh = f?.shades.find((x) => x.key === c.shade);
    if (f) parts.push(`<button type="button" class="chip small-chip" data-act="rvColor" data-family="${lib.esc(c.family)}" data-shade="${lib.esc(c.shade || "")}"><span class="dot-sm" style="background:${(sh || f).hex}"></span>${lib.esc((sh || f).label)}</button>`);
  }
  for (const m of opt.materials || []) parts.push(`<button type="button" class="chip small-chip" data-act="rvMaterial" data-value="${lib.esc(m)}" data-only-add="1">${lib.esc(m[0].toUpperCase() + m.slice(1))}</button>`);
  if (!parts.length) return "";
  return `<div class="stack" style="gap:6px" data-section="rv-suggestions"><span class="sub">From your closet (${lib.esc(opt.basis || "closet")})</span><div class="chips wrap">${parts.join("")}</div></div>`;
}

/** v0.3.29 (garment_structured): a garment's saved values in the review's state. */
export function fromGarment(g) {
  const s = structuredClone(g.structured || {});
  const sv = {
    kind: s.kind || null, size: s.size || null, colors: s.colors || [], pattern: s.pattern || null,
    materials: s.materials || [], shape: s.shape || {}, care_symbols: s.care_symbols || [],
  };
  return { garmentId: g.id, sv, ssrc: {}, colorFocus: sv.colors.length ? 0 : null, blend: sv.materials.some((m) => m.percent != null) };
}

/** Kind of item chips (the review's first row). */
export function kindSection(ctx, r) {
  const { lib } = ctx;
  const vocab = ctx.data.review_vocabulary;
  const kinds = vocab.kinds.map((k) => chipBtn(lib, "rvKind", `data-value="${lib.esc(k.key)}"`, lib.esc(k.label), r.sv.kind === k.key)).join("");
  return `<section class="rv-section"><div class="rv-head"><strong>Kind of item</strong>${badge(r, "kind")}</div><div class="chips strip" role="group" aria-label="Kind of item">${kinds}</div></section>`;
}

/** The structured details step (replaces the plain text boxes). */
export function detailsStep(ctx, r, card, steps) {
  const { lib } = ctx;
  const vocab = ctx.data.review_vocabulary;
  const opt = card.review_structured?.options || {};
  const brands = (opt.brand || []).filter((b) => b && b !== r.brand);
  const textBadge = (k) => ((r.src || {})[k] ? `<span class="src-badge ${r.src[k] === "email" ? "email" : "suggested"}" data-src="${r.src[k]}">${r.src[k] === "email" ? "from email" : r.src[k] === "store" ? "from store" : "suggested"}</span>` : "");
  const kinds = vocab.kinds.map((k) => chipBtn(lib, "rvKind", `data-value="${lib.esc(k.key)}"`, lib.esc(k.label), r.sv.kind === k.key)).join("");
  const missing = !card.color && !card.size;
  const reread = missing && ctx.data.role !== "member" && ctx.data.purchases?.connected
    ? `<button type="button" class="btn small" data-act="rvReread" data-card="${lib.esc(card.id)}" ${r.rereading ? "disabled" : ""}>${r.rereading ? "Reading…" : "Read the email again"}</button>`
    : "";
  return `<form class="card stack" data-section="review-details" data-submit="reviewDetails" data-structured="1">
      <label class="field"><span class="row" style="gap:6px">Name${textBadge("name")}</span><input class="input" name="name" maxlength="100" value="${lib.esc(r.name || "")}" data-input="rvText" data-field="name"></label>
      <label class="field"><span class="row" style="gap:6px">Brand${textBadge("brand")}</span><input class="input" name="brand" maxlength="60" value="${lib.esc(r.brand || "")}" data-input="rvText" data-field="brand" list="rv-brands"></label>
      ${brands.length ? `<div class="chips wrap" data-section="rv-brands">${brands.map((b) => `<button type="button" class="chip small-chip" data-act="rvBrand" data-value="${lib.esc(b)}">${lib.esc(b)}</button>`).join("")}</div>` : ""}
      ${reread ? `<div class="row wrap" style="gap:8px"><span class="hint" style="flex:1">The email's color and size didn't come through.</span>${reread}</div>` : ""}
      <section class="rv-section"><div class="rv-head"><strong>Kind of item</strong>${badge(r, "kind")}</div><div class="chips strip" role="group" aria-label="Kind of item">${kinds}</div></section>
      ${suggestionRow(ctx, r, card)}
      ${sizeSection(ctx, r)}${colorSection(ctx, r)}${materialSection(ctx, r)}${shapeSection(ctx, r)}
      <button class="btn block primary">Next</button></form>
    ${steps[0] === "details" ? "" : `<button type="button" class="btn block" data-act="reviewStep" data-step="owner">Back</button>`}`;
}

/** Care symbols, above the wash bin and dry type on the care step. */
export function careSymbols(ctx, r) {
  const { lib } = ctx;
  const care = ctx.data.review_vocabulary.care;
  const picked = r.sv.care_symbols || [];
  const off = turnedOff(care, picked);
  const groups = care.groups.map((g) => {
    const syms = care.symbols.filter((s) => s.group === g.key);
    const rows = [...new Set(syms.map((s) => s.row))];
    const body = rows.map((row) => {
      const chips = syms.filter((s) => s.row === row).map((s) => {
        const on = picked.includes(s.code);
        const dis = !on && off.has(s.code);
        return `<button type="button" class="care-chip${s.kind === "never" ? " neg" : ""}" data-act="rvCare" data-code="${s.code}" aria-pressed="${on}" ${dis ? 'aria-disabled="true" disabled' : ""} aria-label="${lib.esc(`${g.label} ${ROW_LABEL[row] || ""} ${s.label}`.replace(/\s+/g, " "))}">
          <span class="disc">${careSvg(s.code)}${on ? '<span class="tick">✓</span>' : ""}</span><span class="lbl">${lib.esc(s.word || s.label)}${s.detail ? `<br><span class="t2">${lib.esc(s.detail)}</span>` : ""}</span></button>`;
      }).join("");
      return `${rows.length > 1 || ROW_LABEL[row] ? `<span class="sub">${lib.esc(ROW_LABEL[row] || row)}</span>` : ""}<div class="care-row">${chips}</div>`;
    }).join("");
    return `<section class="care-group"><div class="rv-head"><strong>${lib.esc(g.label)}</strong><span class="hint">${lib.esc(g.hint || "")}</span></div>${body}</section>`;
  }).join("");
  const mini = picked.map((c) => `<span class="mini">${careSvg(c, 22)}</span>`).join("");
  return `<div class="stack" data-section="rv-care"><div class="rv-head"><strong>Care symbols</strong>${badge(r, "care_symbols")}<span class="hint" style="margin-left:auto">Match the tag</span></div>
    ${picked.length ? `<div class="care-summary" aria-label="Picked symbols">${mini}<button type="button" class="link" data-act="rvCareClear">Clear</button></div>` : ""}${groups}</div>`;
}

export function turnedOff(care, picked) {
  const off = new Set();
  for (const code of picked) {
    for (const c of care.turns_off?.[code] || []) off.add(c);
    const sym = care.symbols.find((s) => s.code === code);
    if (sym && sym.kind === "never") for (const s of care.symbols) if (s.row === sym.row && s.code !== code) off.add(s.code);
  }
  return off;
}

/** What purchases/new_garment gets as `review`. */
export function payload(r) {
  const sv = r.sv;
  const out = { kind: sv.kind || null, colors: sv.colors || [], pattern: sv.pattern || null, care_symbols: sv.care_symbols || [], shape: sv.shape || {} };
  out.materials = (sv.materials || []).map((m) => ({ name: m.name, percent: r.blend && m.percent ? Number(m.percent) : null }));
  const size = sv.size;
  out.size = size && size.system && (size.label || size.waist || size.system === "one-size") ? size : null;
  return out;
}

// --- color from a photo: the middle of the picture, matched to the nearest shade --
function toLab([r, g, b]) {
  const lin = (c) => { c /= 255; return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; };
  const [R, G, B] = [lin(r), lin(g), lin(b)];
  const f = (t) => (t > 216 / 24389 ? Math.cbrt(t) : (24389 / 27 * t + 16) / 116);
  const x = f((R * 0.4124 + G * 0.3576 + B * 0.1805) / 0.95047);
  const y = f(R * 0.2126 + G * 0.7152 + B * 0.0722);
  const z = f((R * 0.0193 + G * 0.1192 + B * 0.9505) / 1.08883);
  return [116 * y - 16, 500 * (x - y), 200 * (y - z)];
}
const hexRgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
export function nearestColor(vocab, rgb) {
  const lab = toLab(rgb);
  let best = null;
  for (const f of vocab.colors.families) {
    if (f.key === "multicolour" || f.key === "metallic") continue;
    for (const c of [{ key: null, label: f.label, hex: f.hex }, ...f.shades]) {
      const l2 = toLab(hexRgb(c.hex));
      const d = (lab[0] - l2[0]) ** 2 + (lab[1] - l2[1]) ** 2 + (lab[2] - l2[2]) ** 2;
      if (!best || d < best.d) best = { d, family: f.key, shade: c.key, label: c.key ? `${f.label} · ${c.label}` : f.label };
    }
  }
  return best;
}
async function averageColor(file) {
  const url = URL.createObjectURL(file);
  try {
    const img = await new Promise((ok, bad) => { const i = new Image(); i.onload = () => ok(i); i.onerror = bad; i.src = url; });
    const canvas = document.createElement("canvas");
    canvas.width = 48; canvas.height = 48;
    const g = canvas.getContext("2d");
    const w = img.naturalWidth, h = img.naturalHeight, side = Math.min(w, h) * 0.4;
    g.drawImage(img, (w - side) / 2, (h - side) / 2, side, side, 0, 0, 48, 48);
    const px = g.getImageData(0, 0, 48, 48).data;
    const sum = [0, 0, 0];
    for (let i = 0; i < px.length; i += 4) { sum[0] += px[i]; sum[1] += px[i + 1]; sum[2] += px[i + 2]; }
    const n = px.length / 4;
    return sum.map((v) => Math.round(v / n));
  } finally { URL.revokeObjectURL(url); }
}

// --- actions -------------------------------------------------------------------
const put = (ctx, patch, src = null) => {
  const r = ctx.state.review;
  const ssrc = { ...(r.ssrc || {}) };
  if (src) delete ssrc[src];
  ctx.update({ review: { ...r, ...patch, ssrc } });
};
const setSv = (ctx, key, value, extra = {}) => put(ctx, { sv: { ...ctx.state.review.sv, [key]: value }, ...extra }, key);

export const actions = {
  rvText(ctx, el) { ctx.state.review[el.dataset.field] = el.value; const src = ctx.state.review.src; if (src) delete src[el.dataset.field]; },
  rvBrand(ctx, el) {
    const r = ctx.state.review;
    const src = { ...(r.src || {}) }; delete src.brand;
    ctx.update({ review: { ...r, brand: el.dataset.value, src } });
  },
  rvKind(ctx, el) {
    const r = ctx.state.review;
    const kind = r.sv.kind === el.dataset.value ? null : el.dataset.value;
    const vocab = ctx.data.review_vocabulary;
    const rows = new Set((kindOf(vocab, kind)?.shape || []).map((x) => x.key));
    const shape = Object.fromEntries(Object.entries(r.sv.shape || {}).filter(([k]) => rows.has(k)));
    const systems = kindOf(vocab, kind)?.size_systems || [];
    const size = r.sv.size && (systems.includes(r.sv.size.system) || r.sv.size.system === "other") ? r.sv.size : null;
    put(ctx, { sv: { ...r.sv, kind, shape, size } }, "kind");
  },
  rvSize(ctx, el) {
    const r = ctx.state.review;
    const { field, value } = el.dataset;
    let size = { ...(r.sv.size || {}) };
    if (field === "system") {
      if (size.system === value) return;
      size = { system: value, region: "US" };
      if (value === "one-size") size.label = "One size";
    } else if (field === "gender") {
      size = { system: "shoe", gender: value, region: value === "kids" ? "US" : size.region || "US", width: size.width };
    } else if (field === "region") {
      size = { ...size, region: value, label: undefined };
    } else {
      size[field] = size[field] === value && field !== "label" ? undefined : value;
    }
    setSv(ctx, "size", size);
  },
  rvSizeSelect(ctx, el) {
    const size = { ...(ctx.state.review.sv.size || {}), [el.dataset.field]: el.value ? Number(el.value) : undefined };
    setSv(ctx, "size", size);
  },
  rvSizeText(ctx, el) { ctx.state.review.sv.size = { system: "other", label: el.value }; },
  rvUseSize(ctx, el) { setSv(ctx, "size", JSON.parse(el.dataset.value)); },
  rvColor(ctx, el) {
    const r = ctx.state.review;
    const max = ctx.data.review_vocabulary.colors.max;
    const colors = [...(r.sv.colors || [])];
    const family = el.dataset.family;
    const shade = el.dataset.shade || null;
    const i = colors.findIndex((c) => c.family === family);
    if (i >= 0 && !shade) {
      // Tapping a picked color: focus it for shades, or drop it if it already had focus.
      if (r.colorFocus === i) { colors.splice(i, 1); setSv(ctx, "colors", colors, { colorFocus: colors.length ? 0 : null }); return; }
      put(ctx, { colorFocus: i });
      return;
    }
    if (i >= 0) { colors[i] = { ...colors[i], shade }; setSv(ctx, "colors", colors, { colorFocus: i }); return; }
    if (colors.length >= max) { ctx.toast(`Up to ${max} colors. Tap one twice to remove it.`, true); return; }
    colors.push({ family, shade, name: null });
    setSv(ctx, "colors", colors, { colorFocus: colors.length - 1 });
  },
  rvShade(ctx, el) {
    const r = ctx.state.review;
    const colors = [...r.sv.colors];
    const c = colors[r.colorFocus];
    if (!c) return;
    colors[r.colorFocus] = { ...c, shade: c.shade === el.dataset.shade ? null : el.dataset.shade };
    setSv(ctx, "colors", colors);
  },
  async rvColorPhoto(ctx, el) {
    const file = el.files && el.files[0];
    el.value = "";
    if (!file) return;
    const vocab = ctx.data.review_vocabulary;
    const match = nearestColor(vocab, await averageColor(file));
    if (!match) return;
    // Spoken by screen readers: the toast is a status region.
    ctx.toast(`Looks like ${match.label}`);
    const fake = { dataset: { family: match.family, shade: match.shade || "" } };
    const r = ctx.state.review;
    if (!(r.sv.colors || []).some((c) => c.family === match.family) && (r.sv.colors || []).length >= vocab.colors.max) return;
    actions.rvColor(ctx, fake);
  },
  rvPattern(ctx, el) { setSv(ctx, "pattern", ctx.state.review.sv.pattern === el.dataset.value ? null : el.dataset.value); },
  rvMaterial(ctx, el) {
    const r = ctx.state.review;
    const max = ctx.data.review_vocabulary.materials.max;
    const list = [...(r.sv.materials || [])];
    const i = list.findIndex((m) => m.name === el.dataset.value);
    if (i >= 0) { if (el.dataset.onlyAdd) return; list.splice(i, 1); } else {
      if (list.length >= max) { ctx.toast(`Up to ${max} materials`, true); return; }
      list.push({ name: el.dataset.value, percent: null });
    }
    setSv(ctx, "materials", list);
  },
  rvBlend(ctx, el) { put(ctx, { blend: el.checked }); },
  rvPercent(ctx, el) {
    const r = ctx.state.review;
    const m = r.sv.materials.find((x) => x.name === el.dataset.value);
    if (m) m.percent = el.value === "" ? null : Number(el.value);
    const total = r.sv.materials.reduce((n, x) => n + (Number(x.percent) || 0), 0);
    const hint = el.getRootNode().querySelector("[data-blend-total]");
    if (hint) hint.textContent = total === 100 ? "Adds up to 100%" : `Adds up to ${total}% (needs 100%)`;
  },
  rvShape(ctx, el) {
    const shape = { ...(ctx.state.review.sv.shape || {}) };
    const { row, value } = el.dataset;
    if (shape[row] === value) delete shape[row]; else shape[row] = value;
    setSv(ctx, "shape", shape, { shapeOpen: true });
  },
  rvShapeOpen(ctx) { ctx.state.review.shapeOpen = !ctx.state.review.shapeOpen; },
  rvCare(ctx, el) {
    const r = ctx.state.review;
    const care = ctx.data.review_vocabulary.care;
    const code = el.dataset.code;
    const sym = care.symbols.find((s) => s.code === code);
    let picked = [...(r.sv.care_symbols || [])];
    if (picked.includes(code)) picked = picked.filter((c) => c !== code);
    else {
      if (sym.kind !== "add") picked = picked.filter((c) => care.symbols.find((s) => s.code === c)?.row !== sym.row || care.symbols.find((s) => s.code === c)?.kind === "add");
      picked.push(code);
      const off = turnedOff(care, picked);
      picked = picked.filter((c) => c === code || !off.has(c));
    }
    const order = care.symbols.map((s) => s.code);
    picked.sort((a, b) => order.indexOf(a) - order.indexOf(b));
    setSv(ctx, "care_symbols", picked);
  },
  rvCareClear(ctx) { setSv(ctx, "care_symbols", []); },
  async rvReread(ctx, el) {
    const r = ctx.state.review;
    ctx.update({ review: { ...r, rereading: true } });
    const res = await ctx.ws("purchases/reread", { card_ids: [el.dataset.card] });
    await ctx.reload();
    const now = ctx.fresh ? ctx.fresh() : ctx;
    const card = (now.data.purchases?.cards || []).find((c) => c.id === r.cardId);
    const cur = now.state.review;
    if (!cur) return;
    if (res && card && (card.color || card.size)) {
      const fresh = initial(card);
      const sv = { ...cur.sv };
      for (const k of ["size", "colors", "materials", "care_symbols"]) {
        const empty = Array.isArray(sv[k]) ? !sv[k].length : !sv[k];
        if (empty && fresh.sv[k] && (!Array.isArray(fresh.sv[k]) || fresh.sv[k].length)) sv[k] = fresh.sv[k];
      }
      now.update({ review: { ...cur, sv, ssrc: { ...fresh.ssrc, ...(cur.ssrc || {}) }, rereading: false } });
      now.toast("Read the email again: details filled in");
    } else {
      now.update({ review: { ...cur, rereading: false } });
      if (res) now.toast("Read the email again: it doesn't print color or size");
    }
  },
};
