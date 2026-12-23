// Shared helpers for the Laundry Hub panel views. No dependencies.

export const esc = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);

export const STATION_LABEL = { laundry: "Laundry room", closet_1: "Closet 1", closet_2: "Closet 2" };
// v0.3.19: closets come from the server (added, renamed, deleted in Settings).
// Labels for closet ids are filled from data.closets by setClosets().
let CLOSETS = [{ id: "closet_1", name: "Closet 1" }, { id: "closet_2", name: "Closet 2" }];
export const closets = () => CLOSETS;
export const closetIds = () => CLOSETS.map((c) => c.id);
export const isCloset = (id) => typeof id === "string" && id.startsWith("closet_");
export const closetName = (id) => CLOSETS.find((c) => c.id === id)?.name || "Deleted closet";
// v0.3.27: the closets a garment's page offers: its owner's (Whose closet).
// Every closet when it has no owner, or its owner has no closet.
export const closetsFor = (g) => {
  const mine = g.owner ? CLOSETS.filter((c) => (c.people || []).includes(g.owner)) : [];
  return mine.length ? mine : CLOSETS;
};
export const setClosets = (list) => {
  if (!Array.isArray(list) || !list.length) return;
  CLOSETS = [...list].sort((a, b) => (a.order - b.order) || String(a.name).localeCompare(String(b.name)));
  for (const c of CLOSETS) { STATION_LABEL[c.id] = c.name; LOCATION_LABEL[c.id] = c.name; }
};
// Station name for display; phone taps (v0.2.3) arrive as "phone:<device>".
export const stationLabel = (station) => {
  const s = String(station || "");
  if (s.startsWith("phone:")) return `Phone · ${s.slice(6) || "phone"}`;
  if (s === "manual") return "By hand";
  return STATION_LABEL[s] || s;
};
export const LOCATION_LABEL = {
  closet_1: "Closet 1", closet_2: "Closet 2", in_wash: "In wash", drying: "Drying",
  new: "Not placed", missing: "Missing", put_away: "Put away", wearing: "Out / wearing",
  laundry: "Clean (to put away)",
};
export const WEAR_FOR_LABEL = {
  any: "Anything", work: "Work", off_duty: "Never to work", occasion: "Occasions", athletic: "Athletic",
};
export const FIELD_LABEL = {
  type: "Type", subtype: "Kind", colors: "Color", pattern: "Pattern", sleeve_length: "Sleeve",
  neckline: "Neckline", length: "Length", fit: "Fit", rise: "Rise", material: "Material",
  formality: "Formality", warmth: "Warmth", seasons: "Seasons", occasions: "Occasions",
  style_tags: "Style", summary: "Summary", wear_for: "Wear for", uniform: "Uniform",
  owner: "Owner", wash_bin: "Wash bin", dry_type: "Dry type",
};

const svg = (d, size = 22, extra = "") =>
  `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" ${extra}>${d}</svg>`;

export const ICON = {
  home: svg('<path d="M3 11l9-7 9 7v9H3z"/>'),
  closet: svg('<path d="M12 4l8 5-8 5-8-5zM4 14l8 5 8-5"/>'),
  add: svg('<circle cx="12" cy="12" r="9"/><path d="M12 8v8M8 12h8"/>'),
  settings: svg('<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1"/>'),
  plus: svg('<path d="M12 5v14M5 12h14"/>', 22, 'stroke-width="2.4"'),
  back: svg('<path d="M15 6l-6 6 6 6"/>', 20, 'stroke-width="2.2"'),
  more: svg('<circle cx="5" cy="12" r="1.5"/><circle cx="12" cy="12" r="1.5"/><circle cx="19" cy="12" r="1.5"/>', 20),
  search: svg('<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/>', 18),
  alert: svg('<path d="M12 8v5M12 17h.01"/><circle cx="12" cy="12" r="9"/>', 20),
  chevron: svg('<path d="M9 6l6 6-6 6"/>', 18),
  close: svg('<path d="M6 6l12 12M18 6L6 18"/>', 18),
  check: svg('<path d="M5 12l5 5 9-10"/>', 16, 'stroke-width="3"'),
  tag: svg('<path d="M6 8a8 8 0 0 1 0 8M9.5 9.5a4 4 0 0 1 0 5M14 4l6 6-8 10-6-6z"/>', 40, 'stroke-width="1.8"'),
  camera: svg('<path d="M4 8h3l2-3h6l2 3h3v11H4z"/><circle cx="12" cy="13" r="3.5"/>', 20),
  image: svg('<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="2"/><path d="M21 17l-5-5-9 8"/>', 20),
  link: svg('<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>', 20),
  lock: svg('<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>', 12, 'class="lock" stroke-width="2.4"'),
  sparkle: svg('<path d="M12 3l1.8 4.6L18 9l-4.2 1.4L12 15l-1.8-4.6L6 9l4.2-1.4zM19 15l.9 2.1L22 18l-2.1.9L19 21l-.9-2.1L16 18l2.1-.9z"/>', 18),
  filter: svg('<path d="M4 6h16M7 12h10M10 18h4"/>', 18),
  // v0.3.15: the progress flow (T-shirt, hamper, dryer, hanger).
  // MDI tshirt-crew-outline (Pictogrammers, Apache 2.0): matches the app's SF Symbol "tshirt".
  tshirt: `<svg width="28" height="28" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M16,21H8A1,1 0 0,1 7,20V12.07L5.7,13.12C5.31,13.5 4.68,13.5 4.29,13.12L1.46,10.29C1.07,9.9 1.07,9.27 1.46,8.88L7.34,3H9C9,4.1 10.34,5 12,5C13.66,5 15,4.1 15,3H16.66L22.54,8.88C22.93,9.27 22.93,9.9 22.54,10.29L19.71,13.12C19.32,13.5 18.69,13.5 18.3,13.12L17,12.07V20A1,1 0 0,1 16,21M20.42,9.58L16.11,5.28C15.8,5.63 15.43,5.94 15,6.2C14.16,6.7 13.13,7 12,7C10.3,7 8.79,6.32 7.89,5.28L3.58,9.58L5,11L8,9H9V19H15V9H16L19,11L20.42,9.58Z"/></svg>`,
  hamper: svg('<path d="M4 7.5h16v2.5H4z"/><path d="M5.5 10l1.3 10h10.4l1.3-10"/><path d="M9.5 12.5l.4 5M14.5 12.5l-.4 5M12 12.5v5"/><path d="M10 7.5c0-1.2.9-2 2-2s2 .8 2 2"/>', 28),
  dryer: svg('<rect x="4.5" y="3" width="15" height="18" rx="2"/><circle cx="12" cy="13.5" r="4.2"/><path d="M7.5 6.3h.01M10 6.3h4"/><path d="M10.2 13.8c.6-.8 1.2-.8 1.8 0s1.2.8 1.8 0"/>', 28),
  hanger: svg('<path d="M10 6.2a2 2 0 1 1 2.6 1.9c-.4.1-.6.5-.6.9v1"/><path d="M12 10l8.6 5.8c.8.5.4 1.7-.5 1.7H3.9c-.9 0-1.3-1.2-.5-1.7z"/>', 28),
  scan: svg('<path d="M7 8a6 6 0 0 1 0 8M10.5 9.5a3 3 0 0 1 0 5M14 6a9 9 0 0 1 0 12"/>', 24, 'stroke-width="2.2"'),
};

export const initials = (name) => {
  const words = String(name || "?").trim().split(/\s+/).filter(Boolean);
  const letters = words.length > 1 ? words[0][0] + words[1][0] : (words[0] || "?").slice(0, 2);
  return letters.toUpperCase();
};

export const rgb = (color) => (Array.isArray(color) ? `rgb(${color.map(Number).join(",")})` : color || "#9aa5a8");

// Readable text on a coloured tile (WCAG relative luminance).
export const onColor = (color) => {
  const [r, g, b] = Array.isArray(color) ? color.map(Number) : [154, 165, 168];
  const lin = (c) => { const s = c / 255; return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4; };
  const lum = 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
  return lum > 0.4 ? "#1C1B19" : "#FFFFFF";
};

export const timeAgo = (iso) => {
  if (!iso) return "never";
  const seconds = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (seconds < 60) return "just now";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 48) return `${hours} h ago`;
  return `${Math.round(hours / 24)} days ago`;
};

export const money = (amount, currency) => {
  if (amount === null || amount === undefined || amount === "") return "";
  try {
    return new Intl.NumberFormat(undefined, { style: "currency", currency: currency || "USD" }).format(amount);
  } catch (_err) {
    return `${amount} ${currency || ""}`.trim();
  }
};

// v0.3.30: the server keeps weather in °C; show it in Home Assistant's unit.
// "39–48°F", or "43°F" when high and low are the same or unknown.
export const weatherTemps = (w, unit) => {
  const f = unit === "°F";
  const t = (c) => Math.round(f ? (c * 9) / 5 + 32 : c);
  const deg = f ? "°F" : "°C";
  if (w?.high_c != null && w.low_c != null && t(w.low_c) !== t(w.high_c)) return `${t(w.low_c)}–${t(w.high_c)}${deg}`;
  return w?.temperature_c != null ? `${t(w.temperature_c)}${deg}` : "";
};

// v0.3.18: stored words stay as they are; what's shown is US English.
const US_WORDS = { grey: "gray", multicolour: "multicolor", colour: "color", "charcoal grey": "charcoal gray", "heather grey": "heather gray" };
export const usWord = (text) => US_WORDS[String(text || "").toLowerCase()] || String(text || "");
export const capitalize = (text) => usWord(text).replace(/^./, (c) => c.toUpperCase());

// Where a garment is, as a short label and whether it needs attention.
export const whereLabel = (g, zoneName) => {
  if (g.missing) return { text: "Missing", warn: true };
  // v0.3.9: machine-dried after a load, still in the laundry room.
  if (g.state === "put_away" && g.location === "laundry") return { text: "Clean", warn: false, long: "Clean · to put away" };
  if (g.state === "put_away") return { text: g.location ? (isCloset(g.location) ? closetName(g.location) : STATION_LABEL[g.location] || g.location) : "Put away", warn: false };
  if (g.state === "in_wash") return { text: "In wash", warn: false, long: `In wash · ${zoneName(g.wash_bin)}` };
  if (g.state === "drying") return { text: "Drying", warn: false, long: `Drying · ${zoneName(g.dry_type)}` };
  // v0.3.0: taken out of the closet; "Out" = on the pile, could wear again.
  if (g.state === "wearing") return { text: g.out?.pile ? "Out" : "Wearing", warn: false, long: g.out?.pile ? "Out · could wear again" : "Wearing" };
  return { text: "Not placed", warn: false };
};

// Small, labelled tile used when a garment has no photo.
export const tile = (g, bin, size = "") => {
  const color = bin ? bin.color : [154, 165, 168];
  return `<div class="${size}" style="background:${rgb(color)};color:${onColor(color)};width:100%;height:100%;display:flex;align-items:center;justify-content:center" aria-hidden="true">${esc(initials(g.name))}</div>`;
};

export const coverThumb = (g) => (g.photo_urls && g.photo_urls[0] ? g.photo_urls[0].thumb : null);

export async function downscaleIfHuge(file, maxBytes = 9.5 * 1024 * 1024) {
  // The server resizes everything; this only keeps huge camera files under the 10 MB cap.
  if (file.size <= maxBytes || !file.type.startsWith("image/") || typeof createImageBitmap !== "function") return file;
  const bitmap = await createImageBitmap(file);
  const scale = Math.min(1, 2400 / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.9));
  return blob ? new File([blob], "photo.jpg", { type: "image/jpeg" }) : file;
}

// iPhones save HEIC/HEIF, which the server (Pillow) can't read. Convert it to
// JPEG in the browser; Safari can decode it, most other browsers can't.
export const HEIC_UNSUPPORTED =
  "This photo format isn't supported — change your iPhone camera setting to Most Compatible, or take the photo from the Add screen.";

export const isHeic = (file) =>
  /^image\/hei[cf](-sequence)?$/i.test(file?.type || "") || /\.(heic|heif)$/i.test(file?.name || "");

export async function heicToJpeg(file, maxEdge = 4000) {
  if (typeof createImageBitmap !== "function") throw new Error(HEIC_UNSUPPORTED);
  let bitmap;
  try {
    bitmap = await createImageBitmap(file);
  } catch (_err) {
    throw new Error(HEIC_UNSUPPORTED);
  }
  const scale = Math.min(1, maxEdge / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(bitmap.width * scale));
  canvas.height = Math.max(1, Math.round(bitmap.height * scale));
  canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close?.();
  const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.9));
  if (!blob) throw new Error(HEIC_UNSUPPORTED);
  const base = String(file.name || "photo").replace(/\.[^.]*$/, "") || "photo";
  return new File([blob], `${base}.jpg`, { type: "image/jpeg" });
}

// Everything the browser does to a photo before upload.
export async function prepareUpload(file) {
  if (isHeic(file)) return downscaleIfHuge(await heicToJpeg(file));
  return downscaleIfHuge(file);
}

// --- purchase cards (v0.2.1) ------------------------------------------------------

export const shortDate = (iso) => {
  if (!iso) return "";
  const d = new Date(`${String(iso).slice(0, 10)}T12:00:00`);
  return Number.isNaN(d.getTime()) ? String(iso) : d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
};

export const unmatchedCards = (data) => (data.purchases?.cards || []).filter((c) => c.status === "new");

// One purchase card: photo, name, store · date · price.
export function purchaseCard(card, { act = "", attrs = "", pressed = null, ownerName = null } = {}) {
  const thumb = card.photo_urls && card.photo_urls[0] ? card.photo_urls[0].thumb : null;
  const meta = [card.store, shortDate(card.order_date), money(card.unit_price, card.currency)].filter(Boolean).join(" · ");
  const look = [card.brand && card.brand !== card.store ? card.brand : null, card.color, card.size, card.cut].filter(Boolean).join(" · ");
  const qty = Number(card.quantity || 1);
  const left = card.remaining ?? qty;
  const badge = qty > 1 ? `<span class="qty" title="${left < qty ? `${left} of ${qty} still to match` : `${qty} units`}">×${qty}${left < qty ? ` · ${left} left` : ""}</span>` : "";
  const owner = ownerName && card.owner ? `<span class="meta">For ${esc(ownerName(card.owner))}</span>` : "";
  const tried = card.tried_before ? `<span class="meta tried" data-section="tried-before">${esc(triedText(card.tried_before))}</span>` : "";
  const tag = act ? "button" : "div";
  return `<${tag} ${act ? `type="button" data-act="${act}"` : ""} class="pcard" data-card="${esc(card.id)}" ${attrs} ${pressed === null ? "" : `aria-pressed="${pressed}"`}>
    <div class="pmedia">${thumb ? `<img src="${esc(thumb)}" alt="" loading="lazy">` : `<span aria-hidden="true">${esc(initials(card.name))}</span>`}</div>
    <div class="pbody"><span class="name">${esc(card.name)}${badge ? ` ${badge}` : ""}</span><span class="meta">${esc(meta)}</span>
      ${look ? `<span class="meta">${esc(look)}</span>` : ""}${owner}${tried}</div></${tag}>`;
}

// v0.3.2: "Tried before: size M, returned (too small)".
export const OUTCOME_LABEL = { returning: "Returning", returned: "Returned", refunded: "Refunded", kept: "Kept", not_bought: "Left in store" };
export const REASON_LABEL = {
  too_small: "Too small", too_big: "Too big", too_short: "Too short", too_long: "Too long", fit: "Didn't fit right",
  quality: "Quality", colour: "Color", not_as_pictured: "Not as pictured", changed_mind: "Changed my mind", other: "Other",
};
export function triedText(t) {
  const reasons = (t.reasons || []).map((r) => REASON_LABEL[r] || r).join(", ");
  return `Tried before${t.size ? `: size ${t.size}` : ""}, ${(OUTCOME_LABEL[t.outcome] || t.outcome || "").toLowerCase()}${reasons ? ` (${reasons.toLowerCase()})` : ""}`;
}

// v0.2.8: every error that becomes text goes through here. HA's websocket can
// reject with objects that have no `message` (connection not ready, a
// reconnect, nested {error:{...}}): never show "[object Object]".
const CODE_TEXT = {
  1: "Can't connect to Home Assistant",
  2: "Home Assistant needs you to log in again",
  3: "Lost connection to Home Assistant",
  unknown_command: "Laundry Hub is still starting",
  not_loaded: "Laundry Hub is still starting",
};
const usable = (v) => (typeof v === "string" && v.trim() && !v.includes("[object Object]") ? v.trim() : null);

export function errorText(err, fallback = "Something went wrong") {
  if (err === null || err === undefined) return fallback;
  if (typeof err === "string") return usable(err) || fallback;
  const msg = usable(err.message) || usable(err.error?.message) || usable(err.body?.message);
  if (msg) return msg;
  const code = err.code ?? err.error?.code;
  if (code !== undefined && CODE_TEXT[code]) return CODE_TEXT[code];
  if (usable(String(code ?? ""))) return `Error: ${code}`;
  try {
    const json = JSON.stringify(err);
    if (json && json !== "{}" && json !== "null") return json.length > 120 ? `${json.slice(0, 117)}…` : json;
  } catch (_e) { /* circular: fall through */ }
  return usable(String(err)) || fallback;
}

// Errors that mean "not ready yet / reconnecting": the first load retries quietly.
export function isTransient(err) {
  const code = err?.code ?? err?.error?.code;
  return code === 1 || code === 3 || code === "unknown_command" || code === "not_loaded";
}
