// Panel ↔ iOS parity check (v0.3.3): the narrow layout at 390×844, light and dark.
// Saves docs/screenshots/panel-mobile/<iOS screenshot name>.png and checks that the
// tab bar and the raised Scan button sit in exactly the same place on every view.
// Run: node tests/panel/parity.mjs   (CI: the "panel" job). See docs/parity.md.
import { mkdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { chromium, here, failures, fail, setup, sr, click, settle, noHScroll } from "./harness.mjs";

const OUT = path.join(here, "../../docs/screenshots/panel-mobile");
mkdirSync(OUT, { recursive: true });

async function snap(page, name) {
  const file = path.join(OUT, `${name}.png`);
  await page.screenshot({ path: file, fullPage: false });
  // v0.3.14: every screenshot is exactly 390×844 (the PNG header's size).
  const png = readFileSync(file);
  const [w, h] = [png.readUInt32BE(16), png.readUInt32BE(20)];
  if (w !== 390 || h !== 844) fail(`${name}: screenshot is ${w}×${h}, not 390×844`);
}

async function bar(page) {
  return sr(page, `const r = (s) => { const e = root.querySelector(s); if (!e) return null; const b = e.getBoundingClientRect();
    return [Math.round(b.x), Math.round(b.y), Math.round(b.width), Math.round(b.height), getComputedStyle(e).display]; };
    return JSON.stringify({ bar: r('.tabbar'), scan: r('.scan-fab') });`);
}

async function push(page, fn) {
  await page.evaluate(fn);
  await page.evaluate(() => window.__push({ changed: true }));
  await page.waitForTimeout(350);
}

const browser = await chromium.launch();
for (const theme of ["light", "dark"]) {
  const { context, page, errors } = await setup(browser, { width: 390, height: 844 }, true, { dark: theme === "dark" });
  const positions = {};
  // Plain names for the screenshots (the smoke data carries XSS probes).
  await push(page, () => {
    const clean = (v) => String(v).replace(/\s*<img[^>]*>/g, "").replace(/<[^>]*>/g, "").trim();
    for (const g of window.__payload.garments) g.name = clean(g.name);
    for (const c of window.__payload.purchases?.cards || []) c.name = clean(c.name);
    for (const z of [...(window.__payload.wash_bins || []), ...(window.__payload.dry_types || [])]) z.name = clean(z.name);
  });
  const view = async (name, label) => {
    positions[label] = await bar(page);
    await noHScroll(page, `${theme} ${label}`);
    await snap(page, name);
  };
  const tab = async (id) => { await click(page, `[data-act="tab"][data-tab="${id}"]`); await settle(page); };

  // Home with purchases (12), then without (1).
  await view(`12-home-purchases-${theme}`, "home-purchases");
  await push(page, () => { window.__saved = window.__payload.purchases.cards; window.__payload.purchases.cards = []; });
  await view(`1-home-${theme}`, "home");
  await push(page, () => { window.__payload.purchases.cards = window.__saved; });
  await tab("closet"); await view(`2-closet-${theme}`, "closet");
  await tab("add"); await view(`3-add-${theme}`, "add");
  await tab("settings"); await view(`4-settings-${theme}`, "settings");
  await tab("closet");
  await click(page, '.gcard[data-id="g01"]'); await settle(page);
  await view(`5-detail-${theme}`, "detail");
  await click(page, '[data-act="closeGarment"]'); await settle(page);
  await click(page, '[data-act="togglePurchases"]'); await settle(page);
  await view(`13-purchases-inbox-${theme}`, "purchases");
  await click(page, '[data-act="reviewStart"]'); await settle(page);
  await view(`15-purchases-review-${theme}`, "review");
  await click(page, '[data-act="reviewDone"]'); await settle(page);
  // v0.3.16: one card's review: whose is it, size and care, then add it.
  await click(page, '[data-act="reviewOne"][data-card="p4"].btn'); await settle(page);
  await view(`39-review-owner-${theme}`, "review-owner");
  await click(page, '[data-act="reviewStep"][data-step="details"]'); await settle(page);
  await view(`42-review-details-${theme}`, "review-details");
  // v0.3.18: the color, material and Fit & shape pickers.
  await sr(page, "root.querySelector('[data-section=rv-color]').scrollIntoView()");
  await view(`43-review-color-${theme}`, "review-color");
  await sr(page, "root.querySelector('[data-section=rv-material]').scrollIntoView()");
  await view(`44-review-material-${theme}`, "review-material");
  await sr(page, "const d = root.querySelector('[data-section=rv-shape]'); d.open = true; d.scrollIntoView()");
  await view(`45-review-fit-${theme}`, "review-fit");
  await sr(page, "window.scrollTo(0, 0)");
  await sr(page, "root.querySelector('[data-section=review-details] button.primary').click();"); await settle(page);
  await view(`40-review-care-${theme}`, "review-care");
  await sr(page, "root.querySelector('[data-section=review-care] button.primary').click();"); await settle(page);
  await view(`41-review-finish-${theme}`, "review-finish");
  await click(page, '[data-act="reviewDone"]'); await settle(page);
  await click(page, '[data-act="togglePurchases"]'); await settle(page);
  await click(page, '[data-act="tagFilter"][data-value="untagged"]'); await settle(page);
  await view(`19-closet-no-tag-${theme}`, "closet-no-tag");
  await click(page, '[data-act="tagFilter"][data-value="untagged"]'); await settle(page);
  await click(page, '.gcard[data-id="g06"]'); await settle(page);
  // v0.3.27: only the owner's closet; once it's there, it isn't offered.
  await view(`67-owner-closet-${theme}`, "owner-closet");
  await push(page, () => { window.__payload.garments.find((g) => g.id === "g06").location = "closet_1"; });
  await view(`68-in-owner-closet-${theme}`, "in-owner-closet");
  await push(page, () => { window.__payload.garments.find((g) => g.id === "g06").location = null; });
  await sr(page, "root.querySelector('[data-section=tag]').scrollIntoView()");
  await view(`21-untagged-tags-${theme}`, "untagged-tags");
  // Attach countdown and the Move tag picker.
  await push(page, () => { window.__payload.link = { garment_id: "g06", replace: false, expires: new Date(Date.now() + 110000).toISOString(), by: "Heather" }; });
  await sr(page, "root.querySelector('[data-section=tag]').scrollIntoView()");
  await view(`27-attach-countdown-${theme}`, "attach");
  await push(page, () => { window.__payload.link = null; });
  await click(page, '[data-act="openSheet"][data-kind="moveTag"][data-field="g06"]'); await settle(page);
  await view(`28-move-tag-picker-${theme}`, "move-tag");
  await sr(page, "root.querySelector('[data-act=closeSheet], .scrim')?.click()"); await settle(page);
  await click(page, '[data-act="closeGarment"]'); await settle(page);
  // Scan: waiting for a station tap.
  await tab("home");
  await click(page, '[data-act="startScan"]'); await settle(page);
  await view(`29-scan-${theme}`, "scan");
  await click(page, '[data-act="cancelScan"]'); await settle(page);
  // v0.3 screens: suggestions, fit question, Still want this?, Tried & returned.
  await push(page, () => {
    const p = window.__payload;
    p.suggestions = { "person.heather": { owner: "person.heather", date: "2026-11-30", day_type: "work", context: "work", weather: { temperature_c: 9, condition: "cloudy", warmth: 4, rain: false }, anchor: null,
      outfits: [{ id: "o1", garment_ids: ["g01", "g02"], source: "ai", wildcard: false, note: "Easy and warm", score: 1 }, { id: "o2", garment_ids: ["g03"], source: "local", wildcard: true, note: null, score: 0.4 }] } };
  });
  await view(`30-suggestions-${theme}`, "suggestions");
  // v0.3.28: pick what you're wearing (Standby pile first), then Home shows it.
  await push(page, () => {
    const p = window.__payload;
    const g = p.garments.find((x) => x.id === "g05");
    window.__g05 = { state: g.state, location: g.location, flow: g.flow };
    Object.assign(g, { state: "wearing", location: null, flow: "standby" });
  });
  await click(page, '[data-act="wearingPick"]'); await settle(page);
  await click(page, '[data-act="wearingToggle"][data-id="g05"]'); await settle(page);
  await click(page, '[data-act="wearingToggle"][data-id="g01"]'); await settle(page);
  await snap(page, `65-wearing-pick-${theme}`);
  await click(page, '[data-act="wearingSave"]'); await settle(page);
  await push(page, () => {
    const p = window.__payload;
    p.wearing = { "person.heather": { garment_ids: ["g01", "g05"], set_at: new Date().toISOString() } };
    // v0.3.31: both are being worn, so neither is on the Standby pile (nor in the closet).
    const g = p.garments.find((x) => x.id === "g01");
    window.__g01 = { state: g.state, location: g.location, flow: g.flow, out: g.out };
    window.__flow = p.flow;
    for (const id of ["g01", "g05"]) Object.assign(p.garments.find((x) => x.id === id), { state: "wearing", location: null, flow: "wearing", out: { since: new Date(Date.now() - 7200e3).toISOString(), pile: false, wear_logged: false } });
    p.flow = { ...p.flow, standby: 0, closet: p.flow.closet - 2, wearing: 2 };
  });
  await page.waitForTimeout(3500); // the toast
  await view(`66-wearing-home-${theme}`, "wearing");
  await click(page, '[data-act="wearingPick"]'); await settle(page);
  await snap(page, `83-wearing-now-${theme}`);
  await click(page, '[data-act="closeSheet"]'); await settle(page);
  await push(page, () => {
    window.__payload.wearing = {};
    window.__payload.flow = window.__flow;
    Object.assign(window.__payload.garments.find((x) => x.id === "g01"), window.__g01);
    Object.assign(window.__payload.garments.find((x) => x.id === "g05"), { out: null }, window.__g05);
  });
  await push(page, () => {
    const p = window.__payload;
    p.suggestions = {};
    Object.assign(p.garments.find((g) => g.id === "g02"), { fit_question: { asked_at: new Date().toISOString(), kind: "tightness", reason: "first_wear", stage: "tightness", text: "How's the fit on the Red sweater lately?", length_label: "sleeves" } });
  });
  await view(`31-fit-question-${theme}`, "fit");
  await push(page, () => {
    const p = window.__payload;
    p.garments.find((g) => g.id === "g02").fit_question = null;
    p.garments.find((g) => g.id === "g01").still_want = { asked_at: new Date().toISOString(), skips: 8, eligible_days: 130 };
  });
  await view(`32-still-want-${theme}`, "still-want");
  await push(page, () => {
    const p = window.__payload;
    p.garments.find((g) => g.id === "g01").still_want = null;
    p.tryons = { "person.heather": { count: 2, waiting_refund: 34.99, refunded: 59, overdue: 0, tried_in_store: [],
      items: [{ id: "t1", name: "Wow Jeans", store: "Old Navy", brand: "Old Navy", size: "M", price: 34.99, currency: "USD", outcome: "returning", reasons: ["too_small"], at: new Date().toISOString(), refund: null },
              { id: "t2", name: "Linen blazer", store: "J.Crew", brand: "J.Crew", size: "S", price: 59, currency: "USD", outcome: "refunded", reasons: ["quality"], at: new Date().toISOString(), refund: { amount: 59, currency: "USD" } }],
      size_notes: { "Old Navy": [{ size: "M", outcome: "returning", reasons: ["too_small"] }] } } };
  });
  await tab("closet");
  await click(page, '[data-act="toggleTryons"]'); await settle(page);
  await view(`33-tried-returned-${theme}`, "tried-returned");

  // v0.3.14 (owed from v0.3.13): Find washer, the roles form and drying set
  // by hand, with Heather's SmartThings washer linked.
  await tab("settings");
  await click(page, '[data-act="findWasher"]'); await settle(page);
  await view(`34-find-washer-${theme}`, "find-washer");
  await click(page, '[data-act="closeSheet"]'); await settle(page);
  await push(page, () => {
    window.__payload.washer = Object.assign(window.__payload.washer || {}, { mode: "device", device_id: "dev1", device_name: "Washer", profile_name: "Samsung SmartThings", combo: true,
      roles_text: "14 of 19 roles filled · 1 calculated · 4 not available",
      roles: { machine_state: "sensor.washer_washer_machine_state", job_state: "sensor.washer_job_state", completion_time: "sensor.washer_washer_completion_time", start: "select.washer" },
      role_labels: { machine_state: "Machine state", job_state: "Job / phase", completion_time: "Completion time", time_remaining: "Time remaining", extra_rinse: "Extra rinse", dry_heat: "Dryer heat", dry_level: "Dryness level", dry_time: "Dry time", start: "Start (remote start)" },
      roles_derived: [{ role: "time_remaining", from: "completion_time", label: "Time remaining", text: "Calculated from Completion time" }],
      roles_missing: ["Extra rinse", "Dryer heat", "Dryness level", "Dry time"] });
  });
  await click(page, '[data-act="detectWasher"]'); await settle(page);
  await sr(page, "root.querySelector('[data-section=washer-link]').scrollIntoView()");
  await view(`35-washer-roles-${theme}`, "washer-roles");
  await click(page, '[data-act="detectWasher"]'); await settle(page);
  await push(page, () => {
    window.__payload.load = { name: "Darks", phase: "washing", mode: "device", combo: true, wash_ends: new Date(Date.now() + 3600e3).toISOString(),
      dry: { label: "Low, Less dry", by_hand: true, hand_text: "Set drying on the washer: Low · Less dry · 60 min" }, machine: [{ id: "g02", name: "Red sweater" }], take_out: [] };
  });
  await tab("home");
  await sr(page, "root.querySelector('[data-section=dry-by-hand]')?.scrollIntoView({ block: 'center' })");
  await view(`36-dry-by-hand-${theme}`, "dry-by-hand");
  await push(page, () => { window.__payload.load = null; });

  // v0.3.15: the progress flow on Home, and the Drying view it opens.
  await push(page, () => {
    const p = window.__payload;
    p.garments.push({ ...p.garments.find((g) => g.id === "g05"), id: "g07", name: "Clean tee", state: "put_away", location: "laundry", flow: "drying", to_put_away: true });
    p.garments.push({ ...p.garments.find((g) => g.id === "g05"), id: "g09", name: "Gym shorts", state: "wearing", location: null, flow: "standby" });
    p.flow = { standby: 1, bin: 1, drying: 2, drying_put_away: 1, closet: 3, untracked: 1 };
  });
  await tab("home");
  await sr(page, "window.scrollTo(0, 0)");
  await view(`37-flow-${theme}`, "flow");
  await click(page, '.flow-step[data-step="drying"]'); await settle(page);
  await view(`38-flow-drying-${theme}`, "flow-drying");
  await click(page, '[data-act="flowBack"]'); await settle(page);

  // v0.3.29: a garment's care icons and status, the status in the ⋯ menu, and the review's pickers.
  await push(page, () => {
    const g = window.__payload.garments.find((x) => x.id === "g01");
    Object.assign(g, { name: "FeatherFree Vest", lifecycle: "stored",
      details: { colors: [{ family: "green", shade: "forest", name: "Estate Green" }], materials: [{ name: "polyester", percent: null }], shape: { hood: "none" }, care_symbols: ["w30", "gentle", "nonchlor", "tlow", "nodryclean"], v: 1 },
      structured: { kind: "outerwear", size: { system: "letter", label: "XL", length: "tall" }, colors: [{ family: "green", shade: "forest", name: "Estate Green" }], pattern: "solid",
        materials: [{ name: "polyester", percent: null }], shape: { hood: "none", warmth: "mid", sleeve_length: "sleeveless" }, care_symbols: ["w30", "gentle", "nonchlor", "tlow", "nodryclean"] } });
  });
  await tab("closet");
  await click(page, '[data-act="toggleFlag"][data-flag="archived"]'); await settle(page);
  await click(page, '.gcard[data-id="g01"]'); await settle(page);
  await view(`79-garment-care-status-${theme}`, "garment-care-status");
  await click(page, '[data-act="toggleMenu"]'); await settle(page);
  await view(`80-garment-status-menu-${theme}`, "garment-status-menu");
  await click(page, '[data-act="toggleMenu"]'); await settle(page);
  await click(page, '[data-act="editDesc"]'); await settle(page);
  await sr(page, "root.querySelector('[data-section=garment-structured]').scrollIntoView({ block: 'start' })");
  await view(`81-garment-pickers-${theme}`, "garment-pickers");
  await sr(page, "root.querySelector('[data-section=rv-shape]').scrollIntoView({ block: 'start' })");
  await view(`82-garment-shape-care-${theme}`, "garment-shape-care");

  // The tab bar and Scan button never move.
  const first = positions.home;
  const parsed = JSON.parse(first);
  if (!parsed.bar || parsed.bar[4] === "none" || !parsed.scan) fail(`${theme}: no tab bar / Scan button on Home`);
  for (const [label, pos] of Object.entries(positions)) {
    if (pos !== first) fail(`${theme}: tab bar or Scan moved on ${label}: ${pos} vs ${first}`);
  }
  if (errors.length) fail(`${theme}: console errors ${errors.join(" | ")}`);
  await context.close();
}
await browser.close();
if (failures.length) { console.error(`${failures.length} failure(s)`); process.exit(1); }
console.log("Panel parity check passed (390x844, light + dark): docs/screenshots/panel-mobile/");
