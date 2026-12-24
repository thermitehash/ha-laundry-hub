// Shared harness for the panel's Playwright checks (smoke.mjs, parity.mjs):
// a stub `hass` + websocket, demo data and small helpers. No test runs here.
import { createRequire } from "node:module";
import { mkdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";

export const require = createRequire(import.meta.url);
export const { chromium } = require("playwright");
export const here = path.dirname(fileURLToPath(import.meta.url));
export const FRONTEND = path.join(here, "../../custom_components/laundry_hub/frontend");
export const SHOTS = path.join(here, "screenshots");
mkdirSync(SHOTS, { recursive: true });

// v0.3.18: the review pickers' vocabulary, as the server sends it
// (tests/test_v0318.py keeps this file equal to review.vocabulary()).
export const VOCAB = JSON.parse(readFileSync(path.join(here, "vocabulary.json"), "utf8"));

export const XSS = '<img src=x onerror="window.__xss=1">';
export const now = Date.now();
export const iso = (minutesAgo) => new Date(now - minutesAgo * 60000).toISOString();
export const PIXEL = "data:image/svg+xml;utf8," + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="40" height="30"><rect width="40" height="30" fill="#2a2f8f"/></svg>');

export function garment(id, name, extra = {}) {
  return {
    id, uids: [`04A1B2C3D4E5${id.slice(-2).padStart(2, "0")}`], name, owner: "person.heather", wash_bin: "b1", dry_type: "d1",
    notes: "", photos: [], photo_urls: [], state: "put_away", location: "closet_1", last_seen: { time: iso(30), station: "closet_1" },
    last_laundry_tap: null, created: iso(5000), recent_taps: [{ time: iso(30), station: "closet_1", event: "put_away", mode: "auto", repeat: false }],
    lifecycle: "active", photo: null, missing: false, flow: "closet", to_put_away: false, ...extra,
  };
}

export function data(wardrobe) {
  const desc = (type, subtype, colors, extra = {}) => ({
    type, subtype, colors: colors.map((name) => ({ name, hex: name === "navy" ? "#1E2A5A" : "#D32F2F" })), pattern: "solid",
    sleeve_length: "long", neckline: "crew", length: "hip", fit: "regular", rise: "n/a", material: ["cotton"], formality: 2,
    warmth: 3, seasons: ["fall", "winter"], occasions: ["casual"], style_tags: ["cozy"], summary: "A soft long-sleeve knit.", ...extra,
  });
  const w = (g, d, more = {}) => (wardrobe ? { ...g, description: d, description_provenance: { type: "ai", fit: "user" }, description_confidence: { type: 0.9 }, description_ai: d, description_model: "ai_task.openai", description_updated: iso(60), brand: "Old Navy", size: { label: "M", system: "letter", cut: "regular", brand_size_note: null }, purchase: { store: "Old Navy", purchased_on: "2025-10-02", price: 39.99, currency: "USD", product_url: "https://example.com/p", order_ref: null, source: "url" }, wear_for: "any", uniform: false, needs_review: false, ...more } : g);
  const garments = [
    w(garment("g01", `Navy cardigan ${XSS}`, { photos: ["g01-a.jpg", "g01-b.jpg"], photo_urls: [{ name: "g01-a.jpg", full: PIXEL, thumb: PIXEL }, { name: "g01-b.jpg", full: PIXEL, thumb: PIXEL }] }), desc("top", "cardigan", ["navy"])),
    w(garment("g02", "Red sweater", { state: "in_wash", location: "laundry", flow: "bin" }), desc("top", "sweater", ["red"])),
    w(garment("g03", "Grey hoodie", { missing: true, owner: null }), null, { needs_review: true }),
    w(garment("g04", "Black leggings", { state: "drying", location: "laundry", flow: "drying", recent_taps: [{ time: iso(120), station: "laundry", event: "drying", mode: "auto", repeat: false }] }), desc("bottom", "leggings", ["navy"], { rise: "high", sleeve_length: "n/a" })),
    w(garment("g06", "Linen shirt", { uids: [], tagged: false, location: null, last_seen: null, recent_taps: [], state_source: "manual", state_updated: iso(60 * 24 * 10), state_confidence: 0.7 }), desc("top", "button-down", ["cream"])),
    w(garment("g05", "White button-down", { location: "closet_2", wash_bin: "b2" }), desc("top", "button-down", ["navy"]), { purchase: { store: "Target", purchased_on: "2026-11-20", price: 8, currency: "USD", product_url: "https://target.example/p", order_ref: "T-9", source: "email" } }),
  ];
  return {
    garments,
    wash_bins: [
      { id: "b1", type: "wash_bin", name: "Darks", color: [42, 47, 143], light_entity: "light.seg1", order: 0, usage: 4 },
      { id: "b2", type: "wash_bin", name: `Lights ${XSS}`, color: [255, 255, 255], light_entity: null, order: 1, usage: 1 },
    ],
    dry_types: [{ id: "d1", type: "dry_type", name: "Hang rod", color: [0, 200, 255], light_entity: null, order: 0, usage: 5 }],
    // v0.3.19: closets from the server (added, renamed, deleted in Settings).
    closets: [
      // v0.3.20: `people` whose default closet it is.
      { id: "closet_1", type: "closet", name: "Closet 1", order: 0, usage: 2, station: "closet_1", people: ["person.heather"] },
      { id: "closet_2", type: "closet", name: "Closet 2", order: 1, usage: 1, station: "closet_2", people: [] },
      { id: "closet_01hall", type: "closet", name: `Hall ${XSS}`, order: 2, usage: 0, station: null, people: [] },
    ],
    stations: ["laundry", "closet_1", "closet_2"],
    station_health: [
      { station: "laundry", configured: true, online: true, last_tap: iso(2) },
      { station: "closet_1", configured: true, online: false, last_tap: iso(400) },
      { station: "closet_2", configured: false, online: null, last_tap: null },
    ],
    last_unknown: { uid: "AABBCCDD", station: "closet_2", time: iso(2) },
    unknown_tags: [{ uid: "AABBCCDD", station: "closet_2", first_seen: iso(2), last_seen: iso(2), count: 1 }],
    missing_after_days: 14,
    // v0.3.15: the signed-in person's progress flow (the server computes it).
    me: "person.heather",
    flow: { standby: 0, bin: 1, drying: 1, drying_put_away: 0, closet: 3, untracked: 0 },
    units: { temperature: "°F", wind_speed: "mph" },  // v0.3.30
    entry_id: "e1",
    version: "0.2.0",
    owners: { "person.heather": { work_label: "Work", body_profile: null, schedule: null } },
    review_vocabulary: wardrobe ? VOCAB : null,
    wardrobe: { enabled: wardrobe, ai_entity: wardrobe ? "ai_task.openai" : null, currency: "USD", photo_limit: wardrobe ? 8 : 1 },
    follow_ha_theme: false,
    taxonomy: wardrobe ? {
      types: ["top", "bottom", "dress", "shoes"], subtypes: { top: ["cardigan", "sweater", "button-down", "t-shirt"], bottom: ["leggings", "jeans"], dress: ["wrap"], shoes: ["boots"] },
      colors: [{ name: "navy", hex: "#1E2A5A" }, { name: "red", hex: "#D32F2F" }, { name: "white", hex: "#FFFFFF" }],
      pattern: ["solid", "striped"], sleeve_length: ["short", "long", "n/a"], neckline: ["crew", "v-neck", "n/a"], length: ["hip", "ankle", "n/a"],
      fit: ["slim", "regular", "relaxed", "n/a"], rise: ["low", "mid", "high", "n/a"], material: ["cotton", "wool"], seasons: ["spring", "summer", "fall", "winter"],
      occasions: ["work", "casual"], wear_for: ["any", "work", "off_duty", "occasion", "athletic"], size_systems: ["letter", "numeric", "other"],
      size_cuts: ["regular", "petite", "n/a"], lifecycles: ["active"], description_fields: [], review_fields: [], review_confidence: 0.7,
    } : null,
    me: "person.heather",
    persons: [{ entity_id: "person.heather", name: "Heather" }, { entity_id: "person.sam", name: "Sam" }],
    purchases: wardrobe ? {
      connected: true, provider: "gmail", stores: 3, last_check: iso(12), last_error: null, new_cards: 2,
      cleanup: { not_clothing: 31, health: 2, grouped: 10 },
      unreadable: [{ store: "Outdoor Research", date: "2026-11-15T15:00:00+00:00", sender_domain: "outdoorresearch.narvar.com", error: "HomeAssistantError" }],
      cards: [
        { id: "p1", status: "new", order_key: "o1", review_fields: { name: { value: "High-Waisted Wow Jeans", source: "email" }, brand: { value: "Old Navy", source: "email" }, size: { value: "8 Tall", label: "8", system: "numeric", cut: "tall", raw: "8 Tall", source: "email" }, color: { value: "Black", source: "email" } }, store: "Old Navy", store_key: "old_navy", order_ref: "ON-1", order_date: "2026-11-22", currency: "USD", name: `High-Waisted Wow Jeans ${XSS}`, brand: "Old Navy", color: "Black", size: "8 Tall", quantity: 1, unit_price: 44.99, product_url: "https://oldnavy.example/p", photos: ["purchase-p1-a.jpg"], photo_urls: [{ name: "purchase-p1-a.jpg", full: PIXEL, thumb: PIXEL }], garment_id: null, created: iso(60), updated: iso(60), status_changed: iso(60) },
        { id: "p3", status: "new", order_key: "o3", store: "Blauer", store_key: "blauer", uniform_supplier: true, order_ref: "B-1", order_date: "2026-11-21", currency: "USD", name: "8703 Long Sleeve Shirt", brand: "Blauer", color: "French Blue", size: "L", quantity: 1, unit_price: 64, product_url: null, photos: [], photo_urls: [], garment_id: null, created: iso(100), updated: iso(100), status_changed: iso(100) },
        { id: "p4", status: "new", order_key: "o4",
          review_fields: { name: { value: "RUMIA Dress", source: "email" }, brand: { value: "RUMIA", source: "email" }, size: { value: "L Tall", label: "L", system: "letter", cut: "tall", raw: "L Tall", source: "email" },
            color: { value: "Green", source: "email" }, material: { value: "95% cotton, 5% spandex", source: "email" }, care: { value: "Machine wash cold, hang dry", source: "email" },
            quantity: { value: 2, source: "email" }, wash_bin: { value: "b1", source: "suggested", basis: "care" }, dry_type: { value: "d1", source: "suggested", basis: "care" } },
          // v0.3.18: the structured starting values and closet suggestions.
          review_structured: {
            values: { kind: { value: "dress", source: "name" }, size: { value: { system: "letter", label: "L", length: "tall" }, source: "email" },
              colors: { value: [{ family: "green", shade: null, name: "Green" }], source: "email" },
              materials: { value: [{ name: "cotton", percent: 95 }, { name: "spandex blend", percent: 5 }], source: "email" },
              care_symbols: { value: ["w30", "line"], source: "email" } },
            options: { brand: ["RUMIA", `Old Navy ${XSS}`], size: [{ label: "M Tall", value: { system: "letter", label: "M", length: "tall" } }],
              colors: [{ family: "blue", shade: "navy" }], materials: ["cotton"], basis: "brand and kind" },
          },
          store: "Amazon", store_key: "amazon", order_ref: "113-2", order_date: "2026-11-19", currency: "USD", name: "RUMIA Dress", brand: "RUMIA", color: "Green", size: "L", cut: "Tall", quantity: 2, remaining: 2, quantity_locked: true, owner: null, suggested_owner: "person.sam", matches: [], unit_price: 39.99, product_url: null, photos: [], photo_urls: [], garment_id: null, created: iso(95), updated: iso(95), status_changed: iso(95),
          history: [{ id: "h1", order_ref: "113-1", order_date: "2026-11-18", store: "Amazon", unit_price: 39.99, currency: "USD", quantity: 1 }, { id: "h2", order_ref: "113-2", order_date: "2026-11-19", store: "Amazon", unit_price: 39.99, currency: "USD", quantity: 1 }] },
        { id: "p2", status: "new", order_key: "o1", store: "Target", store_key: "target", order_ref: "T-9", order_date: "2026-11-20", currency: "USD", name: "Short Sleeve T-Shirt with a rather long product name that wraps", brand: null, color: "White", size: "XS", quantity: 1, unit_price: 8, product_url: null, photos: [], photo_urls: [], garment_id: null, created: iso(90), updated: iso(90), status_changed: iso(90) },
      ],
      archived: [
        { id: "a1", status: "dismissed", store: "Lands' End", store_key: "lands_end", uniform_supplier: false, order_ref: "LE-1", order_date: "2026-11-10", currency: "USD", name: "Cashmere Scarf", brand: null, color: "Red", size: null, quantity: 1, unit_price: 59.95, product_url: null, photos: [], photo_urls: [], garment_id: null, created: iso(9000), updated: iso(9000), status_changed: iso(30) },
        { id: "a2", status: "archived", store: "Orvis", store_key: "orvis", uniform_supplier: false, order_ref: "O-1", order_date: "2026-09-01", currency: "USD", name: "Flannel Shirt", brand: null, color: null, size: "M", quantity: 1, unit_price: 79, product_url: null, photos: [], photo_urls: [], garment_id: null, created: iso(90000), updated: iso(90000), status_changed: iso(3000) },
      ],
      uniform_offers: [{ store_key: "blauer", store: "Blauer", count: 2 }],
    } : null,
  };
}

export const failures = [];
export const fail = (msg) => { console.error("FAIL:", msg); failures.push(msg); };

export async function setup(browser, viewport, wardrobe, opts = {}) {
  const context = await browser.newContext({ viewport, deviceScaleFactor: 1 });
  const page = await context.newPage();
  const errors = [];
  const logged = []; // the panel's own "Laundry Hub: <command> failed" logs (handled errors)
  const dialogs = [];
  page.on("dialog", (d) => { dialogs.push(d.message()); d.accept(); });
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => {
    if (m.type() !== "error") return;
    if (m.text().startsWith("Laundry Hub: ")) logged.push(m.text()); else errors.push(m.text());
  });
  await page.route("http://hub.test/**", async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === "/laundry") {
      return route.fulfill({ contentType: "text/html", body: "<!doctype html><html><head><meta name=viewport content='width=device-width,initial-scale=1'></head><body style='margin:0'></body></html>" });
    }
    if (url.pathname.startsWith("/laundry_hub_static/")) {
      const file = path.join(FRONTEND, url.pathname.replace("/laundry_hub_static/", ""));
      const type = file.endsWith(".css") ? "text/css" : "text/javascript";
      return route.fulfill({ contentType: type, body: readFileSync(file) });
    }
    return route.fulfill({ status: 404, body: "" });
  });
  await page.goto(`http://hub.test/laundry${opts.query || ""}`);
  await page.evaluate(async ({ payload, opts }) => {
    window.__calls = [];
    window.__listeners = {};
    window.__payload = payload;
    window.__failData = opts.failData || 0; // the first N data calls reject like a reconnect
    window.__slowData = 0;
    // v0.3.4: a stub clipboard ("Use link from clipboard?").
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { readText: async () => window.__clip || "" } });
    const hass = {
      themes: { darkMode: Boolean(opts.dark) },
      config: { unit_system: { temperature: "°F" } },  // v0.3.30: a US home, as in the app's demo
      callWS: async (msg) => {
        window.__calls.push(msg);
        if (msg.type === "laundry_hub/data") {
          if (window.__failData > 0) { window.__failData -= 1; throw { code: 3 }; }
          if (window.__slowData) await new Promise((r) => setTimeout(r, window.__slowData));
          return JSON.parse(JSON.stringify(window.__payload));
        }
        if (msg.type === "laundry_hub/garment/create" && msg.uid === "bad") throw { message: "Invalid tag UID bad" };
        if (msg.type === "laundry_hub/garment/create") return { ...payload.garments[0], id: "g01" };
        if (msg.type === "laundry_hub/garment/attach_tag" && msg.uid === "INUSE" && !msg.move) throw { code: "tag_in_use", message: "That tag belongs to Red sweater; move it here instead?" };
        if (msg.type === "laundry_hub/garment/attach_tag") return msg.uid ? { linked: true, garment: payload.garments[0] } : { linked: false, waiting_until: new Date(Date.now() + 120000).toISOString() };
        if (msg.type === "laundry_hub/garment/wear") return { wear: { id: "w1", at: new Date().toISOString(), source: "manual" }, garment: payload.garments.find((g) => g.id === msg.garment_id) };
        if (msg.type === "laundry_hub/garment/wear_undo") return payload.garments.find((g) => g.id === msg.garment_id);
        if (msg.type === "laundry_hub/unknown/link_candidates") return { garments: payload.garments.filter((g) => g.tagged === false) };
        // v0.3.4 smart add.
        if (msg.type === "laundry_hub/import/preview" && msg.url.includes("blocked")) throw { code: "import_needs_screenshot", message: "This store blocks automatic imports. You can add a screenshot of the page instead." };
        if (msg.type === "laundry_hub/import/preview" || msg.type === "laundry_hub/import/screenshot" || msg.type === "laundry_hub/garment/from_photos") {
          return { token: "tok1", name: "Ferrosi Pants", brand: "Outdoor Research", size: null, sizes: ["S", "M", "L"], size_needed: true,
            purchase: { store: "shop.example.com", price: 99, currency: "USD", product_url: "https://shop.example.com/products/ferrosi-pants" },
            colors: [{ name: "black", hex: "#1C1B19" }], material: ["nylon"], care: "Machine wash cold.", method: msg.type === "laundry_hub/import/preview" ? "store_data" : "ai_screenshot",
            method_label: msg.type === "laundry_hub/import/preview" ? "Read from store data" : "Read by AI from a screenshot", images: [], styling_notes: "Cuffed with a tucked tee", styled_with: ["fitted tee"],
            related_items: [{ name: "Ferrosi Hoodie", kind: "similar", url: "https://shop.example.com/products/hoodie", owned_like: null }],
            duplicates: { count: 2, text: "You have 2 black trousers", garment_ids: [] }, owner: "person.heather" };
        }
        if (msg.type === "laundry_hub/purchases/review_values") {
          const card = (payload.purchases?.cards || []).find((c) => c.id === msg.card_id);
          return { card_id: msg.card_id, owner: msg.owner ?? null, fields: (card && card.review_fields) || {} };
        }
        if (msg.type === "laundry_hub/purchases/new_garment") {
          // Like the hub: one unit of the card is matched; a used-up card leaves To review.
          const card = (payload.purchases?.cards || []).find((c) => c.id === msg.card_id);
          if (card && window.__statefulReview) {
            card.remaining = (card.remaining ?? card.quantity ?? 1) - 1;
            if (card.remaining <= 0) card.status = "matched";
          }
          return { ...payload.garments[0], id: "g01", name: card ? card.name : "New garment", care_status: msg.care === "later" ? "to_confirm" : "confirmed", care_suggestion: { wash_bin: "b1", dry_type: "d1", confidence: 0.8, source: "ai", label: "Darks · Hang rod" } };
        }
        if (msg.type === "laundry_hub/import/save") return { ...payload.garments[0], id: "g01" };
        // v0.3.7 care suggestions.
        if (msg.type === "laundry_hub/care/confirm") return { garment: payload.garments[0], rule: msg.wash_bin ? { id: "r1", text: "red cotton tops → Darks · Hang rod" } : null };
        // v0.3.8 washer settings, the washer and loads.
        if (msg.type === "laundry_hub/load/plan") return { ...(window.__planExtra || {}), wash_bin: msg.wash_bin, name: "Darks", count: 3, wash_summary: "Normal · Cold · Medium spin · Detergent standard", notes: "Inside out; wash with like colors", cycle_minutes: 60, suggested: 1,
          machine: { count: 1, garments: [{ id: "g02", name: "Red sweater", photo_url: null, suggested: false }], heat: "low", dryness: "less", label: "Low, Less dry", reason: "Low because of the Black leggings", text: "Dry in machine: 1 (Low, Less dry)" },
          take_out: { count: 2, label: "hang 1, lay flat 1", text: "Take out before drying: 2 — hang 1, lay flat 1", groups: [{ dry_type: "d1", name: "Hang rod", method: "hang", instructions: "Hang on a hanger", count: 1, garments: [{ id: "g01", name: "Navy cardigan", suggested: true }] }, { dry_type: "d2", name: "Lay flat", method: "flat", instructions: "Lay flat on a towel", count: 1, garments: [{ id: "g04", name: "Black leggings" }] }] } };
        if (msg.type === "laundry_hub/load/start") return { load: { name: "Darks", phase: "washing" } };
        if (msg.type === "laundry_hub/load/done" || msg.type === "laundry_hub/load/cancel") return { load: null };
        if (msg.type === "laundry_hub/load/pause") return { load: window.__payload.load };
        if (msg.type === "laundry_hub/load/dry_set") { const l = window.__payload.load; if (l && l.dry) l.dry.hand_done = true; return { load: l }; }
        if (msg.type === "laundry_hub/washer/devices") return window.__noWasher
          ? { devices: [], reason: "No device in Home Assistant has washer or dryer entities.", power_sensors: [] }
          : { devices: [{ id: "dev1", name: "Washer", manufacturer: "Samsung Electronics", model: "WD53", profile: "smartthings", integration: "Samsung SmartThings", roles_filled: 14, roles_total: 19, combo: true, best: true }],
              others: [{ id: "dev9", name: "Fridge", integration: "GE Home", roles_filled: 2, roles_total: 19 }, { id: "dev8", name: "Oven", integration: "GE Home", roles_filled: 1, roles_total: 19 }],
              reason: null, power_sensors: [{ entity_id: "sensor.span_circuit_7_power", name: "Circuit 7 power", likely: true }] };
        if (msg.type === "laundry_hub/garment/assign_unowned") return { updated: 1 };
        if (msg.type === "laundry_hub/washer/calibrate") return window.__payload.washer;
        if (msg.type === "laundry_hub/washer/detect") return { device: { id: "dev1", name: "Washer" }, profile_name: "Samsung SmartThings", roles: { job_state: "sensor.washer_job_state", completion_time: "sensor.washer_washer_completion_time", start: "select.washer" },
          roles_derived: [{ role: "time_remaining", from: "completion_time", label: "Time remaining", text: "Calculated from Completion time" }], roles_missing: ["Extra rinse", "Dryer heat", "Dryness level", "Dry time"], roles_text: "14 of 19 roles filled · 1 calculated · 4 not available",
          entities: [{ entity_id: "sensor.washer_washer_machine_state", name: "Machine state" }, { entity_id: "sensor.washer_job_state", name: "Job state" }, { entity_id: "select.washer_spin_level", name: "Spin level" }, { entity_id: "sensor.washer_washer_completion_time", name: "Completion time" }, { entity_id: "select.washer", name: "Washer · Start" }] };
        if (msg.type === "laundry_hub/washer/config") {
          // Like the hub: the change is saved and shows on the next load.
          const { type, ...changes } = msg;
          Object.assign(window.__payload.washer, changes, changes.device_id ? { device_name: "Washer", profile_name: "Samsung SmartThings" } : {});
          return { ...window.__payload.washer };
        }
        if (msg.type === "laundry_hub/zone/settings") return { ...payload.wash_bins[0], settings: msg.settings };
        if (msg.type === "laundry_hub/care/bulk_confirm") return { done: ["g05"], rules_learned: 0, to_confirm: [] };
        if (msg.type === "laundry_hub/garment/refresh_from_link") return { filled: ["care", "photos"], garment: payload.garments[0] };
        if (msg.type === "laundry_hub/garment/drafts") return { drafts: [] };
        return { moved: 1, updated: 1 };
      },
      fetchWithAuth: async () => ({ ok: true, json: async () => payload.garments[0] }),
      connection: {
        subscribeMessage: async (cb) => { window.__push = cb; return () => {}; },
        addEventListener: (name, fn) => { (window.__listeners[name] ||= []).push(fn); },
      },
    };
    await import("/laundry_hub_static/laundry-panel.js?v=0.2.0");
    const el = document.createElement("laundry-hub-panel");
    document.body.appendChild(el);
    el.hass = hass;
  }, { payload: data(wardrobe), opts });
  await page.waitForFunction(() => document.querySelector("laundry-hub-panel")?.shadowRoot?.querySelector("main .page-head"));
  return { context, page, errors, logged, dialogs };
}

export const sr = (page, fn, arg) => page.evaluate(([f, a]) => {
  const root = document.querySelector("laundry-hub-panel").shadowRoot;
  return new Function("root", "arg", f)(root, a);
}, [fn, arg]);
export const text = (page) => sr(page, "return root.textContent");
export const click = (page, selector) => sr(page, "const el = root.querySelector(arg); if (!el) throw new Error('missing ' + arg); el.click();", selector);
export const settle = (page) => page.waitForTimeout(80);
export async function noHScroll(page, label) {
  const [sw, w] = await page.evaluate(() => [document.scrollingElement.scrollWidth, window.innerWidth]);
  if (sw > w + 1) fail(`${label}: horizontal scroll (${sw} > ${w})`);
}
export async function shot(page, name) { await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: false }); }

