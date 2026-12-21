// Laundry Hub outfit card (v0.3.23): today's suggested outfit for one or more
// people, one column each, with Wear this / Skip / Another idea.
//
//   type: custom:laundry-outfit-card
//   people: [person.heather_smith, person.jenna_smith]
//   full_height: true   # optional: fill a panel view
//
// Loaded on every dashboard by the integration (no resource to add). A wall
// screen's own login needs "Outfit displays" in Laundry Hub's Configure menu.

const REFRESH_MS = 2 * 60 * 1000;
const DAY_LABEL = { work: "Work day", off: "Day off", uniform: "Uniform day", away: "Away" };

const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

const STYLE = `
:host{display:block;--a:#1f6f8b;--a-on:#fff;--tint:#e2eff3;--ok:#2e7d4f;
  --t:var(--primary-text-color,#1c1b19);--m:var(--secondary-text-color,#5c5953);--d:var(--divider-color,#e6e3de);
  font-family:Inter,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;color:var(--t)}
:host([dark]){--a:#41859d;--tint:#1e3640;--ok:#6fbf8e}
.wrap{display:flex;flex-direction:column;gap:8px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:16px}
:host([full]){height:100%}:host([full]) .wrap{height:100%}:host([full]) .grid{flex:1;min-height:0}
.col{background:var(--ha-card-background,var(--card-background-color,#fff));border-radius:var(--ha-card-border-radius,16px);
  box-shadow:var(--ha-card-box-shadow,0 1px 2px rgba(0,0,0,.06));border:var(--ha-card-border-width,0) solid var(--ha-card-border-color,transparent);
  padding:20px 22px;display:flex;flex-direction:column;gap:12px;min-width:0}
.who{display:flex;align-items:baseline;gap:12px;flex-wrap:wrap}.who b{font-size:28px;line-height:1.1}.who span{color:var(--m);font-size:16px}
.wx{display:flex;gap:8px;flex-wrap:wrap}.pill{background:var(--tint);color:var(--a);border-radius:999px;padding:6px 12px;font-size:14px;font-weight:600}
.photos{display:flex;gap:12px;height:260px}
:host([full]) .photos{flex:1;min-height:160px;height:auto}
.ph{flex:1;min-width:0;border-radius:14px;position:relative;overflow:hidden;display:flex;align-items:flex-end;background:var(--tint)}
.ph img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}
.ph .ini{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;font-size:40px;font-weight:700;color:var(--a)}
.ph em{position:relative;font-style:normal;font-size:14px;font-weight:600;background:rgba(0,0,0,.55);color:#fff;margin:8px;padding:4px 8px;border-radius:8px;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:calc(100% - 16px)}
.name{font-size:20px;font-weight:600;line-height:1.3}.note{color:var(--m);font-size:16px}
.wild{font-size:12px;border:1px solid var(--d);border-radius:999px;padding:2px 8px;margin-left:6px;color:var(--m);vertical-align:middle;font-weight:500}
.btns{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
button{font:inherit;min-height:52px;padding:0 22px;border-radius:12px;font-size:17px;font-weight:600;border:1px solid var(--d);color:var(--t);background:transparent;cursor:pointer}
button.p{background:var(--a);border-color:var(--a);color:var(--a-on)}button:disabled{opacity:.5}
.chosen{display:flex;align-items:center;gap:8px;color:var(--ok);font-weight:600;font-size:17px;min-height:52px}
.dots{margin-left:auto;display:flex;gap:6px;align-items:center;color:var(--m);font-size:14px}
.dot{width:8px;height:8px;border-radius:50%;background:var(--d)}.dot.on{background:var(--a)}
.empty{color:var(--m);font-size:16px;flex:1;display:flex;align-items:center}
.err{color:var(--m);padding:16px}
.hidden{color:var(--m);font-size:14px;padding:0 4px}
`;

class LaundryOutfitCard extends HTMLElement {
  setConfig(config) {
    const people = Array.isArray(config?.people) ? config.people.filter((p) => typeof p === "string") : [];
    if (!people.length) throw new Error("Add people: a list of person entities, e.g. [person.heather_smith]");
    this._config = { ...config, people };
    this._view = {}; // owner -> { index, browsing }
    this.toggleAttribute("full", !!config.full_height);
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this._render();
    if (this._hass) this._load();
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    this.toggleAttribute("dark", !!hass?.themes?.darkMode);
    if (first && this._config) this._load();
  }

  connectedCallback() {
    this._timer = setInterval(() => this._load(), REFRESH_MS);
    this._onVisible = () => document.visibilityState === "visible" && this._load();
    document.addEventListener("visibilitychange", this._onVisible);
    if (this._hass && this._config) this._load();
  }

  disconnectedCallback() {
    clearInterval(this._timer);
    document.removeEventListener("visibilitychange", this._onVisible);
  }

  getCardSize() {
    return 7;
  }

  static getStubConfig(hass) {
    const people = Object.keys(hass?.states || {}).filter((e) => e.startsWith("person.")).slice(0, 2);
    return { people };
  }

  async _load() {
    if (!this._hass || !this._config || this._loading) return;
    this._loading = true;
    try {
      this._data = await this._hass.connection.sendMessagePromise({ type: "laundry_hub/outfit_card", people: this._config.people });
      this._error = null;
    } catch (err) {
      this._error = err?.code === "unauthorized" ? "This login can't show outfits. In Laundry Hub's Configure menu, open Outfit displays." : err?.code === "not_loaded" ? "Laundry Hub isn't set up." : "Couldn't load outfits.";
    } finally {
      this._loading = false;
    }
    this._render();
  }

  _outfits(p) {
    return p.answer?.outfits || [];
  }

  _state(p) {
    const outfits = this._outfits(p);
    const v = this._view[p.owner] || (this._view[p.owner] = { index: null, browsing: false });
    const chosen = outfits.findIndex((o) => o.response === "wear");
    if (v.index == null || v.index > outfits.length) {
      const open = outfits.findIndex((o) => o.response !== "skip");
      v.index = chosen >= 0 ? chosen : open >= 0 ? open : outfits.length; // length: none left
    }
    return { v, outfits, chosen };
  }

  async _respond(owner, outfitId, response) {
    this._busy = owner;
    this._render();
    try {
      await this._hass.connection.sendMessagePromise({ type: "laundry_hub/outfit_card/respond", owner, outfit_id: outfitId, response });
      const v = this._view[owner];
      if (response === "wear") v.browsing = false;
      else {
        const p = this._data.people.find((x) => x.owner === owner);
        const outfits = this._outfits(p);
        const o = outfits.find((x) => x.id === outfitId);
        if (o) o.response = "skip";
        const next = outfits.findIndex((x, i) => i > v.index && x.response !== "skip");
        v.index = next >= 0 ? next : outfits.findIndex((x) => x.response !== "skip");
        if (v.index < 0) v.index = outfits.length; // none left
      }
    } catch (err) {
      this._error = "Couldn't save that. Try again.";
    }
    this._busy = null;
    await this._load();
  }

  _column(p) {
    const { v, outfits, chosen } = this._state(p);
    const a = p.answer || {};
    const w = a.weather || {};
    const unit = this._hass?.config?.unit_system?.temperature === "°F" ? "F" : "C";
    const t = (c) => Math.round(unit === "F" ? (c * 9) / 5 + 32 : c);
    const pills = [];
    if (w.low_c != null && w.high_c != null && w.low_c !== w.high_c) pills.push(`${t(w.low_c)}–${t(w.high_c)}°${unit}`);
    else if (w.temperature_c != null) pills.push(`${t(w.temperature_c)}°${unit}`);
    if (w.rain) pills.push("Rain likely");
    if (a.window_label) pills.push(a.window_label);
    const head = `<div class="who"><b>${esc(p.name)}</b><span>${esc(DAY_LABEL[a.day_type] || a.day_type || "")}</span></div>
      ${pills.length ? `<div class="wx">${pills.map((x) => `<span class="pill">${esc(x)}</span>`).join("")}</div>` : ""}`;
    const o = outfits[v.index];
    if (!o) {
      const msg = outfits.length ? "No more ideas today." : "Nothing suitable is clean right now.";
      const again = outfits.length ? `<div class="btns"><button data-act="first" data-owner="${esc(p.owner)}">Start over</button></div>` : "";
      return `<div class="col">${head}<div class="empty">${msg}</div>${again}</div>`;
    }
    const items = (o.garment_ids || []).map((id) => p.garments?.[id]).filter(Boolean);
    const photos = items.map((g) => `<div class="ph">${g.thumb ? `<img src="${esc(g.thumb)}" alt="" loading="lazy">` : `<span class="ini">${esc(g.name.split(/\s+/).map((x) => x[0]).join("").slice(0, 2).toUpperCase())}</span>`}<em>${esc(g.name)}</em></div>`).join("");
    const busy = this._busy === p.owner ? "disabled" : "";
    const own = esc(p.owner);
    const showChosen = chosen === v.index && !v.browsing;
    const others = outfits.filter((x) => x.response !== "skip").length > 1;
    const btns = showChosen
      ? `<span class="chosen">✓ Chosen for today</span><button data-act="change" data-owner="${own}">Change</button>`
      : `<button class="p" data-act="wear" data-owner="${own}" data-outfit="${esc(o.id)}" ${busy}>Wear this</button>
         <button data-act="skip" data-owner="${own}" data-outfit="${esc(o.id)}" ${busy}>Skip</button>
         ${others ? `<button data-act="next" data-owner="${own}" ${busy}>Another idea</button>` : ""}`;
    const dots = outfits.length > 1 ? `<span class="dots">${outfits.map((_, i) => `<span class="dot ${i === v.index ? "on" : ""}"></span>`).join("")}${v.index + 1} of ${outfits.length}</span>` : "";
    return `<div class="col">${head}<div class="photos">${photos}</div>
      <div class="name">${esc(items.map((g) => g.name).join(" + "))}${o.wildcard ? '<span class="wild">Wildcard</span>' : ""}</div>
      ${o.note ? `<div class="note">${esc(o.note)}</div>` : ""}
      <div class="btns">${btns}${dots}</div></div>`;
  }

  _render() {
    if (!this.shadowRoot) return;
    let body;
    let foot = "";
    if (this._error && !this._data) body = `<div class="col err">${esc(this._error)}</div>`;
    else if (!this._data) body = `<div class="col err">Loading outfits…</div>`;
    else if (!this._data.enabled) body = `<div class="col err">Turn on Wardrobe in Laundry Hub to get outfit suggestions.</div>`;
    else {
      const shown = this._data.people.filter((p) => p.allowed);
      const hidden = this._data.people.filter((p) => !p.allowed).map((p) => p.owner.replace("person.", ""));
      body = shown.map((p) => this._column(p)).join("");
      if (hidden.length) foot = `<div class="hidden">Not shared with this screen: ${esc(hidden.join(", "))}. An administrator can change that in Laundry Hub → Configure → Outfit displays.</div>`;
      if (!shown.length && !hidden.length) body = `<div class="col err">No people.</div>`;
    }
    this.shadowRoot.innerHTML = `<style>${STYLE}</style><div class="wrap"><div class="grid">${body}</div>${foot}</div>`;
    this.shadowRoot.querySelectorAll("button[data-act]").forEach((b) => b.addEventListener("click", () => this._click(b.dataset)));
  }

  _click({ act, owner, outfit }) {
    const v = this._view[owner];
    const p = this._data?.people.find((x) => x.owner === owner);
    if (!v || !p) return;
    const outfits = this._outfits(p);
    if (act === "wear" || act === "skip") return this._respond(owner, outfit, act);
    if (act === "change") v.browsing = true;
    if (act === "first") v.index = 0;
    if (act === "next") {
      for (let step = 1; step <= outfits.length; step++) {
        const i = (v.index + step) % outfits.length;
        if (outfits[i].response !== "skip") { v.index = i; break; }
      }
      v.browsing = true;
    }
    this._render();
  }
}

if (!customElements.get("laundry-outfit-card")) {
  customElements.define("laundry-outfit-card", LaundryOutfitCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "laundry-outfit-card",
    name: "Laundry Hub outfit",
    description: "Today's suggested outfit for each person, with Wear this and Skip.",
  });
}
