// Laundry Hub sidebar panel (v0.2): phone-first shell. No build step, no dependencies.
// Views live in sibling modules loaded with the same ?v=<version> cache buster.
// Every write goes through laundry_hub/* websocket commands (validated server-side).

const BASE = new URL(".", import.meta.url).href;
const VERSION = new URL(import.meta.url).search; // "?v=0.2.0"
const MODULES = ["lib", "home", "closet", "add", "settings", "detail", "review"];
const TABS = [
  { id: "home", label: "Home", icon: "home" },
  { id: "closet", label: "Closet", icon: "closet" },
  { id: "add", label: "Add", icon: "add" },
  { id: "settings", label: "Settings", icon: "settings" },
];
// v0.3.3: the app's tab bar, Home · Closet · [Scan] · Add · Settings. On the web,
// Scan waits for a station tap (2 minutes, with a countdown).
const SCAN_SECONDS = 120;

class LaundryHubPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.mods = null;
    this.data = null;
    this.state = {
      tab: "home",
      garment: null,
      sheet: null,
      menu: false,
      editing: null,
      filters: { q: "", owner: [], location: [], bin: [], needsPhoto: false, needsReview: false, archived: false, purchases: false, tax: {}, flow: null },
      select: { on: false, ids: new Set() },
      add: { step: 1, uid: "", manual: false, form: {}, garmentId: null, preview: null, busy: false, seenAt: null },
      toast: null,
      reconnecting: false,
      busy: {},
    };
    this._unsub = null;
    this._backoff = 1000;
    this._reloadTimer = null;
    this._loading = null; // the one in-flight laundry_hub/data call
    this._loadBackoff = 1000;
    this._loadRetry = null;
    this._loadNoticeShown = false;
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    this.toggleAttribute("dark", Boolean(hass?.themes?.darkMode));
    if (first) this._init();
  }
  get hass() { return this._hass; }
  set narrow(value) { this._narrow = value; this.toggleAttribute("narrow", Boolean(value)); }
  set panel(value) { this._panel = value; }

  async _init() {
    this.shadowRoot.innerHTML = `
      <link rel="stylesheet" href="${BASE}tokens.css${VERSION}">
      <link rel="stylesheet" href="${BASE}panel.css${VERSION}">
      <div id="root" aria-live="polite"><p style="padding:24px">Loading…</p></div>`;
    const loaded = await Promise.all(MODULES.map((name) => import(`${BASE}${name}.js${VERSION}`)));
    this.mods = Object.fromEntries(MODULES.map((name, i) => [name, loaded[i]]));
    this._readUrl();
    this._bind();
    await this._load();
    this._openAsked();
    this._subscribe();
    this._connListeners();
  }

  disconnectedCallback() {
    if (this._unsub) { this._unsub(); this._unsub = null; }
    clearTimeout(this._retryTimer);
  }

  // --- URL state (tab, garment) ------------------------------------------
  _readUrl() {
    const params = new URLSearchParams(window.location.search);
    const page = params.get("page");
    const tab = params.get("tab") || (page === "enroll" ? "add" : page === "garments" ? "closet" : page === "status" ? "home" : null);
    if (TABS.some((t) => t.id === tab)) this.state.tab = tab;
    if (tab === "closet" && params.get("view") === "purchases") this.state.filters.purchases = true;
    if (tab === "closet" && params.get("view") === "tryons") this.state.filters.tryons = true;
    if (tab === "closet" && params.get("view") === "care") this.state.filters.careConfirm = true;
    if (page === "link" && params.get("uid")) {
      // From the unknown-tag notification: link it to a garment without a tag.
      this.state.tab = "add";
      this.state.sheet = { kind: "linkTag", field: params.get("uid"), picked: [] };
    } else if (params.get("uid")) { this.state.tab = "add"; this.state.add.uid = params.get("uid"); this.state.add.step = 2; }
    // v0.3.26: from the outfit card, once the data is loaded (_openAsked).
    if (page === "wearing") this._askWearing = params.get("person") || "me";
    if (params.get("garment")) this.state.garment = params.get("garment");
  }

  _openAsked() {
    const asked = this._askWearing;
    this._askWearing = null;
    if (!asked || !this.data?.wardrobe?.enabled) return;
    const owner = asked === "me" ? this.data.me : asked;
    if (!(this.data.owners || {})[owner]) return;
    this.state.suggestOwner = owner;
    this.mods.home.openWearing(this.ctx(), owner);
  }

  _writeUrl() {
    const params = new URLSearchParams();
    if (this.state.tab !== "home") params.set("tab", this.state.tab);
    if (this.state.tab === "closet" && this.state.filters.purchases) params.set("view", "purchases");
    else if (this.state.tab === "closet" && this.state.filters.tryons) params.set("view", "tryons");
    else if (this.state.tab === "closet" && this.state.filters.careConfirm) params.set("view", "care");
    if (this.state.garment) params.set("garment", this.state.garment);
    const query = params.toString();
    const url = `${window.location.pathname}${query ? `?${query}` : ""}`;
    if (url !== `${window.location.pathname}${window.location.search}`) window.history.replaceState(null, "", url);
  }

  // --- data & live updates ----------------------------------------------------
  // One load at a time: _init, the "ready" listener and change events share
  // the in-flight call. Before the first success, "not ready / reconnecting"
  // errors keep "Loading…" and retry quietly (backoff up to 30 s); one clear
  // message appears only once the backoff is at its longest.
  _load() {
    if (this._loading) return this._loading;
    this._loading = this._loadOnce().finally(() => { this._loading = null; });
    return this._loading;
  }

  async _loadOnce() {
    const { lib } = this.mods;
    try {
      this.data = await this.hass.callWS({ type: "laundry_hub/data" });
      lib.setClosets(this.data.closets);  // v0.3.19
      this.toggleAttribute("follow-ha", Boolean(this.data.follow_ha_theme));
      clearTimeout(this._loadRetry);
      this._loadRetry = null;
      this._loadBackoff = 1000;
      this._loadNoticeShown = false;
      this.state.loadError = null;
    } catch (err) {
      console.error("Laundry Hub: laundry_hub/data failed", err);
      const quiet = !this.data && (lib.isTransient(err) || this.state.reconnecting);
      if (quiet) {
        clearTimeout(this._loadRetry);
        this._loadRetry = setTimeout(() => { this._loadRetry = null; this._load(); }, this._loadBackoff);
        if (this._loadBackoff >= 30000 && !this._loadNoticeShown) {
          this._loadNoticeShown = true;
          this.state.loadError = lib.errorText(err);
        }
        this._loadBackoff = Math.min(this._loadBackoff * 2, 30000);
      } else if (!this.data) {
        this.state.loadError = lib.errorText(err);
      } else {
        this.toast(lib.errorText(err), true);
      }
    }
    this.render();
  }

  _scheduleReload() {
    clearTimeout(this._reloadTimer);
    this._reloadTimer = setTimeout(() => this._load(), 150);
  }

  async _subscribe() {
    try {
      this._unsub = await this.hass.connection.subscribeMessage((msg) => this._onMessage(msg), { type: "laundry_hub/subscribe" });
      this._backoff = 1000;
      if (this.state.reconnecting) { this.state.reconnecting = false; this._load(); }
    } catch (_err) {
      this.state.reconnecting = true;
      this.render();
      this._retryTimer = setTimeout(() => this._subscribe(), this._backoff);
      this._backoff = Math.min(this._backoff * 2, 30000);
    }
  }

  _connListeners() {
    const conn = this.hass.connection;
    if (!conn || typeof conn.addEventListener !== "function") return;
    conn.addEventListener("disconnected", () => { this.state.reconnecting = true; this.render(); });
    conn.addEventListener("ready", () => { this.state.reconnecting = false; this._load(); });
  }

  // --- Scan (v0.3.3): wait for a station tap, like the app's iPhone scan ------------

  _scanSheet() {
    const lib = this.mods.lib;
    const left = Math.max(0, Math.ceil((this.state.scan.until - Date.now()) / 1000));
    const clock = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
    return `<div class="scrim" data-act="cancelScan"></div>
      <div class="sheet full" role="dialog" aria-modal="true" aria-label="Scan" data-section="scan">
        <div class="sheet-head"><h2>Tap a tag on any station</h2><button type="button" class="icon-btn" data-act="cancelScan" aria-label="Cancel">${lib.ICON.close}</button></div>
        <div class="scan-wait"><div class="ring"><div>${lib.ICON.tag}</div></div>
          <strong class="countdown" aria-live="off">${clock}</strong>
          <span class="hint">Waiting for a station tap. A known garment opens; a new tag starts Add.</span></div>
        <span class="hint">The web panel can't read NFC itself: use a tap station, or Scan in the iPhone app.</span>
        <button type="button" class="btn" data-act="cancelScan">Cancel</button></div>`;
  }

  startScan() {
    this.state.scan = { until: Date.now() + SCAN_SECONDS * 1000 };
    clearInterval(this._scanTimer);
    this._scanTimer = setInterval(() => {
      if (!this.state.scan) { clearInterval(this._scanTimer); return; }
      if (Date.now() >= this.state.scan.until) { this.state.scan = null; clearInterval(this._scanTimer); this.toast("No tag tapped"); }
      const clock = this.shadowRoot.querySelector(".countdown");
      if (clock && this.state.scan) {
        const left = Math.max(0, Math.ceil((this.state.scan.until - Date.now()) / 1000));
        clock.textContent = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
      } else this.render();
    }, 1000);
    this.render();
  }

  cancelScan() {
    this.state.scan = null;
    clearInterval(this._scanTimer);
    this.render();
  }

  _scanTap(tap) {
    if (!this.state.scan) return false;
    this.state.scan = null;
    clearInterval(this._scanTimer);
    if (tap.garment_id) {
      this.state.garment = tap.garment_id;
    } else if (tap.event_type === "unknown") {
      this.state.tab = "add";
      this.state.add = { ...this.state.add, step: 1 };
      this.mods.add.onTap(this.ctx(), tap);
    }
    this.render();
    return true;
  }

  _onMessage(msg) {
    if (msg.tap && this._scanTap(msg.tap)) { this._scheduleReload(); return; }
    if (msg.tap) this.mods.add.onTap(this.ctx(), msg.tap);
    if (msg.changed || msg.tap) this._scheduleReload();
  }

  // --- context passed to views ---------------------------------------------------
  ctx() {
    const data = this.data || { garments: [], wash_bins: [], dry_types: [], persons: [], unknown_tags: [] };
    const zones = [...(data.wash_bins || []), ...(data.dry_types || [])];
    const zone = (id) => zones.find((z) => z.id === id);
    return {
      lib: this.mods.lib,
      mods: this.mods,
      data,
      state: this.state,
      hass: this.hass,
      zone,
      zoneName: (id) => zone(id)?.name ?? "—",
      person: (id) => (data.persons || []).find((p) => p.entity_id === id),
      personName: (id) => (id ? (data.persons || []).find((p) => p.entity_id === id)?.name ?? id.replace("person.", "") : "No owner"),
      garment: (id) => (data.garments || []).find((g) => g.id === id),
      wardrobe: Boolean(data.wardrobe?.enabled),
      ws: (type, payload) => this.ws(type, payload),
      update: (patch) => { Object.assign(this.state, patch || {}); this.render(); },
      render: () => this.render(),
      reload: () => this._load(),
      // v0.3.16: a context with the data as it is now (after a reload).
      fresh: () => this.ctx(),
      toast: (text, error, action) => this.toast(text, error, action),
      go: (tab, extra = {}) => this.go(tab, extra),
      open: (id) => { this.state.garment = id; this.state.menu = false; this.state.editing = null; this.render(); },
      close: () => { this.state.garment = null; this.state.menu = false; this.state.editing = null; this.render(); },
      upload: (garmentId, files) => this.upload(garmentId, files),
      navigate: (path) => { window.history.pushState(null, "", path); window.dispatchEvent(new CustomEvent("location-changed")); },
    };
  }

  async ws(type, payload = {}) {
    try {
      return await this.hass.callWS({ type: `laundry_hub/${type}`, ...payload });
    } catch (err) {
      console.error(`Laundry Hub: laundry_hub/${type} failed`, err);
      this.toast(this.mods.lib.errorText(err), true);
      return null;
    }
  }

  async upload(garmentId, files) {
    const list = Array.from(files || []);
    let last = null;
    for (const original of list) {
      let file;
      try {
        file = await this.mods.lib.prepareUpload(original);
      } catch (err) {
        console.error("Laundry Hub: preparing an upload failed", err);
        this.toast(this.mods.lib.errorText(err, "Upload failed"), true);
        continue;
      }
      const form = new FormData();
      form.append("garment_id", garmentId);
      form.append("file", file, file.name || "photo.jpg");
      try {
        const resp = await this.hass.fetchWithAuth("/api/laundry_hub/photos", { method: "POST", body: form });
        const body = await resp.json();
        if (!resp.ok) { this.toast(this.mods.lib.errorText(body, "Upload failed"), true); break; }
        last = body;
      } catch (err) {
        console.error("Laundry Hub: photo upload failed", err);
        this.toast(this.mods.lib.errorText(err, "Upload failed"), true);
        break;
      }
    }
    if (last) { this.toast(list.length > 1 ? "Photos saved" : "Photo saved"); this._load(); }
    return last;
  }

  go(tab, extra = {}) {
    this.state.tab = tab;
    this.state.garment = null;
    this.state.sheet = null;
    this.state.menu = false;
    if (extra.filters) this.state.filters = { ...this.state.filters, ...extra.filters };
    if (tab === "add" && extra.reset !== false) this.mods.add.reset(this.state);
    this.render();
    window.scrollTo?.(0, 0);
  }

  // `action` adds a button to the toast ({label, run}), kept for 10 s (v0.2.8: Undo).
  toast(text, error = false, action = null) {
    this.state.toast = { text, error, action };
    this.render();
    clearTimeout(this._toastTimer);
    this._toastTimer = setTimeout(() => { this.state.toast = null; this.render(); }, action ? 10000 : error ? 7000 : 3500);
  }

  // --- rendering ---------------------------------------------------------------
  render() {
    if (!this.mods) return;
    const root = this.shadowRoot.getElementById("root");
    if (!root) return;
    const { lib } = this.mods;
    const ctx = this.ctx();
    const active = this.shadowRoot.activeElement;
    const keep = active?.dataset?.keep;
    const caret = keep && "selectionStart" in active ? active.selectionStart : null;
    const detailScroll = this.shadowRoot.querySelector(".detail")?.scrollTop ?? 0;
    const sheetScroll = this.shadowRoot.querySelector(".sheet")?.scrollTop ?? 0;

    const view = this.mods[this.state.tab] || this.mods.home;
    const toReview = this.data && ctx.wardrobe ? lib.unmatchedCards(this.data).length : 0;
    const badge = (t) => (t.id === "closet" && toReview ? `<span class="tab-badge" aria-label="${toReview} purchases to review">${toReview}</span>` : "");
    const tabButton = (t, cls) => `
      <button type="button" data-act="tab" data-tab="${t.id}" ${this.state.tab === t.id ? 'aria-current="page"' : ""}>
        ${cls === "tabbar" ? `<span class="tab-icon">${lib.ICON[t.icon]}${badge(t)}</span>` : ""}<span>${t.label}</span>${cls === "tabbar" ? "" : badge(t)}</button>`;
    const scanButton = `<button type="button" class="scan-fab" data-act="startScan" aria-label="Scan: wait for a station tap">${lib.ICON.scan}<span>Scan</span></button>`;
    const tabs = (cls) => cls === "tabbar"
      ? `${tabButton(TABS[0], cls)}${tabButton(TABS[1], cls)}<div class="scan-slot">${scanButton}</div>${tabButton(TABS[2], cls)}${tabButton(TABS[3], cls)}`
      : `${TABS.map((t) => tabButton(t, cls)).join("")}<button type="button" class="scan-top" data-act="startScan">${lib.ICON.scan}<span>Scan</span></button>`;
    const body = this.data
      ? view.render(ctx)
      : this.state.loadError
        ? `<div class="card empty" data-section="load-error"><p>${lib.esc(this.state.loadError)}</p><button type="button" class="btn" data-act="retryLoad">Try again</button></div>`
        : `<p style="padding:24px">Loading…</p>`;
    root.innerHTML = `
      <div class="app">
        <div class="topbar"><strong style="font-size:20px">Laundry Hub</strong><nav class="segmented" aria-label="Sections">${tabs("segmented")}</nav></div>
        <main>${body}</main>
        <nav class="tabbar" aria-label="Sections">${tabs("tabbar")}</nav>
        ${this.state.garment && this.data ? this.mods.detail.render(ctx) : ""}
        ${this.state.sheet && this.data ? this.mods.closet.renderSheet(ctx) : ""}
        ${this.state.scan && this.data ? this._scanSheet() : ""}
        ${this.state.toast ? `<div class="toast ${this.state.toast.error ? "error" : ""}" role="status">${lib.esc(this.state.toast.text)}${this.state.toast.action ? ` <button type="button" class="toast-action" data-act="toastAction">${lib.esc(this.state.toast.action.label)}</button>` : ""}</div>` : ""}
        ${this.state.reconnecting ? `<div class="pill-status" role="status">Reconnecting…</div>` : ""}
      </div>`;
    if (keep) {
      const el = this.shadowRoot.querySelector(`[data-keep="${keep}"]`);
      if (el) { el.focus(); if (caret !== null && el.setSelectionRange) el.setSelectionRange(caret, caret); }
    }
    const detail = this.shadowRoot.querySelector(".detail");
    if (detail) detail.scrollTop = detailScroll;
    const sheet = this.shadowRoot.querySelector(".sheet");
    if (sheet) sheet.scrollTop = sheetScroll;
    this._writeUrl();
  }

  // --- events (delegated) --------------------------------------------------------
  _handlers() {
    const merged = {};
    for (const name of ["home", "closet", "add", "settings", "detail", "review"]) Object.assign(merged, this.mods[name].actions || {});
    // v0.3.15: the tab bar leaves a flow view (it opens only from Home).
    merged.tab = (ctx, el) => { ctx.state.filters.flow = null; ctx.go(el.dataset.tab); };
    merged.startScan = () => this.startScan();
    merged.cancelScan = () => this.cancelScan();
    merged.toastAction = async () => {
      const action = this.state.toast?.action;
      clearTimeout(this._toastTimer);
      this.state.toast = null;
      this.render();
      if (action) await action.run();
    };
    merged.retryLoad = () => { this.state.loadError = null; this._loadBackoff = 1000; this.render(); this._load(); };
    merged.toastClose = (ctx) => ctx.update({ toast: null });
    return merged;
  }

  _bind() {
    const handlers = this._handlers();
    const run = async (name, el, event) => {
      const fn = handlers[name];
      if (!fn) return;
      try {
        await fn(this.ctx(), el, event);
      } catch (err) {
        console.error(`Laundry Hub: action ${name} failed`, err);
        this.toast(this.mods.lib.errorText(err), true);
      }
    };
    this.shadowRoot.addEventListener("click", (event) => {
      const el = event.target.closest("[data-act]");
      if (!el || el.disabled) return;
      if (el.tagName === "A") event.preventDefault();
      run(el.dataset.act, el, event);
    });
    this.shadowRoot.addEventListener("input", (event) => {
      const el = event.target.closest("[data-input]");
      if (el) run(el.dataset.input, el, event);
    });
    this.shadowRoot.addEventListener("change", (event) => {
      const el = event.target.closest("[data-change]");
      if (el) run(el.dataset.change, el, event);
    });
    this.shadowRoot.addEventListener("submit", (event) => {
      const form = event.target.closest("form[data-submit]");
      if (!form) return;
      event.preventDefault();
      run(form.dataset.submit, form, event);
    });
    this.shadowRoot.addEventListener("keydown", (event) => {
      if (event.key !== "Escape") return;
      if (this.state.sheet) { this.state.sheet = null; this.render(); } else if (this.state.garment) { this.ctx().close(); }
    });
  }
}

if (!customElements.get("laundry-hub-panel")) {
  customElements.define("laundry-hub-panel", LaundryHubPanel);
}
