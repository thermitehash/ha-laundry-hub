// Headless check of the outfit card (v0.3.23, editor v0.3.24) against a stub `hass`.
// Run: node tests/panel/outfit-card.mjs   (needs the `playwright` npm package + Chromium)
// 390x844 (phone) and 1280x800 (wall display, full_height), light + dark.
import { readFileSync } from "node:fs";
import path from "node:path";
import { chromium, FRONTEND, SHOTS, XSS, PIXEL } from "./harness.mjs";

const failures = [];
const fail = (m) => { failures.push(m); console.error("FAIL", m); };

const OUTFITS = [
  { id: "o1", garment_ids: ["g1", "g2", "g3"], note: "Warm enough for the morning; the jacket covers the rain.", wildcard: false },
  { id: "o2", garment_ids: ["g4", "g2"], note: null, wildcard: false },
  { id: "o3", garment_ids: ["g5", "g2"], note: "Not worn in 64 days.", wildcard: true },
];
const answer = (owner, day_type, outfits) => ({
  owner, date: "2026-12-21", day_type, context: "auto", anchor: null, outfits, generated_at: "2026-12-21T12:00:00Z",
  window_label: day_type === "work" ? "7 AM – 7 PM" : "Morning – 10 PM",
  weather: { temperature_c: 6, high_c: 9, low_c: 4, rain: true, source: "forecast" },
});
const garments = {
  g1: { id: "g1", name: `Navy cardigan ${XSS}`, thumb: PIXEL }, g2: { id: "g2", name: "Grey trousers", thumb: PIXEL },
  g3: { id: "g3", name: "Rain jacket", thumb: null }, g4: { id: "g4", name: "Red sweater", thumb: PIXEL },
  g5: { id: "g5", name: "Striped tee", thumb: PIXEL },
};
const PAYLOAD = {
  enabled: true,
  people: [
    { owner: "person.heather", allowed: true, name: "Heather", answer: answer("person.heather", "work", OUTFITS), garments },
    { owner: "person.jenna", allowed: true, name: "Jenna", answer: answer("person.jenna", "off", OUTFITS.map((o, i) => (i === 1 ? { ...o, response: "wear" } : o))), garments },
    { owner: "person.guest", allowed: false },
  ],
};

const browser = await chromium.launch();
for (const [vw, vh, tag, full] of [[390, 844, "phone", false], [1280, 800, "wide", true]]) {
  for (const dark of [false, true]) {
    const name = `outfit-card-${tag}-${dark ? "dark" : "light"}`;
    const context = await browser.newContext({ viewport: { width: vw, height: vh }, deviceScaleFactor: 1 });
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(String(e)));
    page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
    await page.setContent(`<!doctype html><html><head><meta name=viewport content="width=device-width,initial-scale=1"></head>
      <body style="margin:0;padding:16px;box-sizing:border-box;height:100vh;background:${dark ? "#111" : "#f6f5f2"};--primary-text-color:${dark ? "#e8e6e3" : "#1c1b19"};--secondary-text-color:${dark ? "#a9a59e" : "#5c5953"};--card-background-color:${dark ? "#1c1c1c" : "#fff"};--divider-color:${dark ? "#2e2e2e" : "#e6e3de"}"></body></html>`);
    await page.addScriptTag({ content: readFileSync(path.join(FRONTEND, "laundry-outfit-card.js"), "utf8") });
    await page.evaluate(({ payload, dark, full }) => {
      window.__calls = [];
      const hass = {
        themes: { darkMode: dark }, config: { unit_system: { temperature: "°F" } }, states: {},
        connection: {
          sendMessagePromise: async (msg) => {
            window.__calls.push(msg);
            if (msg.type === "laundry_hub/outfit_card") return JSON.parse(JSON.stringify(payload));
            if (msg.type === "laundry_hub/outfit_card/respond") {
              const p = payload.people.find((x) => x.owner === msg.owner);
              for (const o of p.answer.outfits) if (msg.response === "wear" && o.response === "wear") delete o.response;
              const o = p.answer.outfits.find((x) => x.id === msg.outfit_id);
              o.response = msg.response;
              return { outfit: o };
            }
            throw { code: "unknown_command" };
          },
        },
      };
      const card = document.createElement("laundry-outfit-card");
      card.setConfig({ people: ["person.heather", "person.jenna", "person.guest"], full_height: full });
      if (full) card.style.height = "100%";
      document.body.appendChild(card);
      card.hass = hass;
      window.card = card;
    }, { payload: PAYLOAD, dark, full });
    await page.waitForTimeout(150);
    const text = () => page.evaluate(() => window.card.shadowRoot.textContent.replace(/\s+/g, " "));
    const click = (sel) => page.evaluate((s) => window.card.shadowRoot.querySelector(s).click(), sel);
    let t = await text();
    for (const s of ["Heather", "Work day", "39–48°F", "Rain likely", "7 AM – 7 PM", "Navy cardigan", "Grey trousers + Rain jacket", "Wear this", "Skip", "Another idea", "1 of 3", "Jenna", "Day off", "Chosen for today", "2 of 3", "Not shared with this screen: guest"]) {
      if (!t.includes(s)) fail(`${name}: missing "${s}"`);
    }
    if (await page.evaluate(() => window.__xss)) fail(`${name}: XSS executed`);
    if (await page.evaluate(() => !!window.card.shadowRoot.querySelector("img[src=x]"))) fail(`${name}: unescaped HTML`);
    if (await page.evaluate(() => !window.card.shadowRoot.querySelector(".ini"))) fail(`${name}: no initials for a garment without a photo`);
    const hscroll = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
    if (hscroll) fail(`${name}: horizontal scroll`);
    const small = await page.evaluate(() => [...window.card.shadowRoot.querySelectorAll("button")].filter((b) => b.getBoundingClientRect().height < 44).length);
    if (small) fail(`${name}: ${small} buttons under 44 px`);
    await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: !full });

    if (!dark) {
      // Another idea, then Skip moves on, Wear this marks chosen, Change browses again.
      await click('[data-act="next"][data-owner="person.heather"]'); await page.waitForTimeout(50);
      if (!(await text()).includes("Red sweater + Grey trousers")) fail(`${name}: Another idea`);
      await click('[data-act="skip"][data-owner="person.heather"]'); await page.waitForTimeout(100);
      t = await text();
      if (!t.includes("Striped tee") || !t.includes("3 of 3")) fail(`${name}: skip did not move on`);
      await click('[data-act="wear"][data-owner="person.heather"]'); await page.waitForTimeout(100);
      t = await text();
      if ((t.match(/Chosen for today/g) || []).length !== 2) fail(`${name}: wear not shown as chosen`);
      await click('[data-act="change"][data-owner="person.heather"]'); await page.waitForTimeout(50);
      if ((await text()).match(/Chosen for today/g)?.length !== 1) fail(`${name}: change did not reopen`);
      const sent = await page.evaluate(() => window.__calls.filter((c) => c.type.endsWith("respond")).map((c) => `${c.outfit_id}:${c.response}`));
      if (sent.join(",") !== "o2:skip,o3:wear") fail(`${name}: sent ${sent}`);
    }
    // v0.3.26: what someone is wearing replaces the ideas; "Show ideas" is a look, not a change.
    await page.evaluate((payload) => {
      const [h, j] = payload.people;
      h.wearing = { garment_ids: ["g5", "g2", "g3", "g1"], set_at: "2026-12-21T13:00:00Z" }; h.can_pick = true;
      j.can_pick = false;
      window.card._view = {}; window.card._hass.connection.sendMessagePromise = async (m) => { window.__calls.push(m); return JSON.parse(JSON.stringify(payload)); };
      window.__paths = []; window.addEventListener("location-changed", () => window.__paths.push("changed")); window.history.pushState = (_s, _t, url) => window.__paths.push(url);
      return window.card._load();
    }, JSON.parse(JSON.stringify(PAYLOAD)));
    await page.waitForTimeout(50);
    const col = (n) => page.evaluate((i) => window.card.shadowRoot.querySelectorAll(".col")[i].textContent.replace(/\s+/g, " "), n);
    t = await col(0);
    if (!t.includes("Wearing today") || !t.includes("Striped tee + Grey trousers + Rain jacket") || t.includes("Wear this")) fail(`${name}: wearing not shown: ${t}`);
    if ((await col(1)).includes("Wearing")) fail(`${name}: no pick button for a screen login`);
    if (await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)) fail(`${name}: wearing: horizontal scroll`);
    await page.screenshot({ path: path.join(SHOTS, `${name.replace("outfit-card", "outfit-card-wearing")}.png`), fullPage: !full });
    await click('[data-act="ideas"][data-owner="person.heather"]'); await page.waitForTimeout(30);
    t = await col(0);
    if (!t.includes("Wear this") || !t.includes("Back to what's on")) fail(`${name}: show ideas`);
    await click('[data-act="worn"][data-owner="person.heather"]'); await page.waitForTimeout(30);
    if (!(await col(0)).includes("Wearing today")) fail(`${name}: back to what's on`);
    await click('[data-act="pick"][data-owner="person.heather"]');
    const paths = await page.evaluate(() => window.__paths.join());
    if (paths !== "/laundry?page=wearing&person=person.heather,changed") fail(`${name}: pick opens Laundry Hub: ${paths}`);
    if (errors.length) fail(`${name}: console errors ${errors.join(" | ")}`);
    await context.close();
  }
}
// A login without access gets a clear message, not a blank card.
{
  const page = await browser.newPage();
  await page.setContent("<body></body>");
  await page.addScriptTag({ content: readFileSync(path.join(FRONTEND, "laundry-outfit-card.js"), "utf8") });
  const t = await page.evaluate(async () => {
    const card = document.createElement("laundry-outfit-card");
    card.setConfig({ people: ["person.heather"] });
    document.body.appendChild(card);
    card.hass = { themes: {}, connection: { sendMessagePromise: async () => { throw { code: "unauthorized" }; } } };
    await new Promise((r) => setTimeout(r, 50));
    let bad = "";
    try { document.createElement("laundry-outfit-card").setConfig({}); } catch (e) { bad = String(e.message); }
    return card.shadowRoot.textContent + " | " + bad;
  });
  if (!t.includes("Screen login") || !t.includes("Add people")) fail(`no-access message: ${t}`);
}
// v0.3.24: an admin's browser showing the saved card saves the share once; the
// editor preview and the screen itself never do.
{
  const page = await browser.newPage();
  await page.setContent("<body></body>");
  await page.addScriptTag({ content: readFileSync(path.join(FRONTEND, "laundry-outfit-card.js"), "utf8") });
  const r = await page.evaluate(async () => {
    const calls = [];
    const hass = (admin, failSet) => ({
      themes: {}, user: { is_admin: admin },
      connection: { sendMessagePromise: async (m) => {
        calls.push({ ...m, admin });
        if (m.type === "laundry_hub/outfit_displays/set" && failSet) throw { code: "outfit_display_user", message: "Pick a screen login that isn't an administrator" };
        return { enabled: true, people: [] };
      } },
    });
    const make = (cfg, h, preview) => {
      const c = document.createElement("laundry-outfit-card");
      if (preview) c.preview = true;
      c.setConfig(cfg);
      document.body.appendChild(c);
      c.hass = h;
      return c;
    };
    const cfg = { people: ["person.heather", "person.jenna"], display_user: "u1" };
    make(cfg, hass(true), true); // editor preview
    make(cfg, hass(false)); // the screen itself
    make(cfg, hass(true)); // admin, saved card
    make(cfg, hass(true)); // same card again on the page
    await new Promise((res) => setTimeout(res, 50));
    const sets = calls.filter((c) => c.type.endsWith("outfit_displays/set"));
    const bad = make({ people: ["person.x"], display_user: "admin1" }, hass(true, true));
    await new Promise((res) => setTimeout(res, 50));
    return { sets, err: bad.shadowRoot.textContent };
  });
  if (r.sets.length !== 1 || !r.sets[0].admin || r.sets[0].user_id !== "u1" || r.sets[0].people.join(",") !== "person.heather,person.jenna") fail(`share sync: ${JSON.stringify(r.sets)}`);
  if (!r.err.includes("isn't an administrator")) fail(`share error not shown: ${r.err}`);
}
// v0.3.24: the visual editor (HA's ha-form is stubbed: it records what it's given).
{
  const page = await browser.newPage();
  await page.setContent("<body></body>");
  await page.addScriptTag({ content: `customElements.define("ha-form", class extends HTMLElement {});` });
  await page.addScriptTag({ content: readFileSync(path.join(FRONTEND, "laundry-outfit-card.js"), "utf8") });
  const r = await page.evaluate(async () => {
    const out = {};
    const users = [{ id: "u1", name: "Master Bath Display", people: [] }, { id: "u2", name: `Kitchen <img src=x onerror="window.__xss=1">`, people: [] }];
    const hass = (admin) => ({ user: { is_admin: admin }, connection: { sendMessagePromise: async (m) => {
      if (m.type !== "laundry_hub/outfit_displays") throw { code: "unknown_command" };
      if (!admin) throw { code: "unauthorized" };
      return { users };
    } } });
    const ed = window.customElements.get("laundry-outfit-card").getConfigElement();
    document.body.appendChild(ed);
    ed.setConfig({ type: "custom:laundry-outfit-card", people: ["person.heather"] });
    const events = [];
    ed.addEventListener("config-changed", (e) => events.push(e.detail.config));
    ed.hass = hass(true);
    await new Promise((res) => setTimeout(res, 30));
    const form = ed.shadowRoot.querySelector("ha-form");
    out.names = form.schema.map((s) => s.name);
    out.options = form.schema.find((s) => s.name === "display_user").selector.select.options.map((o) => o.label);
    out.people = form.schema[0].selector;
    out.label = form.computeLabel({ name: "display_user" });
    out.help = form.computeHelper({ name: "display_user" });
    out.data = form.data;
    form.dispatchEvent(new CustomEvent("value-changed", { detail: { value: { ...form.data, people: ["person.heather", "person.jenna"], display_user: "u1" } } }));
    form.dispatchEvent(new CustomEvent("value-changed", { detail: { value: { ...form.data, display_user: "", full_height: true } } }));
    out.events = events;
    const ed2 = document.createElement("laundry-outfit-card-editor");
    document.body.appendChild(ed2);
    ed2.setConfig({ people: ["person.heather"] });
    ed2.hass = hass(false);
    await new Promise((res) => setTimeout(res, 30));
    out.memberNames = ed2.shadowRoot.querySelector("ha-form").schema.map((s) => s.name);
    out.memberNote = ed2.shadowRoot.querySelector(".note").textContent;
    out.xss = !!window.__xss;
    return out;
  });
  if (r.names.join() !== "people,display_user,full_height") fail(`editor fields: ${r.names}`);
  if (JSON.stringify(r.people) !== JSON.stringify({ entity: { domain: "person", multiple: true } })) fail(`people selector: ${JSON.stringify(r.people)}`);
  if (!r.options[0].startsWith("None") || r.options[1] !== "Master Bath Display") fail(`screen options: ${r.options}`);
  if (r.label !== "Screen login" || !r.help.includes("Only admins")) fail(`labels: ${r.label} / ${r.help}`);
  if (r.data.display_user !== "" || r.data.people.join() !== "person.heather") fail(`editor data: ${JSON.stringify(r.data)}`);
  const [a, b] = r.events;
  if (!a || a.display_user !== "u1" || a.people.join() !== "person.heather,person.jenna" || a.type !== "custom:laundry-outfit-card") fail(`config-changed 1: ${JSON.stringify(a)}`);
  if (!b || "display_user" in b || b.full_height !== true) fail(`config-changed 2: ${JSON.stringify(b)}`);
  if (r.memberNames.join() !== "people,full_height" || !r.memberNote.includes("Only an admin")) fail(`non-admin editor: ${r.memberNames} / ${r.memberNote}`);
  if (r.xss) fail("editor: XSS executed");
}
await browser.close();
if (failures.length) { console.error(`${failures.length} failure(s)`); process.exit(1); }
console.log("outfit card: all checks passed");
