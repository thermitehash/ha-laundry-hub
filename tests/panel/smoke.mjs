// Headless smoke test of the Laundry Hub panel (v0.2) against a stub `hass` + websocket.
// Run: node tests/panel/smoke.mjs   (needs the `playwright` npm package + Chromium)
// Screenshots: tests/panel/screenshots/*.png (uploaded as a CI artifact).
import { chromium, require, here, FRONTEND, SHOTS, XSS, now, iso, PIXEL, garment, data, failures, fail, setup, sr, text, click, settle, noHScroll, shot } from "./harness.mjs";

const browser = await chromium.launch();
for (const [vw, vh, tag] of [[390, 844, "phone"], [1280, 800, "wide"]]) {
  const { context, page, errors, dialogs } = await setup(browser, { width: vw, height: vh }, true);

  // Home
  let t = await text(page);
  for (const s of ["Laundry Hub", "Closet 1", "Darks", "Drying", "Missing (not seen in 14 days)"]) if (!t.includes(s)) fail(`${tag} home: missing "${s}"`);
  // v0.2.8: Purchases is easy to find: a Home card with the count, a Closet tab badge.
  if (!t.includes("Purchases · 4 to review")) fail(`${tag} home: purchases card count`);
  const badgeText = await sr(page, "return root.querySelector('.tabbar [data-tab=closet] .tab-badge, .segmented [data-tab=closet] .tab-badge')?.textContent || ''");
  if (badgeText !== "4") fail(`${tag}: closet tab badge ${badgeText}`);
  await click(page, '[data-act="openPurchases"]'); await settle(page);
  t = await text(page);
  if (!t.includes("Match to garment") || !t.includes("All garments")) fail(`${tag}: home card did not open Purchases`);
  if (!(await page.evaluate(() => window.location.search)).includes("view=purchases")) fail(`${tag}: purchases deep link not written`);
  await click(page, '[data-act="togglePurchases"]'); await settle(page);
  await click(page, '[data-act="tab"][data-tab="home"]'); await settle(page);
  if (await page.evaluate(() => window.__xss)) fail(`${tag}: XSS executed`);
  if (await sr(page, "return !!root.querySelector('img[src=x]')")) fail(`${tag}: unescaped HTML`);
  await noHScroll(page, `${tag} home`);
  await shot(page, `${tag}-home`);

  // Closet + filters + select mode
  await click(page, '[data-act="tab"][data-tab="closet"]'); await settle(page);
  t = await text(page);
  if (!t.includes("Navy cardigan") || !t.includes("6 garments")) fail(`${tag} closet: grid/count wrong`);
  if (!t.includes("1 need review")) fail(`${tag} closet: needs review count`);
  await noHScroll(page, `${tag} closet`);
  await shot(page, `${tag}-closet`);
  await click(page, '[data-act="openSheet"][data-kind="filters"]'); await settle(page);
  if (!(await text(page)).includes("Filters")) fail(`${tag}: filters sheet`);
  await click(page, '[data-act="toggleTax"][data-field="type"][data-value="bottom"]'); await settle(page);
  if (!(await sr(page, "return root.querySelector('[data-act=toggleTax][data-field=subtype]')?.dataset.value"))) fail(`${tag}: subtype cascade`);
  await shot(page, `${tag}-filters`);
  await click(page, '[data-act="closeSheet"].btn'); await settle(page);
  t = await text(page);
  if (!t.includes("1 garment") || t.includes("Navy cardigan")) fail(`${tag}: type filter not applied`);
  await click(page, '.chips.wrap [data-act="toggleTax"][data-value="bottom"]'); await settle(page);
  await sr(page, "const i = root.querySelector('input[data-input=search]'); i.value = 'long cardigan'; i.dispatchEvent(new Event('input', {bubbles:true}));"); await settle(page);
  t = await text(page);
  if (!t.includes("Navy cardigan") || t.includes("Red sweater")) fail(`${tag}: taxonomy search: ${await sr(page, "return [...root.querySelectorAll('.gcard .name')].map(e=>e.textContent).join(',')")}`);
  await click(page, '[data-act="clearFilters"]').catch(() => {});
  await sr(page, "const i = root.querySelector('input[data-input=search]'); i.value = ''; i.dispatchEvent(new Event('input', {bubbles:true}));"); await settle(page);
  await click(page, '[data-act="toggleSelectMode"]'); await settle(page);
  await click(page, '.gcard[data-id="g02"]'); await settle(page);
  t = await text(page);
  if (!t.includes("1 selected") || !t.includes("Move to bin") || !t.includes("Set field")) fail(`${tag}: select mode bar`);
  await noHScroll(page, `${tag} select`);
  await shot(page, `${tag}-select`);
  await click(page, '[data-act="toggleSelectMode"]'); await settle(page);

  // Purchases inbox
  await click(page, '[data-act="togglePurchases"]'); await settle(page);
  t = await text(page);
  if (!t.includes("Match to garment") || !t.includes("Not clothing") || !t.includes("Review") || !/Checked 1[2-4] min ago/.test(t)) fail(`${tag}: purchases inbox`);
  // v0.3.16: no owner control on the cards; each has its own Review.
  if (t.includes("Assign to…") || t.includes("Suggested: Sam") || t.includes("New garment from this")) fail(`${tag}: owner control still on a card`);
  if (await sr(page, "return root.querySelectorAll('.inbox [data-act=reviewOne][data-card]').length;") < 8) fail(`${tag}: Review button and tappable card per item`);
  await noHScroll(page, `${tag} purchases`);
  await shot(page, `${tag}-purchases`);
  if (!t.includes("Mark all matched garments from Blauer as uniform")) fail(`${tag}: uniform offer missing`);
  await click(page, '[data-act="markUniform"][data-store="blauer"]'); await settle(page);
  const mu = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/purchases/uniform").pop());
  if (!mu || mu.store_key !== "blauer" || mu.accept !== true) fail(`${tag}: uniform call ${JSON.stringify(mu)}`);
  await click(page, '[data-act="purchasesView"][data-view="archived"]'); await settle(page);
  t = await text(page);
  if (!t.includes("Cashmere Scarf") || !t.includes("Restore") || t.includes("Match to garment")) fail(`${tag}: archived view`);
  const order = await sr(page, "return [...root.querySelectorAll('.inbox .pcard .name')].map(e=>e.textContent).join('|')");
  if (order !== "Cashmere Scarf|Flannel Shirt") fail(`${tag}: archived order ${order}`);
  await shot(page, `${tag}-archived`);
  await click(page, '[data-act="restorePurchase"][data-card="a1"]'); await settle(page);
  const rs = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/purchases/restore").pop());
  if (!rs || rs.card_id !== "a1") fail(`${tag}: restore call`);
  await click(page, '[data-act="purchasesView"][data-view="new"]'); await settle(page);
  // v0.2.6: group card ×N, stepper, history with Split, suggestion, assign, merge, bulk assign.
  t = await text(page);
  for (const s of ["×2", "Set by you", "113-1", "Split", "Tall"]) if (!t.includes(s)) fail(`${tag}: group card missing "${s}"`);
  const call = (type) => page.evaluate((ty) => window.__calls.filter((c) => c.type === ty).pop(), type);
  await click(page, '[data-act="purchaseQty"][data-card="p4"][data-qty="3"]'); await settle(page);
  let c = await call("laundry_hub/purchases/set_quantity");
  if (!c || c.card_id !== "p4" || c.quantity !== 3) fail(`${tag}: set_quantity ${JSON.stringify(c)}`);
  await click(page, '[data-act="purchaseQtyReset"][data-card="p4"]'); await settle(page);
  c = await call("laundry_hub/purchases/set_quantity");
  if (!c || c.quantity !== null) fail(`${tag}: unlock ${JSON.stringify(c)}`);
  await click(page, '[data-act="splitPurchase"][data-card="p4"][data-line="h1"]'); await settle(page);
  c = await call("laundry_hub/purchases/split");
  if (!c || c.purchase_id !== "h1") fail(`${tag}: split ${JSON.stringify(c)}`);
  await click(page, '[data-act="openSheet"][data-kind="mergePurchase"][data-field="p4"]'); await settle(page);
  await click(page, '[data-act="mergePurchase"][data-other="p2"]'); await settle(page);
  c = await call("laundry_hub/purchases/merge");
  if (!c || c.card_id !== "p4" || c.other_id !== "p2") fail(`${tag}: merge ${JSON.stringify(c)}`);
  await click(page, '[data-act="togglePurchaseSelectMode"]'); await settle(page);
  await click(page, '[data-act="togglePurchaseSelect"][data-card="p1"]'); await settle(page);
  await click(page, '[data-act="togglePurchaseSelect"][data-card="p3"]'); await settle(page);
  await click(page, '[data-act="openSheet"][data-kind="assignPurchase"][data-field="__selected"]'); await settle(page);
  await click(page, '[data-act="assignPurchase"][data-owner=""]'); await settle(page);
  c = await call("laundry_hub/purchases/assign");
  if (!c || JSON.stringify(c.card_ids) !== '["p1","p3"]' || c.owner !== null) fail(`${tag}: bulk assign ${JSON.stringify(c)}`);
  await click(page, '[data-act="purchaseOwner"][data-owner="none"]'); await settle(page);
  await noHScroll(page, `${tag} purchase groups`);
  await shot(page, `${tag}-purchase-groups`);
  await click(page, '[data-act="purchaseOwner"][data-owner="all"]'); await settle(page);
  await click(page, '[data-act="openSheet"][data-kind="matchPurchase"][data-field="p4"]'); await settle(page);
  await click(page, '[data-act="matchUnits"][data-units="1"]'); await settle(page);
  await click(page, '[data-act="matchPurchase"][data-card="p4"]'); await settle(page);
  c = await call("laundry_hub/purchases/match");
  if (!c || c.card_id !== "p4" || c.units !== 1) fail(`${tag}: match one unit ${JSON.stringify(c)}`);
  await click(page, '[data-act="openSheet"][data-kind="matchPurchase"][data-field="p2"]'); await settle(page);
  await sr(page, "const i = root.querySelector('input[data-input=matchSearch]'); i.value = 'button'; i.dispatchEvent(new Event('input', {bubbles:true}));"); await settle(page);
  const rows = await sr(page, "return [...root.querySelectorAll('[data-act=matchPurchase]')].map(e=>e.dataset.id).join(',')");
  if (rows !== "g05") fail(`${tag}: match search (${rows})`);
  await shot(page, `${tag}-match`);
  await click(page, '[data-act="matchPurchase"][data-id="g05"]'); await settle(page);
  const m = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/purchases/match").pop());
  if (!m || m.card_id !== "p2" || m.garment_id !== "g05") fail(`${tag}: match call ${JSON.stringify(m)}`);
  await click(page, '[data-act="notClothing"][data-card="p2"]'); await settle(page);
  const nc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/purchases/dismiss").pop());
  if (!nc || nc.not_clothing !== true) fail(`${tag}: not clothing call`);
  await click(page, '[data-act="togglePurchases"]'); await settle(page);
  await click(page, '.gcard[data-id="g05"]'); await settle(page);
  if (!(await text(page)).includes("From your Target order")) fail(`${tag}: detail origin line`);
  await click(page, '[data-act="closeGarment"]'); await settle(page);

  // Detail
  await click(page, '.gcard[data-id="g01"]'); await settle(page);
  t = await text(page);
  for (const s of ["In Closet 1", "Recent taps", "Re-describe", "Old Navy", "Purchase"]) if (!t.includes(s)) fail(`${tag} detail: missing "${s}"`);
  await noHScroll(page, `${tag} detail`);
  await shot(page, `${tag}-detail`);
  await click(page, '[data-act="closeGarment"]'); await settle(page);

  // v0.2.8: a garment without a tag: badge, filter, quick actions, attach / move.
  t = await text(page);
  if (!t.includes("No tag") || !t.includes("Tagged")) fail(`${tag}: no-tag badge or filter missing`);
  await click(page, '[data-act="tagFilter"][data-value="untagged"]'); await settle(page);
  const untaggedNames = await sr(page, "return [...root.querySelectorAll('.gcard .name')].map(e=>e.textContent).join('|')");
  if (untaggedNames !== "Linen shirt") fail(`${tag}: No tag filter shows ${untaggedNames}`);
  await click(page, '[data-act="tagFilter"][data-value="untagged"]'); await settle(page);
  await click(page, '.gcard[data-id="g06"]'); await settle(page);
  t = await text(page);
  for (const s of ["To laundry", "Closet 1", "Attach tag", "Set by hand", "may be out of date"]) if (!t.includes(s)) fail(`${tag} untagged detail: missing "${s}"`);
  await noHScroll(page, `${tag} untagged detail`);
  await shot(page, `${tag}-untagged`);
  // v0.3.27: where it is at the top; only the owner's closet; a compact row.
  const quick = () => sr(page, `const card = root.querySelector('[data-section=quick-actions]'); const tiles = [...card.querySelectorAll('.act-tile')];
    return { labels: tiles.map((e) => e.textContent.trim()), rows: new Set(tiles.map((e) => Math.round(e.getBoundingClientRect().top))).size, low: Math.min(...tiles.map((e) => e.getBoundingClientRect().height)),
      cut: tiles.filter((e) => e.scrollWidth > e.clientWidth + 1).length, where: root.querySelector('[data-section=location] .status-chip').textContent, chips: root.querySelectorAll('.detail .status-chip').length,
      first: root.querySelector('[data-section=location]').getBoundingClientRect().top < root.querySelector('.detail h1').getBoundingClientRect().top, options: [...card.querySelectorAll('[data-section=put-away] .chip')].map((e) => e.textContent) };`);
  let q = await quick();
  if (q.labels.join("|") !== "Wore it|Standby pile|Closet 1|To laundry" || q.rows !== 1 || q.low < 44 || q.cut || q.chips !== 1 || !q.first) fail(`${tag}: untagged tiles ${JSON.stringify(q)}`);
  const setG06 = async (change) => { await page.evaluate((c) => { Object.assign(window.__payload.garments.find((g) => g.id === "g06"), c); window.__push({ changed: true }); }, change); await page.waitForTimeout(400); };
  await click(page, '[data-act="manualState"][data-closet="closet_1"]'); await settle(page);
  let put = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/garment/manual_state").pop());
  if (!put || put.action !== "put_away" || put.closet !== "closet_1") fail(`${tag}: put in the owner's closet ${JSON.stringify(put)}`);
  await setG06({ location: "closet_1" });
  q = await quick();
  if (q.where !== "In Closet 1" || q.labels.join("|") !== "Wore it|Standby pile|To laundry") fail(`${tag}: already in its closet ${JSON.stringify(q)}`);
  await shot(page, `${tag}-untagged-in-closet`);
  await setG06({ location: "closet_2" }); // someone else's closet is still where it is
  q = await quick();
  if (q.where !== "In Closet 2" || q.labels.join("|") !== "Wore it|Standby pile|Closet 1|To laundry") fail(`${tag}: in another closet ${JSON.stringify(q)}`);
  for (const owner of [null, "person.sam"]) { // no owner, or an owner without a closet: every closet
    await setG06({ location: null, owner });
    if (!(await quick()).labels.includes("Put away")) fail(`${tag}: Put away for ${owner}`);
    await click(page, '[data-act="togglePutAway"]'); await settle(page);
    q = await quick();
    if (q.options.length !== 3 || q.options[0] !== "Closet 1" || q.options[1] !== "Closet 2") fail(`${tag}: every closet for ${owner} ${JSON.stringify(q)}`);
    await noHScroll(page, `${tag} put away`);
    if (!owner) await shot(page, `${tag}-put-away`);
    await click(page, '[data-act="togglePutAway"]'); await settle(page);
  }
  await setG06({ owner: "person.heather" });
  await click(page, '[data-act="manualState"][data-action="to_laundry"]'); await settle(page);
  let uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/garment/manual_state").pop());
  if (!uc || uc.garment_id !== "g06" || uc.action !== "to_laundry") fail(`${tag}: manual_state ${JSON.stringify(uc)}`);
  // v0.3.20: the standby pile by hand (untagged too).
  if (!(await text(page)).includes("Standby pile")) fail(`${tag} untagged detail: no Standby pile button`);
  await click(page, '[data-act="standby"][data-garment="g06"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/garment/standby").pop());
  if (!uc || uc.garment_id !== "g06") fail(`${tag}: standby ${JSON.stringify(uc)}`);
  await click(page, '[data-act="attachTag"][data-garment="g06"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/garment/attach_tag").pop());
  if (!uc || uc.garment_id !== "g06" || uc.uid) fail(`${tag}: attach_tag start ${JSON.stringify(uc)}`);
  await page.evaluate(() => { window.__payload.link = { garment_id: "g06", replace: false, expires: new Date(Date.now() + 120000).toISOString() }; window.__push({ changed: true }); });
  await page.waitForTimeout(400);
  if (!(await text(page)).includes("Waiting for a tap")) fail(`${tag}: attach waiting state`);
  await sr(page, "root.querySelector('form[data-submit=typedTag] input[name=uid]').value = 'INUSE'; root.querySelector('form[data-submit=typedTag]').requestSubmit();");
  await page.waitForTimeout(150);
  if (!(await text(page)).includes("Move tag here")) fail(`${tag}: move offer missing`);
  await click(page, '[data-act="moveTag"][data-garment="g06"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/garment/attach_tag").pop());
  if (!uc || uc.uid !== "INUSE" || uc.move !== true) fail(`${tag}: move call ${JSON.stringify(uc)}`);
  await page.evaluate(() => { window.__payload.link = null; window.__push({ changed: true }); });
  await page.waitForTimeout(400);
  // "Move tag here": a picker of tagged garments, one confirm, no typing.
  await click(page, '[data-act="openSheet"][data-kind="moveTag"][data-field="g06"]'); await settle(page);
  if (!(await text(page)).includes("Pick the garment the tag is on now")) fail(`${tag}: move-tag picker`);
  await click(page, '[data-act="pickMoveTag"][data-id="g02"]'); await settle(page);
  if (!dialogs.some((d) => d === "Move tag from Red sweater to Linen shirt?")) fail(`${tag}: move confirm ${dialogs.join(" | ")}`);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/garment/attach_tag").pop());
  if (!uc || uc.garment_id !== "g06" || uc.uid !== "04A1B2C3D4E502" || uc.move !== true) fail(`${tag}: move from picker ${JSON.stringify(uc)}`);
  await click(page, '[data-act="closeGarment"]'); await settle(page);
  await click(page, '.gcard[data-id="g01"]'); await settle(page);
  t = await text(page);
  if (!t.includes("Replace tag") || !t.includes("Remove tag") || !t.includes("Move tag here") || t.includes("To laundry")) fail(`${tag}: tagged detail tag section`);
  // "Wore it" on a tagged garment, with Undo on the toast.
  if (!t.includes("Wore it") || !t.includes("Not worn yet")) fail(`${tag}: wore-it on tagged garment`);
  await click(page, '[data-act="woreIt"][data-garment="g01"]'); await page.waitForTimeout(200);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/garment/wear").pop());
  if (!uc || uc.garment_id !== "g01") fail(`${tag}: wear call ${JSON.stringify(uc)}`);
  if (!(await sr(page, "return root.querySelector('.toast .toast-action')?.textContent || ''")).includes("Undo")) fail(`${tag}: no Undo on the wear toast`);
  await click(page, '[data-act="toastAction"]'); await page.waitForTimeout(200);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/garment/wear_undo").pop());
  if (!uc || uc.garment_id !== "g01" || uc.wear_id !== "w1") fail(`${tag}: wear undo ${JSON.stringify(uc)}`);
  await click(page, '[data-act="closeGarment"]'); await settle(page);

  // v0.3.0: out (pile) with Back to closet / To laundry; a fit question on Home
  // (tightness, then the optional details card); Wear & fit settings.
  await page.evaluate(() => {
    const g = window.__payload.garments.find((x) => x.id === "g02");
    Object.assign(g, { state: "wearing", location: null, out: { since: new Date(Date.now() - 3600e3).toISOString(), pile: true, wear_logged: true },
      fit_question: { asked_at: new Date().toISOString(), kind: "tightness", reason: "first_wear", stage: "tightness", text: "How's the fit on the Red sweater lately?", length_label: "sleeves" },
      fit_hints: [], retire_suggested: false });
    window.__push({ changed: true });
  });
  await page.waitForTimeout(400);
  await click(page, '[data-act="tab"][data-tab="home"]'); await settle(page);
  t = await text(page);
  if (!t.includes("How's the fit on the Red sweater lately?") || !t.includes("Just right") || !t.includes("Out")) fail(`${tag}: home fit card / out tile`);
  for (const bad of ["weight", "score", "kg"]) if (t.toLowerCase().includes(`fit ${bad}`)) fail(`${tag}: fit card wording "${bad}"`);
  await shot(page, `${tag}-fit-question`);
  await click(page, '[data-act="fitAnswer"][data-field="tightness"][data-value="0"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/fit/answer").pop());
  if (!uc || uc.garment_id !== "g02" || uc.tightness !== 0) fail(`${tag}: fit answer ${JSON.stringify(uc)}`);
  await page.evaluate(() => { window.__payload.garments.find((x) => x.id === "g02").fit_question.stage = "details"; window.__push({ changed: true }); });
  await page.waitForTimeout(400);
  t = await text(page);
  if (!t.includes("Sleeves") || !t.includes("Look & feel")) fail(`${tag}: fit details card`);
  await click(page, '[data-act="fitAnswer"][data-field="look"][data-value="4"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/fit/answer").pop());
  if (!uc || uc.look !== 4) fail(`${tag}: fit look ${JSON.stringify(uc)}`);
  await click(page, '[data-act="tab"][data-tab="closet"]'); await settle(page);
  await click(page, '.gcard[data-id="g02"]'); await settle(page);
  t = await text(page);
  if (!t.includes("Out (could wear again)") || !t.includes("Back to closet") || !t.includes("To laundry")) fail(`${tag}: out garment pile actions`);
  await noHScroll(page, `${tag} out detail`);
  await click(page, '[data-act="pileAction"][data-garment="g02"][data-action="closet"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/garment/pile_action").pop());
  if (!uc || uc.action !== "closet") fail(`${tag}: pile action ${JSON.stringify(uc)}`);
  await click(page, '[data-act="closeGarment"]'); await settle(page);
  await page.evaluate(() => { const g = window.__payload.garments.find((x) => x.id === "g02"); Object.assign(g, { state: "put_away", location: "closet_1", out: null, fit_question: null }); window.__push({ changed: true }); });
  await page.waitForTimeout(400);
  await click(page, '[data-act="tab"][data-tab="settings"]'); await settle(page);
  t = await text(page);
  if (!t.includes("Wear & fit") || !t.includes("Show fit scores") || !t.includes("never sent to the AI")) fail(`${tag}: wear & fit settings`);
  await sr(page, "const f = root.querySelector('form[data-submit=saveWearFit]'); f.querySelector('input[name=fit_enabled]').checked = true; f.requestSubmit();");
  await page.waitForTimeout(200);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/owner/settings").pop());
  if (!uc || uc.fit_enabled !== true || uc.owner !== "person.heather" || uc.show_fit_scores !== false) fail(`${tag}: owner settings ${JSON.stringify(uc)}`);

  // v0.3.1: schedule + stats in Settings; Today's outfits and "Still want this?" on Home;
  // status (lifecycle) and the listing on the garment page.
  t = await text(page);
  if (!t.includes("Days & suggestions") || !t.includes("Rotation")) fail(`${tag}: schedule settings`);
  if (!t.includes("Evening ends at") || !t.includes("Choose it in Configure → Weather")) fail(`${tag}: v0.3.6 settings (evening, weather)`);
  await sr(page, "const f = root.querySelector('form[data-submit=saveSchedule]'); f.querySelector('input[name=rotation]').value = 'uniform, off, off'; f.querySelector('select[name=deliver]').value = 'before_shift'; f.querySelector('input[name=override_day]').value = '2026-12-24'; f.querySelector('select[name=override_type]').value = 'away'; f.requestSubmit();");
  await page.waitForTimeout(200);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/owner/settings").pop());
  if (!uc || !uc.schedule || uc.schedule.rotation?.pattern?.join() !== "uniform,off,off" || uc.schedule.deliver !== "before_shift" || uc.schedule.overrides?.["2026-12-24"] !== "away" || uc.schedule.shift_hours !== 12 || uc.schedule.evening !== "21:00") fail(`${tag}: schedule save ${JSON.stringify(uc)}`);
  await page.evaluate(() => {
    const p = window.__payload;
    p.weather = { entity: "weather.kdec_daynight", name: "KDEC day/night", available: true, hourly: false, twice_daily: true, daily: false, recommended: null };
    p.suggestions = { "person.heather": { owner: "person.heather", date: "2026-11-30", day_type: "uniform", context: "uniform", window_label: "Shift 07:00–07:00 from calendar", weather: { temperature_c: 4, condition: "rainy", warmth: 5, rain: true }, anchor: null,
      outfits: [{ id: "o1", garment_ids: ["g01", "g02"], source: "ai", wildcard: false, note: "Warm and dry", score: 1 }, { id: "o2", garment_ids: ["g02"], source: "local", wildcard: true, note: null, score: 0.5 }] } };
    p.stats = { "person.heather": { garments: 5, worn_90d: 3, unworn_90d: 2, worn_90d_pct: 60, unworn_ids: [], most_worn: [], best_cost_per_wear: [] } };
    p.garments.find((x) => x.id === "g01").still_want = { asked_at: new Date().toISOString(), skips: 8, eligible_days: 130 };
    window.__push({ changed: true });
  });
  await page.waitForTimeout(400);
  if (!(await text(page)).includes("Worn in the last 90 days: 60%")) fail(`${tag}: stats line`);
  await click(page, '[data-act="tab"][data-tab="home"]'); await settle(page);
  t = await text(page);
  for (const s of ["Uniform day · 39°F, rain", "Shift 07:00–07:00 from calendar", "Warm and dry", "Wildcard", "Wear this", "Still want the", "Donate", "Sell"]) if (!t.includes(s)) fail(`${tag} home today: missing "${s}"`);
  // v0.3.30: weather shows in Home Assistant's unit, ranges too.
  const weatherIn = async (unit, w) => {
    await page.evaluate(({ unit, w }) => {
      const el = document.querySelector("laundry-hub-panel");
      el.hass = { ...el.hass, config: { unit_system: { temperature: unit } } };
      Object.assign(window.__payload.suggestions["person.heather"].weather, w);
      window.__push({ changed: true });
    }, { unit, w });
    await page.waitForTimeout(400);
    return sr(page, "return root.querySelector('[data-section=today]').textContent");
  };
  const range = { high_c: 11.1, low_c: 3.9 };
  if (!(await weatherIn("°C", range)).includes("Uniform day · 4–11°C, rain")) fail(`${tag}: weather in °C`);
  if (!(await weatherIn("°F", range)).includes("Uniform day · 39–52°F, rain")) fail(`${tag}: weather in °F`);
  if (!(await weatherIn("°F", { high_c: 4, low_c: 3.9 })).includes("Uniform day · 39°F, rain")) fail(`${tag}: one temperature when high and low look the same`);
  await noHScroll(page, `${tag} home today`);
  await shot(page, `${tag}-today`);
  await click(page, '[data-act="suggestRespond"][data-outfit="o1"][data-response="skip"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/suggest/respond").pop());
  if (!uc || uc.outfit_id !== "o1" || uc.response !== "skip" || uc.owner !== "person.heather") fail(`${tag}: suggest respond ${JSON.stringify(uc)}`);
  await click(page, '[data-act="suggest"][data-context="athletic"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/suggest/get").pop());
  if (!uc || uc.context !== "athletic") fail(`${tag}: suggest get ${JSON.stringify(uc)}`);
  // v0.3.28: pick what you're wearing; Home shows it instead of the suggestions.
  await page.evaluate(() => { const g = window.__payload.garments.find((x) => x.id === "g05"); window.__g05 = { state: g.state, location: g.location, flow: g.flow }; g.state = "wearing"; g.location = null; window.__push({ changed: true }); });
  await page.waitForTimeout(300);
  await click(page, '[data-act="wearingPick"]'); await settle(page);
  const groups = await sr(page, "return [...root.querySelectorAll('.sheet [data-section^=wear-]')].map((s) => s.dataset.section + ':' + [...s.querySelectorAll('[data-id]')].map((b) => b.dataset.id).join('+')).join()");
  if (!groups.startsWith("wear-pile:g05,wear-closet:") || !groups.includes("wear-rest:") || groups.includes("g03")) fail(`${tag}: wearing groups ${groups}`); // g03 has no owner
  if (!(await sr(page, "return root.querySelector('[data-act=wearingSave]').disabled"))) fail(`${tag}: wearing save with nothing picked`);
  await click(page, '[data-act="wearingToggle"][data-id="g05"]'); await settle(page);
  await click(page, '[data-act="wearingToggle"][data-id="g01"]'); await settle(page);
  await click(page, '[data-act="wearingToggle"][data-id="g02"]'); await settle(page);
  await click(page, '[data-act="wearingToggle"][data-id="g02"]'); await settle(page);
  await sr(page, "const i = root.querySelector('.sheet input[type=search]'); i.value = 'navy card'; i.dispatchEvent(new Event('input', { bubbles: true }))"); await settle(page);
  if (await sr(page, "return root.querySelectorAll('.wear-row').length") !== 1) fail(`${tag}: wearing search`);
  await noHScroll(page, `${tag} wearing sheet`);
  await click(page, '[data-act="wearingSave"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/wearing/set").pop());
  if (!uc || uc.owner !== "person.heather" || uc.garment_ids.join() !== "g05,g01") fail(`${tag}: wearing set ${JSON.stringify(uc)}`);
  await page.evaluate(() => { window.__payload.wearing = { "person.heather": { garment_ids: ["g01", "g05"], set_at: new Date().toISOString() } }; window.__push({ changed: true }); });
  await page.waitForTimeout(300);
  const today = () => sr(page, "return root.querySelector('[data-section=today]').textContent");
  if (!(await today()).includes("Wearing today") || (await today()).includes("Wear this")) fail(`${tag}: home shows what's on`);
  await click(page, '[data-act="wearingIdeas"]'); await settle(page);
  if (!(await today()).includes("Wear this")) fail(`${tag}: show suggestions`);
  await click(page, '[data-act="wearingIdeas"]'); await settle(page);
  await click(page, '[data-act="wearingPick"]'); await settle(page);
  // v0.3.31: what's on is listed apart from the Standby pile.
  await page.evaluate(() => { window.__payload.garments.find((x) => x.id === "g05").flow = "wearing"; window.__push({ changed: true }); });
  await page.waitForTimeout(300);
  const nowOn = await sr(page, "return [...root.querySelectorAll('.sheet [data-section^=wear-]')].map((s) => s.dataset.section + ':' + [...s.querySelectorAll('[data-id]')].map((b) => b.dataset.id).join('+')).join()");
  if (!nowOn.startsWith("wear-on:g05,wear-closet:") || nowOn.includes("wear-pile")) fail(`${tag}: worn garment still on the pile: ${nowOn}`);
  if (await sr(page, "return root.querySelectorAll('.wear-row[aria-pressed=true]').length") !== 2) fail(`${tag}: change starts from what's on`);
  await click(page, '[data-act="wearingClear"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/wearing/set").pop());
  if (uc.garment_ids.length) fail(`${tag}: wearing clear`);
  await page.evaluate(() => { window.__payload.wearing = {}; Object.assign(window.__payload.garments.find((x) => x.id === "g05"), window.__g05); window.__push({ changed: true }); });
  await page.waitForTimeout(300);
  await click(page, '[data-act="stillWant"][data-choice="sell"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/garment/still_want").pop());
  if (!uc || uc.garment_id !== "g01" || uc.choice !== "sell") fail(`${tag}: still want ${JSON.stringify(uc)}`);
  await page.evaluate(() => {
    const g = window.__payload.garments.find((x) => x.id === "g01");
    Object.assign(g, { still_want: null, lifecycle: "for_sale", listing: { title: "Old Navy tee, size M", text: "Gently worn.", price: 14, currency: "USD", method: "local" } });
    window.__payload.suggestions = {};
    window.__push({ changed: true });
  });
  await page.waitForTimeout(400);
  await click(page, '[data-act="tab"][data-tab="closet"]'); await settle(page);
  await click(page, '[data-act="toggleFlag"][data-flag="archived"]');
  await settle(page);
  if (await sr(page, "return Boolean(root.querySelector('.gcard[data-id=g01]'))")) {
    await click(page, '.gcard[data-id="g01"]'); await settle(page);
    t = await text(page);
    for (const s of ["For sale", "Old Navy tee, size M", "Suggested price", "Change it from the ⋯ menu"]) if (!t.includes(s)) fail(`${tag} lifecycle: missing "${s}"`);
    // v0.3.29: status is set from the ⋯ menu, and shown beside where it is.
    if (!(await sr(page, "return root.querySelector('[data-section=lifecycle-badge]')?.textContent === 'For sale'"))) fail(`${tag}: lifecycle badge`);
    if (await sr(page, "return Boolean(root.querySelector('[data-section=lifecycle] [data-act=setLifecycle]'))")) fail(`${tag}: status chips still on the page`);
    await click(page, '[data-act="toggleMenu"]'); await settle(page);
    if (!(await sr(page, "return root.querySelector('[data-section=status-for_sale]')?.getAttribute('aria-checked') === 'true'"))) fail(`${tag}: status menu checked`);
    await shot(page, `${tag}-status-menu`);
    await click(page, '[data-act="setLifecycle"][data-value="donated"]'); await settle(page);
    if (!dialogs.some((d) => d.includes("Its tag is freed"))) fail(`${tag}: donate confirm`);
    uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/garment/lifecycle").pop());
    if (!uc || uc.lifecycle !== "donated") fail(`${tag}: lifecycle call ${JSON.stringify(uc)}`);
    await click(page, '[data-act="closeGarment"]'); await settle(page);
  } else fail(`${tag}: for-sale garment not reachable in Closet`);
  await click(page, '[data-act="toggleFlag"][data-flag="archived"]'); await settle(page);
  await page.evaluate(() => { Object.assign(window.__payload.garments.find((x) => x.id === "g01"), { lifecycle: "active", listing: null }); window.__push({ changed: true }); });
  await page.waitForTimeout(400);

  // v0.3.29 (garment_structured): Edit on the garment page opens the review's
  // pickers with what is saved; Save sends only garment/structured (+ changed
  // other fields). Care symbols show near the top.
  await page.evaluate(() => {
    const g = window.__payload.garments.find((x) => x.id === "g01");
    g.details = { colors: [{ family: "blue", shade: "navy", name: "Ink" }], care_symbols: ["w30", "tlow"], v: 1 };
    g.structured = { kind: "top", size: { system: "letter", label: "M", length: "tall" }, colors: [{ family: "blue", shade: "navy", name: "Ink" }],
      pattern: "solid", materials: [{ name: "cotton", percent: null }], shape: { sleeve_length: "short" }, care_symbols: ["w30", "tlow"] };
    window.__push({ changed: true });
  });
  await page.waitForTimeout(400);
  await click(page, '[data-act="tab"][data-tab="closet"]'); await settle(page);
  await click(page, '.gcard[data-id="g01"]'); await settle(page);
  if (!(await sr(page, "return root.querySelectorAll('[data-section=care-icons] svg').length === 2"))) fail(`${tag}: care icons near the top`);
  await click(page, '[data-act="editDesc"]'); await settle(page);
  const gpPressed = await sr(page, `return [...root.querySelectorAll('[data-section=garment-structured] [aria-pressed=true]')].map((b) => (b.dataset.value || b.dataset.family || b.dataset.code || b.dataset.shade || '') + '').join(',')`);
  for (const v of ["top", "letter", "M", "tall", "blue", "navy", "cotton", "short", "w30", "tlow", "solid"]) if (!gpPressed.split(",").includes(v)) fail(`${tag}: garment pickers open without ${v} (${gpPressed})`);
  await noHScroll(page, `${tag} garment pickers`);
  await sr(page, "root.querySelector('[data-section=garment-structured]').scrollIntoView({ block: 'start' })");
  await page.waitForTimeout(150);
  await shot(page, `${tag}-garment-pickers`);
  await sr(page, "root.querySelector('[data-section=rv-care]').scrollIntoView({ block: 'start' })");
  await page.waitForTimeout(150);
  await shot(page, `${tag}-garment-pickers-care`);
  await click(page, '[data-act="rvSize"][data-field="label"][data-value="L"]'); await settle(page);
  const descBefore = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/garment/describe_fields").length);
  await sr(page, "root.querySelector('form[data-submit=saveStructured]').requestSubmit()");
  await page.waitForTimeout(300);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/garment/structured").pop());
  if (!uc || uc.garment_id !== "g01" || uc.review.size.label !== "L" || uc.review.colors[0].shade !== "navy" || uc.review.care_symbols.join() !== "w30,tlow") fail(`${tag}: garment/structured ${JSON.stringify(uc)}`);
  if ((await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/garment/describe_fields").length)) !== descBefore) fail(`${tag}: unchanged fields sent`);
  await click(page, '[data-act="closeGarment"]'); await settle(page);

  // v0.3.2: Tried & returned (totals, reasons, size notes, in-store add), a card's
  // "Tried — returning" and "Tried before" badge, a garment's "Returned it".
  await page.evaluate(() => {
    const p = window.__payload;
    p.tryons = { "person.heather": { count: 1, waiting_refund: 34.99, refunded: 0, overdue: 1, tried_in_store: [],
      items: [{ id: "t1", owner: "person.heather", at: new Date().toISOString(), name: "Wow Jeans", store: "Old Navy", brand: "Old Navy", size: "M", price: 34.99, currency: "USD", outcome: "returning", reasons: ["too_small"], refund: null }],
      size_notes: { "Old Navy": [{ size: "M", outcome: "returning", reasons: ["too_small"], name: "Wow Jeans" }] } } };
    (p.purchases.cards || [])[0].tried_before = { tryon_id: "t1", size: "M", outcome: "returned", reasons: ["too_small"] };
    window.__push({ changed: true });
  });
  await page.waitForTimeout(400);
  await click(page, '[data-act="tab"][data-tab="closet"]'); await settle(page);
  await click(page, '[data-act="toggleTryons"]'); await settle(page);
  t = await text(page);
  for (const s of ["Tried & returned", "Wow Jeans", "Waiting for refunds", "$34.99", "1 still returning after 14 days", "Size notes", "M: returning (too small)", "Tried in a store", "Read a label"]) if (!t.includes(s)) fail(`${tag} tryons: missing "${s}"`);
  await noHScroll(page, `${tag} tryons`);
  await shot(page, `${tag}-tryons`);
  await click(page, '[data-act="tryonReason"][data-tryon="t1"][data-reason="too_short"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/tryon/update").pop());
  if (!uc || uc.tryon_id !== "t1" || uc.reasons.join() !== "too_small,too_short") fail(`${tag}: tryon reasons ${JSON.stringify(uc)}`);
  await click(page, '[data-act="tryonOutcome"][data-tryon="t1"][data-outcome="returned"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/tryon/update").pop());
  if (!uc || uc.outcome !== "returned") fail(`${tag}: tryon outcome ${JSON.stringify(uc)}`);
  await sr(page, "const f = root.querySelector('form[data-submit=instoreAdd]'); f.querySelector('input[name=store]').value = 'Madewell'; f.querySelector('input[name=name]').value = 'Perfect jean'; f.querySelector('input[name=size]').value = '27'; f.querySelector('input[name=reason][value=too_short]').checked = true; f.requestSubmit(f.querySelector('button[value=not_bought]'));");
  await page.waitForTimeout(200);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/tryon/add").pop());
  if (!uc || uc.outcome !== "not_bought" || uc.size !== "27" || uc.reasons.join() !== "too_short") fail(`${tag}: in-store add ${JSON.stringify(uc)}`);
  await click(page, '[data-act="toggleTryons"]'); await settle(page);
  await click(page, '[data-act="togglePurchases"]'); await settle(page);
  t = await text(page);
  if (!t.includes("Tried before: size M, returned (too small)") || !t.includes("Tried — returning")) fail(`${tag}: card tried-before / returning`);
  await click(page, '[data-act="triedReturning"]'); await settle(page);
  // v0.3.9: an unassigned card asks "Whose was this?", the acting person first.
  t = await text(page);
  if (!t.includes("Whose was this?") || !t.includes("You")) fail(`${tag}: tryon whose`);
  await click(page, '[data-section="tryon-who"] [data-owner="person.heather"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/tryon/from_card").pop());
  if (!uc || !uc.card_id || uc.owner !== "person.heather") fail(`${tag}: tried returning ${JSON.stringify(uc)}`);
  await click(page, '[data-act="togglePurchases"]'); await settle(page);
  await click(page, '.gcard[data-id="g01"]'); await settle(page);
  if (await sr(page, "return Boolean(root.querySelector('[data-section=lifecycle]'))")) fail(`${tag}: empty status card on an active garment`);
  await click(page, '[data-act="toggleMenu"]'); await settle(page);
  await click(page, '[data-act="returnedIt"][data-garment="g01"]'); await settle(page);
  if (!dialogs.some((d) => d.startsWith("Mark Blue tee as returned?") || d.includes("as returned?"))) fail(`${tag}: returned confirm ${dialogs.slice(-1)}`);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/garment/returned").pop());
  if (!uc || uc.garment_id !== "g01") fail(`${tag}: garment returned ${JSON.stringify(uc)}`);
  await click(page, '[data-act="closeGarment"]'); await settle(page);
  await page.evaluate(() => { window.__payload.tryons = {}; delete (window.__payload.purchases.cards || [])[0].tried_before; window.__push({ changed: true }); });
  await page.waitForTimeout(400);

  // v0.3.7: care to confirm: badge, filter chip with count, the bulk screen
  // (chips, per-row save, accept all), the garment's "right?" card, care rules.
  await page.evaluate(() => {
    const p = window.__payload;
    const sug = (bin, conf, source) => ({ wash_bin: bin, dry_type: "d1", confidence: conf, source, label: bin === "b1" ? "Darks · Hang rod" : "Lights · Hang rod", reasons: ["colour"] });
    for (const [id, bin, conf, source] of [["g05", "b2", 0.95, "rule"], ["g06", "b1", 0.5, "local"]]) {
      const g = p.garments.find((x) => x.id === id);
      g.care_status = "to_confirm"; g.care_suggestion = sug(bin, conf, source);
    }
    p.care_rules = [{ id: "r1", text: "white cotton tops → Lights · Hang rod", uses: 3 }];
    window.__push({ changed: true });
  });
  await page.waitForTimeout(400);
  await click(page, '[data-act="tab"][data-tab="closet"]'); await settle(page);
  t = await text(page);
  if (!t.includes("Confirm care") || !t.includes("Care to confirm")) fail(`${tag}: care badge / chip`);
  await click(page, '[data-act="toggleCareConfirm"]'); await settle(page);
  t = await text(page);
  for (const s of ["Care to confirm", "2 to confirm", "Accept all suggestions (1)", "Suggested: Darks · Hang rod", "95% sure", "your rule"]) if (!t.includes(s)) fail(`${tag} care screen: missing "${s}"`);
  await noHScroll(page, `${tag} care confirm`);
  await shot(page, `${tag}-care-confirm`);
  await click(page, '[data-act="carePick"][data-garment="g06"][data-field="wash_bin"][data-value="b2"]'); await settle(page);
  await click(page, '[data-act="careConfirmRow"][data-garment="g06"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/care/confirm").pop());
  if (!uc || uc.garment_id !== "g06" || uc.wash_bin !== "b2") fail(`${tag}: care row confirm ${JSON.stringify(uc)}`);
  await click(page, '[data-act="careAcceptAll"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/care/bulk_confirm").pop());
  if (!uc || uc.accept_high !== true) fail(`${tag}: accept all ${JSON.stringify(uc)}`);
  await click(page, '[data-act="toggleCareConfirm"]'); await settle(page);
  await click(page, '.gcard[data-id="g06"]'); await settle(page);
  t = await text(page);
  if (!t.includes("Darks · Hang rod — right?") || !t.includes("(suggested)") || !t.includes("Decide later")) fail(`${tag}: detail care card`);
  await click(page, '[data-act="careDetailYes"][data-garment="g06"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/care/confirm").pop());
  if (!uc || uc.garment_id !== "g06" || uc.wash_bin) fail(`${tag}: detail yes ${JSON.stringify(uc)}`);
  await click(page, '[data-act="closeGarment"]'); await settle(page);
  await click(page, '[data-act="togglePurchases"]'); await settle(page);
  // v0.3.16: the top Review: owner first (preselected to me), then size and
  // care, then Wardrobe only; it moves on to the next card.
  await click(page, '[data-act="reviewStart"]'); await settle(page);
  t = await text(page);
  if (!t.includes("Whose is it?") || !t.includes("1 of 4")) fail(`${tag}: top review owner step`);
  if (await sr(page, "return root.querySelector('[data-act=reviewOwner][aria-pressed=true]')?.dataset.owner;") !== "person.heather") fail(`${tag}: owner preselected to me`);
  await click(page, '[data-act="reviewStep"][data-step="details"]'); await settle(page);
  await sr(page, "root.querySelector('[data-section=review-details] button.primary').click();"); await settle(page);
  await sr(page, "root.querySelector('[data-section=review-care] input[name=later]').checked = true;");
  await sr(page, "root.querySelector('[data-section=review-care] button.primary').click();"); await settle(page);
  await click(page, '[data-act="reviewAdd"]:not([data-tag])'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/purchases/new_garment").pop());
  if (!uc || uc.care !== "later" || uc.owner !== "person.heather") fail(`${tag}: review decide later ${JSON.stringify(uc)}`);
  await sr(page, "root.querySelector('[data-act=reviewDone]')?.click()"); await settle(page);
  if (await page.evaluate(() => document.querySelector("laundry-hub-panel").state.filters.purchases)) { await click(page, '[data-act="togglePurchases"]'); await settle(page); }
  await click(page, '[data-act="tab"][data-tab="settings"]'); await settle(page);
  t = await text(page);
  if (!t.includes("Care rules") || !t.includes("white cotton tops → Lights · Hang rod")) fail(`${tag}: care rules in settings`);
  await click(page, '[data-act="deleteCareRule"][data-rule="r1"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/care/rule_delete").pop());
  if (!uc || uc.rule_id !== "r1") fail(`${tag}: delete care rule ${JSON.stringify(uc)}`);
  await page.evaluate(() => {
    const p = window.__payload;
    for (const g of p.garments) { g.care_status = "confirmed"; delete g.care_suggestion; }
    p.care_rules = [];
    window.__push({ changed: true });
  });
  await page.waitForTimeout(400);
  await click(page, '[data-act="tab"][data-tab="home"]'); await settle(page);

  // v0.3.8: "Wash a bin" (plan split by dry type, Start load), the load card
  // (Wash done / Load done), bin and dry-type settings, the washer set-up.
  await page.evaluate(() => {
    const p = window.__payload;
    p.wash_bins[0].settings = { cycle: "Normal", water_temperature: "cold", spin: "medium", soil: "normal", detergent: "standard", softener: "none", bubble_soak: false, extra_rinse: false, wrinkle_prevent: false, cycle_minutes: 60, notes: "Inside out" };
    p.wash_bins[0].summary = "Normal · Cold · Medium spin · Detergent standard";
    p.dry_types[0].settings = { method: "hang", cycle: "", heat: null, dryness: null, minutes: null, instructions: "Hang on a hanger" };
    p.dry_types[0].summary = "Hang on a hanger";
    p.washer = { mode: "manual", device_id: null, roles: { job_state: null, spin: null }, role_labels: { job_state: "Job / phase", spin: "Spin" }, combo: false, apply_settings: true, remote_start: false, power_entity: null, power_threshold: 5, status: {} };
    p.load = null;
    const g02 = p.garments.find((g) => g.id === "g02");
    window.__g02 = { state: g02.state, wash_bin: g02.wash_bin, lifecycle: g02.lifecycle };
    Object.assign(g02, { state: "in_wash", wash_bin: "b1", lifecycle: "active" });
    window.__push({ changed: true });
  });
  await page.waitForTimeout(400);
  await click(page, '[data-act="tab"][data-tab="home"]'); await settle(page);
  t = await text(page);
  if (!t.includes("Wash a bin")) fail(`${tag}: wash a bin card`);
  await click(page, '[data-act="washPlan"][data-bin="b1"]'); await settle(page);
  t = await text(page);
  for (const s of ["Normal · Cold · Medium spin", "Dry in machine: 1 (Low, Less dry)", "Low because of the Black leggings", "Take out before drying: 2 — hang 1, lay flat 1", "Hang rod (1): Hang on a hanger", "(suggested)"]) if (!t.includes(s)) fail(`${tag} wash plan: missing "${s}"`);
  await noHScroll(page, `${tag} wash plan`);
  await shot(page, `${tag}-wash-plan`);
  await click(page, '[data-act="loadStart"][data-bin="b1"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/load/start").pop());
  if (!uc || uc.wash_bin !== "b1") fail(`${tag}: load start ${JSON.stringify(uc)}`);
  await page.evaluate(() => {
    window.__payload.load = { name: "Darks", phase: "washing", mode: "manual", combo: true, wash_ends: new Date(Date.now() + 3600e3).toISOString(),
      dry: { label: "Low, Less dry", reason: "Low because of the Black leggings" }, machine: [{ id: "g02", name: "Red sweater" }], take_out: [{ id: "g01", name: "Navy cardigan" }], take_out_text: "Navy cardigan: hang" };
    window.__push({ changed: true });
  });
  await page.waitForTimeout(400);
  t = await text(page);
  for (const s of ["Darks · Washing", "washer-dryer", "Take out before drying: 1 — Navy cardigan: hang", "Wash done", "Load done"]) if (!t.includes(s)) fail(`${tag} load card: missing "${s}"`);
  await shot(page, `${tag}-load`);
  await click(page, '[data-act="loadDone"][data-step="wash"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/load/done").pop());
  if (!uc || uc.step !== "wash") fail(`${tag}: wash done ${JSON.stringify(uc)}`);
  await page.evaluate(() => { window.__payload.load = null; window.__push({ changed: true }); });
  await page.waitForTimeout(400);
  await click(page, '[data-act="tab"][data-tab="settings"]'); await settle(page);
  t = await text(page);
  if (!t.includes("Normal · Cold · Medium spin") || !t.includes("No washer linked")) fail(`${tag}: settings washer/bins`);
  await click(page, '[data-act="editZone"][data-zone="b1"]'); await settle(page);
  await sr(page, "const f = root.querySelector('form[data-submit=saveZone][data-zone=b1]'); f.querySelector('select[name=water_temperature]').value = 'warm'; f.querySelector('input[name=bubble_soak]').checked = true; f.requestSubmit();");
  await page.waitForTimeout(200);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/zone/settings").pop());
  if (!uc || uc.zone_id !== "b1" || uc.settings.water_temperature !== "warm" || uc.settings.bubble_soak !== true || uc.settings.cycle_minutes !== 60) fail(`${tag}: zone settings ${JSON.stringify(uc)}`);
  await click(page, '[data-act="findWasher"]'); await settle(page);
  await click(page, '[data-act="pickWasher"][data-device="dev1"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/washer/config").pop());
  if (!uc || uc.device_id !== "dev1" || uc.mode !== "device") fail(`${tag}: pick washer ${JSON.stringify(uc)}`);
  t = await text(page);
  if (t.includes("Filled from Washer")) fail(`${tag}: roles form open after linking`);
  await click(page, '[data-act="detectWasher"]'); await settle(page);
  t = await text(page);
  if (!t.includes("Filled from Washer") || !t.includes("Job / phase")) fail(`${tag}: washer roles`);
  await noHScroll(page, `${tag} washer`);
  await shot(page, `${tag}-washer`);
  await sr(page, "const f = root.querySelector('form[data-submit=saveRoles]'); f.querySelector('select[name=role_spin]').value = 'select.washer_spin_level'; f.requestSubmit();");
  await page.waitForTimeout(200);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/washer/config").pop());
  if (!uc || !uc.roles || uc.roles.spin !== "select.washer_spin_level") fail(`${tag}: save roles ${JSON.stringify(uc)}`);
  await page.evaluate(() => { const p = window.__payload; p.washer = { mode: "manual", roles: {}, role_labels: {}, status: {} }; Object.assign(p.garments.find((g) => g.id === "g02"), window.__g02); window.__push({ changed: true }); });
  await page.waitForTimeout(300);
  await click(page, '[data-act="tab"][data-tab="home"]'); await settle(page);

  // v0.3.9: the Clean (to put away) tile; the washer offline banner with the
  // settings as steps; Pause / Resume on the load card; Re-detect in Settings.
  await page.evaluate(() => {
    const p = window.__payload;
    const g05 = p.garments.find((g) => g.id === "g05");
    window.__g05 = { state: g05.state, location: g05.location };
    Object.assign(g05, { state: "put_away", location: "laundry" });
    p.washer = { mode: "manual", roles: {}, role_labels: {}, status: {}, offline_text: "Washer not connected — settings shown as instructions",
      fallback: { device_name: "Washer" }, redetect: { devices: [], power_sensors: [{ entity_id: "sensor.washer_plug_power", name: "Washer plug power" }] } };
    const g02 = p.garments.find((g) => g.id === "g02");
    window.__g02b = { state: g02.state, wash_bin: g02.wash_bin };
    Object.assign(g02, { state: "in_wash", wash_bin: "b1" });
    window.__planExtra = { instructions: ["Cycle: Normal", "Water temperature: Cold", "Spin: Medium"], offline: true };
    window.__push({ changed: true });
  });
  await page.waitForTimeout(400);
  await click(page, '[data-act="tab"][data-tab="home"]'); await settle(page);
  t = await text(page);
  if (!t.includes("Clean (to put away)")) fail(`${tag}: clean tile`);
  await click(page, '[data-act="washPlan"][data-bin="b1"]'); await settle(page);
  t = await text(page);
  for (const s of ["Washer not connected — settings shown as instructions", "Water temperature: Cold"]) if (!t.includes(s)) fail(`${tag} offline plan: missing "${s}"`);
  await shot(page, `${tag}-washer-offline`);
  await page.evaluate(() => {
    window.__payload.washer = { mode: "device", roles: {}, role_labels: {}, status: {} };
    window.__payload.load = { name: "Darks", phase: "drying", mode: "device", combo: true, ends: new Date(Date.now() + 3600e3).toISOString(), dry: { label: "Low, Less dry" },
      machine: [{ id: "g02", name: "Red sweater", suggested: true }], take_out: [], can_pause: true, can_resume: false };
    window.__push({ changed: true });
  });
  await page.waitForTimeout(400);
  t = await text(page);
  if (!t.includes("Pause washer") || !t.includes("(suggested)")) fail(`${tag}: pause button / suggested on load`);
  await click(page, '[data-act="loadPause"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/load/pause").pop());
  if (!uc || uc.resume !== false) fail(`${tag}: pause ${JSON.stringify(uc)}`);
  await page.evaluate(() => { Object.assign(window.__payload.load, { can_pause: false, can_resume: true }); window.__push({ changed: true }); });
  await page.waitForTimeout(400);
  await click(page, '[data-act="loadPause"][data-resume="1"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/load/pause").pop());
  if (!uc || uc.resume !== true) fail(`${tag}: resume ${JSON.stringify(uc)}`);
  await page.evaluate(() => {
    const p = window.__payload;
    p.load = null;
    p.washer = { mode: "manual", roles: {}, role_labels: {}, status: {}, offline_text: "Washer not connected — settings shown as instructions",
      redetect: { devices: [], power_sensors: [{ entity_id: "sensor.washer_plug_power", name: "Washer plug power" }] } };
    window.__push({ changed: true });
  });
  await page.waitForTimeout(400);
  await click(page, '[data-act="tab"][data-tab="settings"]'); await settle(page);
  t = await text(page);
  if (!t.includes("Washer not connected") || !t.includes("Re-detect: use Washer plug power (power)")) fail(`${tag}: settings offline / re-detect`);
  await click(page, '[data-act="usePower"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/washer/config").pop());
  if (!uc || uc.mode !== "power" || uc.power_entity !== "sensor.washer_plug_power") fail(`${tag}: use power ${JSON.stringify(uc)}`);
  await page.evaluate(() => {
    const p = window.__payload;
    p.washer = { mode: "manual", roles: {}, role_labels: {}, status: {} };
    Object.assign(p.garments.find((g) => g.id === "g05"), window.__g05);
    Object.assign(p.garments.find((g) => g.id === "g02"), window.__g02b);
    window.__planExtra = null;
    window.__push({ changed: true });
  });
  await page.waitForTimeout(300);
  await click(page, '[data-act="tab"][data-tab="home"]'); await settle(page);

  // v0.3.10: "Assign all to…" / "Review one by one" for garments without an
  // owner, the "No owner" chip, power-sensor settings and wiring help.
  await page.evaluate(() => {
    const p = window.__payload;
    p.unowned_garments = 1;
    p.washer = { mode: "power", roles: {}, role_labels: {}, status: {}, power_entity: "sensor.span_circuit_7_power", power_threshold: 15, power_quiet_minutes: 5, power_dry_watts: 700,
      power_candidates: [{ entity_id: "sensor.span_circuit_7_power", name: "Circuit 7 power", watts: 3.2, source: "span" }, { entity_id: "sensor.washer_plug_power", name: "Washer plug", watts: 0, source: "likely" }] };
    window.__push({ changed: true });
  });
  await page.waitForTimeout(400);
  await click(page, '[data-act="tab"][data-tab="settings"]'); await settle(page);
  t = await text(page);
  for (const s of ["1 garment has no owner yet", "Assign all", "Review one by one", "Finished after quiet (min)", "Drying draws above (W)", "CT-clamp energy monitor"]) if (!t.includes(s)) fail(`${tag} settings v0.3.10: missing "${s}"`);
  await click(page, '[data-act="assignAllUnowned"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/garment/assign_unowned").pop());
  if (!uc || uc.owner !== "person.heather") fail(`${tag}: assign all ${JSON.stringify(uc)}`);
  // v0.3.12: a picker of real power sensors (SPAN first, live watts), saved on change.
  t = await text(page);
  if (!t.includes("Circuit 7 power · 3.2 W (sensor.span_circuit_7_power)")) fail(`${tag}: power sensor picker`);
  await sr(page, "const i = root.querySelector('input[data-key=power_quiet_minutes]'); i.value = '3'; i.dispatchEvent(new Event('change', { bubbles: true }));");
  await page.waitForTimeout(200);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/washer/config").pop());
  if (!uc || uc.power_quiet_minutes !== 3 || Object.keys(uc).length !== 2) fail(`${tag}: power settings ${JSON.stringify(uc)}`);
  if (!(await text(page)).includes("Saved")) fail(`${tag}: saved toast`);
  await click(page, '[data-act="reviewUnowned"]'); await settle(page);
  t = await text(page);
  if (!t.includes("No owner")) fail(`${tag}: no owner chip`);
  await page.evaluate(() => { document.querySelector("laundry-hub-panel").state.filters.owner = []; const p = window.__payload; p.unowned_garments = 0; p.washer = { mode: "manual", roles: {}, role_labels: {}, status: {} }; window.__push({ changed: true }); });
  await page.waitForTimeout(300);
  await click(page, '[data-act="tab"][data-tab="home"]'); await settle(page);

  // v0.3.11: Calibrate drying (Settings and "drying wasn't detected" on a
  // finished load), and the admin's remote-start confirm on Start load.
  await page.evaluate(() => {
    const p = window.__payload;
    p.washer = { mode: "power", roles: {}, role_labels: {}, status: {}, power_entity: "sensor.span_circuit_7_power", power_candidates: [{ entity_id: "sensor.span_circuit_7_power", name: "Circuit 7 power", watts: 3.2, source: "span" }], power_threshold: 15, power_quiet_minutes: 5, power_dry_watts: 700, calibrate_next: false, calibration: null };
    window.__push({ changed: true });
  });
  await page.waitForTimeout(400);
  await click(page, '[data-act="tab"][data-tab="settings"]'); await settle(page);
  await click(page, '[data-section="washer"] [data-act="calibrate"][data-step="start"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/washer/calibrate").pop());
  if (!uc || uc.action !== "start") fail(`${tag}: calibrate start ${JSON.stringify(uc)}`);
  await page.evaluate(() => { window.__payload.washer.calibration = { median: 900, suggested: 720, minutes: 60 }; window.__push({ changed: true }); });
  await page.waitForTimeout(400);
  t = await text(page);
  if (!t.includes("Median drying draw 900 W") || !t.includes("Save 720 W")) fail(`${tag}: calibration proposal`);
  await click(page, '[data-section="washer"] [data-act="calibrate"][data-step="apply"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/washer/calibrate").pop());
  if (!uc || uc.action !== "apply") fail(`${tag}: calibrate apply ${JSON.stringify(uc)}`);
  await page.evaluate(() => {
    const p = window.__payload;
    p.washer.calibration = null;
    p.load = { name: "Darks", phase: "done", mode: "power", combo: true, drying_missed: true, machine: [], take_out: [] };
    window.__push({ changed: true });
  });
  await page.waitForTimeout(400);
  await click(page, '[data-act="tab"][data-tab="home"]'); await settle(page);
  t = await text(page);
  if (!t.includes("Drying wasn't detected. Calibrate from this load?")) fail(`${tag}: drying missed offer`);
  await click(page, '[data-section="drying-missed"] [data-act="calibrate"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/washer/calibrate").pop());
  if (!uc || uc.action !== "from_load") fail(`${tag}: calibrate from load ${JSON.stringify(uc)}`);
  await page.evaluate(() => {
    const p = window.__payload;
    p.load = null;
    p.washer = { mode: "device", roles: {}, role_labels: {}, status: {}, remote_start_allowed: true };
    const g02 = p.garments.find((g) => g.id === "g02");
    window.__g02c = { state: g02.state, wash_bin: g02.wash_bin };
    Object.assign(g02, { state: "in_wash", wash_bin: "b1" });
    window.__push({ changed: true });
  });
  await page.waitForTimeout(400);
  await click(page, '[data-act="washPlan"][data-bin="b1"]'); await settle(page);
  const before = dialogs.length;
  await click(page, '[data-act="loadStart"][data-bin="b1"]'); await settle(page);
  if (!dialogs.slice(before).some((d) => d.startsWith("Start the washer remotely too?"))) fail(`${tag}: remote start confirm`);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/load/start").pop());
  if (!uc || uc.confirm_remote_start !== true) fail(`${tag}: remote start flag ${JSON.stringify(uc)}`);
  await page.evaluate(() => { const p = window.__payload; p.washer = { mode: "manual", roles: {}, role_labels: {}, status: {} }; Object.assign(p.garments.find((g) => g.id === "g02"), window.__g02c); window.__push({ changed: true }); });
  await page.waitForTimeout(300);

  // v0.3.12: Settings tidy-up: linked washer first, short mode chips with a
  // helper, power fields only with a sensor, options disabled until a washer
  // is linked, two-line zone rows, the badge clear of the Closet icon.
  await page.evaluate(() => {
    const p = window.__payload;
    p.washer = { mode: "power", roles: {}, role_labels: {}, status: {}, power_entity: null, power_candidates: [{ entity_id: "sensor.span_circuit_7_power", name: "Circuit 7 power", watts: 3.2, source: "span" }], power_threshold: 15 };
    p.wash_bins.forEach((b) => { b.summary = b.summary || "Normal · Cold · Medium spin"; });
    p.dry_types.forEach((d) => { d.summary = "Medium · Normal dry · 60 min"; });
    window.__lights = p.wash_bins.map((b) => b.light_entity);
    p.wash_bins.forEach((b) => { b.light_entity = null; });
    window.__push({ changed: true });
  });
  await page.waitForTimeout(400);
  await click(page, '[data-act="tab"][data-tab="settings"]'); await settle(page);
  const washerOrder = await sr(page, "const c = root.querySelector('[data-section=washer]'); return ['washer-link', 'washer-mode', 'washer-options'].map((s) => [...c.querySelectorAll('[data-section]')].findIndex((e) => e.dataset.section === s));");
  if (!(washerOrder[0] < washerOrder[1] && washerOrder[1] < washerOrder[2])) fail(`${tag}: washer order ${JSON.stringify(washerOrder)}`);
  t = await text(page);
  for (const s of ["No washer linked", "Manual", "Power sensor", "Linked washer", "A power sensor sees the washer run and finish", "Link a washer first", "No lights are assigned"]) if (!t.includes(s)) fail(`${tag} settings v0.3.12: missing "${s}"`);
  if (t.includes("Running above")) fail(`${tag}: Running above shown without a sensor`);
  if (t.includes("sensor.washer_plug_power\"") || (await sr(page, "return [...root.querySelectorAll('input[placeholder]')].some((i) => /^sensor\\./.test(i.placeholder));"))) fail(`${tag}: entity-like placeholder`);
  const disabled = await sr(page, "return ['apply_settings', 'remote_start'].map((k) => root.querySelector(`input[data-key=${k}]`)?.disabled);");
  if (disabled.join() !== "true,true") fail(`${tag}: options not disabled ${disabled}`);
  const clipped = await sr(page, "return [...root.querySelectorAll('[data-section=washer-mode] .chip, .zone-name, .zone-count')].filter((e) => e.scrollWidth > e.clientWidth + 1).map((e) => e.textContent.trim());");
  if (clipped.length) fail(`${tag}: truncated ${clipped}`);
  if (!(await sr(page, "return Boolean(root.querySelector('.swatch.pale'));"))) fail(`${tag}: white swatch border`);
  await noHScroll(page, `${tag} settings v0.3.12`);
  await shot(page, `${tag}-settings-washer`);
  await sr(page, "const s = root.querySelector('[data-key=power_entity]'); s.value = 'sensor.span_circuit_7_power'; s.dispatchEvent(new Event('change', { bubbles: true }));");
  await page.waitForTimeout(200);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/washer/config").pop());
  if (!uc || uc.power_entity !== "sensor.span_circuit_7_power") fail(`${tag}: pick sensor ${JSON.stringify(uc)}`);
  await page.evaluate(() => { window.__payload.washer.power_entity = "sensor.span_circuit_7_power"; window.__push({ changed: true }); });
  await page.waitForTimeout(400);
  if (!(await text(page)).includes("Running above (W)")) fail(`${tag}: Running above with a sensor`);
  await click(page, '[data-act="washerMode"][data-mode="manual"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/washer/config").pop());
  if (!uc || uc.mode !== "manual") fail(`${tag}: mode chip ${JSON.stringify(uc)}`);
  // "Find washer" always answers: a sheet listing candidates, or why none.
  if ((await text(page)).includes("Change in HA")) fail(`${tag}: Change in HA still in the header`);
  await click(page, '[data-act="findWasher"]'); await settle(page);
  t = await text(page);
  if (!t.includes("Find a washer") || !t.includes("Samsung SmartThings · 14 of 19 roles · washer-dryer")) fail(`${tag}: find washer sheet`);
  await shot(page, `${tag}-find-washer`);
  await click(page, '[data-act="closeSheet"]'); await settle(page);
  await page.evaluate(() => { window.__noWasher = true; });
  await click(page, '[data-act="findWasher"]'); await settle(page);
  t = await text(page);
  if (!t.includes("No washer found") || !t.includes("No device in Home Assistant has washer or dryer entities.")) fail(`${tag}: no washer found`);
  await click(page, '[data-act="useManual"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/washer/config").pop());
  if (!uc || uc.mode !== "manual") fail(`${tag}: use manual ${JSON.stringify(uc)}`);
  await page.evaluate(() => { window.__noWasher = false; });
  // v0.3.13: "Best match" first, other devices collapsed; roles behind
  // "Roles" with a summary, two-line picks, a calculated Time remaining.
  await click(page, '[data-act="findWasher"]'); await settle(page);
  t = await text(page);
  if (!t.includes("Best match") || !t.includes("Other devices (2)") || t.includes("Fridge")) fail(`${tag}: best match / others collapsed`);
  await click(page, '[data-act="toggleOtherWashers"]'); await settle(page);
  if (!(await text(page)).includes("Fridge")) fail(`${tag}: other devices expand`);
  await click(page, '[data-act="pickWasher"][data-device="dev1"]'); await settle(page);
  await page.evaluate(() => { Object.assign(window.__payload.washer, { roles_text: "14 of 19 roles filled · 1 calculated · 4 not available", roles: { job_state: "sensor.washer_job_state", completion_time: "sensor.washer_washer_completion_time", start: "select.washer" }, role_labels: { job_state: "Job / phase", completion_time: "Completion time", time_remaining: "Time remaining", extra_rinse: "Extra rinse", start: "Start (remote start)" } }); window.__push({ changed: true }); });
  await page.waitForTimeout(400);
  t = await text(page);
  if (!t.includes("14 of 19 roles filled · 1 calculated · 4 not available") || t.includes("Filled from Washer")) fail(`${tag}: roles summary / collapsed`);
  await click(page, '[data-act="detectWasher"]'); await settle(page);
  t = await text(page);
  for (const s of ["Calculated from Completion time", "Not exposed by this washer: Extra rinse", "Washer · Start", "sensor.washer_washer_completion_time"]) if (!t.includes(s)) fail(`${tag} roles form: missing "${s}"`);
  const dup = await sr(page, "return [...root.querySelectorAll('[data-section=washer-roles] select')].map((s) => s.value).filter(Boolean);");
  if (new Set(dup).size !== dup.length) fail(`${tag}: duplicate role picks ${dup}`);
  const cut = await sr(page, "return [...root.querySelectorAll('.role-row, .role-entity')].filter((e) => e.scrollWidth > e.clientWidth + 1).length;");
  if (cut) fail(`${tag}: roles truncated`);
  await noHScroll(page, `${tag} roles`);
  await shot(page, `${tag}-roles`);
  await click(page, '[data-act="detectWasher"]'); await settle(page);
  // The whole zone row opens its settings.
  await click(page, '.zone-btn[data-zone="d1"]'); await settle(page);
  if (!(await sr(page, "return Boolean(root.querySelector('form[data-submit=saveZone][data-zone=d1]'));"))) fail(`${tag}: zone row opens`);
  await click(page, '.zone-btn[data-zone="d1"]'); await settle(page);
  // The Closet badge sits off the icon.
  if (vw < 600) {
    const pos = await sr(page, "const b = root.querySelector('.tabbar .tab-icon .tab-badge'); const i = b && b.parentElement.querySelector('svg'); if (!b || !i) return null; const br = b.getBoundingClientRect(), ir = i.getBoundingClientRect(); return { overlapX: Math.max(0, Math.min(br.right, ir.right) - Math.max(br.left, ir.left)) / ir.width, above: br.top < ir.top };");
    if (!pos || pos.overlapX > 0.45 || !pos.above) fail(`${tag}: badge covers the icon ${JSON.stringify(pos)}`);
  }
  await page.evaluate(() => { const p = window.__payload; p.wash_bins.forEach((b, i) => { b.light_entity = window.__lights[i]; }); p.washer = { mode: "manual", roles: {}, role_labels: {}, status: {} }; window.__push({ changed: true }); });
  await page.waitForTimeout(300);
  await click(page, '[data-act="tab"][data-tab="home"]'); await settle(page);

  // v0.3.13: drying the washer can't take is shown to set by hand.
  await page.evaluate(() => {
    window.__payload.load = { name: "Darks", phase: "washing", mode: "device", combo: true, wash_ends: new Date(Date.now() + 3600e3).toISOString(),
      dry: { label: "Low, Less dry", by_hand: true, hand_text: "Set drying on the washer: Low · Less dry · 60 min" }, machine: [{ id: "g02", name: "Red sweater" }], take_out: [] };
    window.__push({ changed: true });
  });
  await page.waitForTimeout(400);
  await click(page, '[data-act="tab"][data-tab="home"]'); await settle(page);
  if (!(await text(page)).includes("Set drying on the washer: Low · Less dry · 60 min (this washer can't take drying settings)")) fail(`${tag}: dry by hand`);
  await shot(page, `${tag}-dry-by-hand`);
  // v0.3.14: "Done, I set it" hides the banner for this load.
  await click(page, '[data-act="drySet"]'); await settle(page);
  if (!(await page.evaluate(() => window.__calls.some((c) => c.type === "laundry_hub/load/dry_set")))) fail(`${tag}: dry_set not sent`);
  if ((await text(page)).includes("Set drying on the washer")) fail(`${tag}: by-hand banner still shown after Done`);
  await page.evaluate(() => { window.__payload.load = null; window.__push({ changed: true }); });
  await page.waitForTimeout(300);

  // v0.3.14: Settings → About links the privacy policy.
  await click(page, '[data-act="tab"][data-tab="settings"]'); await settle(page);
  const priv = await sr(page, "const a = root.querySelector('[data-section=about] a[href$=\"PRIVACY.md\"]'); return a ? [a.textContent, a.target, a.rel] : null;");
  if (!priv || priv[0] !== "Privacy policy" || priv[1] !== "_blank" || !priv[2].includes("noopener")) fail(`${tag}: About privacy link ${JSON.stringify(priv)}`);
  await click(page, '[data-act="tab"][data-tab="home"]'); await settle(page);

  // v0.3.15: the progress flow on Home: four steps in one row, counts as
  // badges, a dimmed zero step that still opens, Drying grouped, live counts.
  await click(page, '[data-act="tab"][data-tab="home"]'); await settle(page);
  const flowInfo = await sr(page, `const nav = root.querySelector('[data-section=flow]'); if (!nav) return null;
    const steps = [...nav.querySelectorAll('.flow-step')]; const tops = steps.map((s) => Math.round(s.getBoundingClientRect().top));
    const head = root.querySelector('.page-head'); const cards = root.querySelector('.page-head ~ .stack');
    return { ids: steps.map((s) => s.dataset.step), badges: steps.map((s) => s.querySelector('.flow-badge').textContent), zero: steps.filter((s) => s.classList.contains('zero')).map((s) => s.dataset.step),
      oneRow: new Set(tops).size === 1, first: Boolean(head.compareDocumentPosition(nav) & 4) && Boolean(nav.compareDocumentPosition(cards) & 4) && head.nextElementSibling === nav,
      shirt: Boolean(nav.querySelector('.flow-icon.standby svg path[d^="M16,21H8"]')), arrows: nav.querySelectorAll('.flow-arrow').length,
      cut: [...nav.querySelectorAll('.flow-label')].filter((e) => e.scrollWidth > e.clientWidth + 1).length };`);
  if (!flowInfo || flowInfo.ids.join() !== "standby,bin,drying,closet" || flowInfo.badges.join() !== "0,1,1,3" || flowInfo.zero.join() !== "standby" || !flowInfo.oneRow || !flowInfo.first || !flowInfo.shirt || flowInfo.arrows !== 3 || flowInfo.cut) fail(`${tag}: flow strip ${JSON.stringify(flowInfo)}`);
  await noHScroll(page, `${tag} flow`);
  await shot(page, `${tag}-flow`);
  // A zero step still opens (an empty view, with a way back).
  await click(page, '.flow-step[data-step="standby"]'); await settle(page);
  t = await text(page);
  if (!t.includes("Standby pile") || !t.includes("Nothing here right now")) fail(`${tag}: empty flow step`);
  await click(page, '[data-act="flowBack"]'); await settle(page);
  if (!(await sr(page, "return Boolean(root.querySelector('[data-section=flow]'));"))) fail(`${tag}: flow back to Home`);
  // Drying: only my garments, grouped, with the untracked footer.
  await page.evaluate(() => {
    const p = window.__payload;
    p.garments.push({ ...p.garments.find((g) => g.id === "g05"), id: "g07", name: "Clean tee", state: "put_away", location: "laundry", flow: "drying", to_put_away: true });
    p.garments.push({ ...p.garments.find((g) => g.id === "g05"), id: "g08", name: "Alex socks", owner: "person.alex", state: "drying", location: "laundry", flow: "drying" });
    p.flow = { standby: 0, bin: 1, drying: 2, drying_put_away: 1, closet: 3, untracked: 2 };
    window.__push({ changed: true });
  });
  await page.waitForTimeout(400);
  t = await text(page);
  if (!t.includes("+1 to put away")) fail(`${tag}: drying put-away line`);
  if (await sr(page, "return root.querySelector('.flow-step[data-step=drying] .flow-badge').textContent;") !== "2") fail(`${tag}: live flow count`);
  await click(page, '.flow-step[data-step="drying"]'); await settle(page);
  t = await text(page);
  for (const s of ["Drying · 1", "To put away · 1", "Black leggings", "Clean tee", "2 garments without a tracked state aren't shown", "Yours · Drying"]) if (!t.includes(s)) fail(`${tag} flow drying: missing "${s}"`);
  if (t.includes("Alex socks") || t.includes("Red sweater")) fail(`${tag}: flow view shows someone else's or another step`);
  await noHScroll(page, `${tag} flow drying`);
  await shot(page, `${tag}-flow-drying`);
  // The chip removes the flow filter (all garments); the tab bar also leaves it.
  await click(page, '[data-act="clearFlow"]'); await settle(page);
  t = await text(page);
  if (!t.includes("Red sweater") || t.includes("Yours · Drying")) fail(`${tag}: clear flow chip`);
  await page.evaluate(() => { const p = window.__payload; p.garments = p.garments.filter((g) => !["g07", "g08"].includes(g.id)); p.flow = { standby: 0, bin: 1, drying: 1, drying_put_away: 0, closet: 3, untracked: 0 }; window.__push({ changed: true }); });
  await page.waitForTimeout(300);
  await click(page, '[data-act="tab"][data-tab="home"]'); await settle(page);

  // v0.3.16: review one card from its own Review button: owner (admin picks
  // anyone), size, wash bin, dry type; Tag it now; Next item in this order;
  // Done returns to Purchases where you were, card gone, count updated.
  await page.evaluate(() => { window.__statefulReview = true; });
  await click(page, '[data-act="tab"][data-tab="closet"]'); await settle(page);
  await click(page, '[data-act="togglePurchases"]'); await settle(page);
  const toReview0 = await sr(page, "return root.querySelector('[data-act=purchasesView][data-view=new] .count').textContent;");
  await sr(page, "window.scrollTo(0, 400)");
  const y0 = await page.evaluate(() => window.scrollY);
  await click(page, '[data-act="reviewOne"][data-card="p4"].btn'); await settle(page);
  t = await text(page);
  if (!t.includes("Whose is it?") || !t.includes("RUMIA Dress") || !t.includes("2 left on this card")) fail(`${tag}: single review owner step`);
  await click(page, '[data-act="reviewOwner"][data-owner=""]'); await settle(page);
  await click(page, '[data-act="reviewStep"][data-step="details"]'); await settle(page);
  // v0.3.18: structured pickers, prefilled from the email and the name, each marked.
  const pressed = (sel) => sr(page, `return [...root.querySelectorAll('${sel}[aria-pressed=true]')].map((e) => e.dataset.value || e.dataset.family || e.dataset.code);`);
  const pre = await sr(page, `const f = root.querySelector('[data-section=review-details]');
    return { name: f.querySelector('input[name=name]').value, brand: f.querySelector('input[name=brand]').value, text: Boolean(f.querySelector('input[name=color], input[name=size]')),
      marks: f.querySelectorAll('.src-badge[data-src=email]').length, saved: f.querySelector('[data-saved-size]')?.textContent };`);
  if (!pre || pre.name !== "RUMIA Dress" || pre.brand !== "RUMIA" || pre.text || pre.marks < 4 || pre.saved !== "Saved as L Tall") fail(`${tag}: structured review prefilled ${JSON.stringify(pre)}`);
  if (JSON.stringify(await pressed("[data-act=rvKind]")) !== '["dress"]') fail(`${tag}: kind from the name`);
  if (JSON.stringify(await pressed("[data-act=rvSize][data-field=label]")) !== '["L"]') fail(`${tag}: letter size prefilled`);
  if (JSON.stringify(await pressed("[data-act=rvColor]")) !== '["green"]') fail(`${tag}: color prefilled`);
  if (JSON.stringify(await pressed("[data-act=rvMaterial]")) !== '["cotton","spandex blend"]') fail(`${tag}: materials prefilled`);
  if (await sr(page, "return root.querySelector('[data-blend-total]')?.textContent") !== "Adds up to 100%") fail(`${tag}: blend percentages from the email`);
  t = await text(page);
  if (!t.includes("Color") || t.includes("Colour") || !t.includes("from email") || !t.includes("Fit & shape")) fail(`${tag}: US English labels`);
  if (await sr(page, "return root.querySelectorAll('[data-section=rv-brands] img').length")) fail(`${tag}: brand suggestion escaped`);
  await noHScroll(page, `${tag} review details`);
  await shot(page, `${tag}-review-details`);
  // Length Petite; a second color with a shade; Fit & shape; size systems follow the kind.
  await click(page, '[data-act="rvSize"][data-field="length"][data-value="petite"]'); await settle(page);
  await click(page, '.rv-swatch[data-act="rvColor"][data-family="blue"]'); await settle(page);
  await click(page, '[data-act="rvShade"][data-shade="navy"]'); await settle(page);
  if (await sr(page, "return root.querySelector('[data-act=rvColor][data-family=green] .main-badge')?.textContent") !== "MAIN") fail(`${tag}: first color is main`);
  await click(page, '[data-act="rvShape"][data-row="sleeve_length"][data-value="short"]'); await settle(page);
  await click(page, '[data-act="rvKind"][data-value="shoes"]'); await settle(page);
  const shoes = await sr(page, "return { systems: [...root.querySelectorAll('[data-act=rvSize][data-field=system]')].map((e) => e.dataset.value), size: root.querySelector('[data-saved-size]')?.textContent || null, shape: root.querySelector('[data-act=rvShape][data-row=sleeve_length]') ? 1 : 0 };");
  if (JSON.stringify(shoes.systems) !== '["shoe","other"]' || shoes.size || shoes.shape) fail(`${tag}: shoes size systems ${JSON.stringify(shoes)}`);
  await click(page, '[data-act="rvSize"][data-field="system"][data-value="shoe"]'); await settle(page);
  if (!(await sr(page, "return [...root.querySelectorAll('[data-act=rvSize][data-field=label]')].some((e) => e.dataset.value === '15')"))) fail(`${tag}: women's shoes to 15`);
  await shot(page, `${tag}-review-shoes`);
  await click(page, '[data-act="rvKind"][data-value="dress"]'); await settle(page);
  await click(page, '[data-act="rvUseSize"]'); await settle(page);
  await click(page, '[data-act="rvSize"][data-field="length"][data-value="petite"]'); await settle(page);
  await click(page, '[data-act="rvShape"][data-row="sleeve_length"][data-value="short"]'); await settle(page);
  if (await sr(page, "return root.querySelector('[data-saved-size]')?.textContent") !== "Saved as M Petite") fail(`${tag}: suggested size, then Petite`);
  await sr(page, "root.querySelector('[data-section=review-details] button.primary').click();"); await settle(page);
  // Care symbols: prefilled from the care words; "Do not" turns the rest of its row off.
  if (JSON.stringify(await pressed("[data-act=rvCare]")) !== '["w30","line"]') fail(`${tag}: care symbols from the care words`);
  await click(page, '[data-act="rvCare"][data-code="gentle"]'); await settle(page);
  await click(page, '[data-act="rvCare"][data-code="noiron"]'); await settle(page);
  if (!(await sr(page, "return root.querySelector('[data-act=rvCare][data-code=ilow]').disabled"))) fail(`${tag}: do not iron turns the rest off`);
  await click(page, '[data-act="rvCare"][data-code="hand"]'); await settle(page);
  if (JSON.stringify(await pressed("[data-act=rvCare]")) !== '["hand","line","noiron"]') fail(`${tag}: hand wash replaces cold and turns cycles off ${JSON.stringify(await pressed("[data-act=rvCare]"))}`);
  await click(page, '[data-act="rvCare"][data-code="w30"]'); await settle(page);
  await click(page, '[data-act="rvCare"][data-code="gentle"]'); await settle(page);
  // Care: the suggestion from the care text is preselected and marked.
  const sug = await sr(page, "return { bin: root.querySelector('[data-act=reviewPick][data-field=wash_bin][aria-pressed=true]')?.dataset.value, dry: root.querySelector('[data-act=reviewPick][data-field=dry_type][aria-pressed=true]')?.dataset.value, marks: root.querySelectorAll('[data-section=review-care] .src-badge[data-src=suggested]').length };");
  if (!sug || sug.bin !== "b1" || sug.dry !== "d1" || sug.marks !== 2) fail(`${tag}: care suggestion preselected ${JSON.stringify(sug)}`);
  await noHScroll(page, `${tag} review care`);
  await shot(page, `${tag}-review-care`);
  await sr(page, "root.querySelector('[data-section=review-care] button.primary').click();"); await settle(page);
  if (!(await text(page)).includes("size M Petite")) fail(`${tag}: finish shows the size`);
  await click(page, '[data-act="reviewAdd"][data-tag="1"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/purchases/new_garment").pop());
  const want = { kind: "dress", colors: [{ family: "green", shade: null, name: "Green" }, { family: "blue", shade: "navy", name: null }], pattern: null,
    care_symbols: ["w30", "gentle", "line", "noiron"], shape: { sleeve_length: "short" }, materials: [{ name: "cotton", percent: 95 }, { name: "spandex blend", percent: 5 }],
    size: { system: "letter", label: "M", length: "petite" } };
  if (!uc || uc.card_id !== "p4" || uc.owner !== null || uc.size !== null || uc.care.wash_bin !== "b1" || uc.care.dry_type !== "d1"
    || uc.fields.brand !== "RUMIA" || "color" in uc.fields || "care" in uc.fields || JSON.stringify(uc.review) !== JSON.stringify(want)) fail(`${tag}: single review add ${JSON.stringify(uc)}`);
  if (!(await page.evaluate(() => window.__calls.some((c) => c.type === "laundry_hub/purchases/review_values" && c.card_id === "p4" && c.owner === null)))) fail(`${tag}: owner-specific suggestion asked`);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/garment/attach_tag").pop());
  if (!uc || uc.garment_id !== "g01" || uc.uid) fail(`${tag}: tag it now starts a link ${JSON.stringify(uc)}`);
  t = await text(page);
  if (!t.includes("Next item in this order")) fail(`${tag}: ×2 offers the next item`);
  await click(page, '[data-act="reviewNextInOrder"]'); await settle(page);
  t = await text(page);
  if (!t.includes("RUMIA Dress") || t.includes("2 left on this card")) fail(`${tag}: next item is the second unit`);
  // Q1: the owner picked for the first unit stays picked for the next one.
  if (await sr(page, "return root.querySelector('[data-act=reviewOwner][aria-pressed=true]')?.dataset.owner;") !== "") fail(`${tag}: owner remembered within the session`);
  await click(page, '[data-act="reviewStep"][data-step="details"]'); await settle(page);
  await sr(page, "root.querySelector('[data-section=review-details] button.primary').click();"); await settle(page);
  await sr(page, "root.querySelector('[data-section=review-care] button.primary').click();"); await settle(page);
  await click(page, '[data-act="reviewAdd"]:not([data-tag])'); await settle(page);
  // Nothing else from this order: back on Purchases, same scroll, card gone.
  t = await text(page);
  const back = await sr(page, "return { review: Boolean(root.querySelector('[data-section=review]')), p4: Boolean(root.querySelector('.inbox [data-card=p4]')) };");
  if (back.review || back.p4 || !t.includes("RUMIA Dress added to the closet")) fail(`${tag}: done returns to Purchases without the card ${JSON.stringify(back)}`);
  const toReview1 = await sr(page, "return root.querySelector('[data-act=purchasesView][data-view=new] .count').textContent;");
  if (Number(toReview1) !== Number(toReview0) - 1) fail(`${tag}: To review count ${toReview0} → ${toReview1}`);
  await page.waitForTimeout(50);
  const [y1, yMax] = await page.evaluate(() => [window.scrollY, document.documentElement.scrollHeight - window.innerHeight]);
  if (y0 > 0 && Math.abs(y1 - Math.min(y0, Math.max(0, yMax))) > 40) fail(`${tag}: scroll restored ${y0} → ${y1} (max ${yMax})`);
  // A multi-item order: tapping the card's title reviews it; Next item goes to
  // the other card from the same order.
  await click(page, '.pcard[data-act="reviewOne"][data-card="p1"]'); await settle(page);
  if (await sr(page, "return root.querySelector('[data-act=reviewOwner][aria-pressed=true]')?.dataset.owner;") !== "person.heather") fail(`${tag}: a new session starts from me`);
  await click(page, '[data-act="reviewStep"][data-step="details"]'); await settle(page);
  // Unknown fields stay blank.
  const blank = await sr(page, "const f = root.querySelector('[data-section=review-details]'); return [f.querySelector('input[name=material]').value, f.querySelector('input[name=care]').value];");
  if (blank.join("|") !== "|") fail(`${tag}: unknown fields blank ${blank}`);
  await sr(page, "root.querySelector('[data-section=review-details] button.primary').click();"); await settle(page);
  await sr(page, "root.querySelector('[data-section=review-care] button.primary').click();"); await settle(page);
  await shot(page, `${tag}-review-finish`);
  await click(page, '[data-act="reviewAdd"]:not([data-tag])'); await settle(page);
  t = await text(page);
  if (!t.includes("added to the closet") || !t.includes("Next item in this order")) fail(`${tag}: multi-item order offers the next item`);
  await click(page, '[data-act="reviewNextInOrder"]'); await settle(page);
  if (!(await text(page)).includes("Short Sleeve T-Shirt")) fail(`${tag}: next item from the same order`);
  await click(page, '[data-act="reviewDone"]'); await settle(page);
  if (!(await text(page)).includes("Short Sleeve T-Shirt")) fail(`${tag}: stopping keeps the rest in To review`);
  // A member skips the owner step.
  await page.evaluate(() => { window.__payload.role = "member"; window.__push({ changed: true }); });
  await page.waitForTimeout(300);
  await click(page, '[data-act="reviewOne"][data-card="p2"].btn'); await settle(page);
  t = await text(page);
  if (t.includes("Whose is it?") || !t.includes("Material")) fail(`${tag}: member skips the owner step`);
  await click(page, '[data-act="reviewDone"]'); await settle(page);
  await page.evaluate(() => { const p = window.__payload; p.role = "admin"; window.__statefulReview = false;
    for (const c of p.purchases.cards) { if (["p1", "p4"].includes(c.id)) { c.status = "new"; c.remaining = c.quantity; } }
    window.__push({ changed: true }); });
  await page.waitForTimeout(300);
  await click(page, '[data-act="togglePurchases"]'); await settle(page);
  await click(page, '[data-act="tab"][data-tab="home"]'); await settle(page);

  // v0.3.4: the clipboard prompt, a pasted link's editable preview (method shown),
  // a screenshot when blocked, the drafts queue, and the garment's store page.
  await page.evaluate(() => { window.__clip = "https://shop.example.com/products/ferrosi-pants?utm_source=ig"; });
  await click(page, '[data-act="tab"][data-tab="add"]'); await page.waitForTimeout(300);
  t = await text(page);
  if (!t.includes("Use link from clipboard?") || !t.includes("shop.example.com")) fail(`${tag}: clipboard prompt`);
  await click(page, '[data-act="useClipboard"]'); await page.waitForTimeout(250);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/import/preview").pop());
  if (!uc || !uc.url.includes("ferrosi-pants")) fail(`${tag}: clipboard import ${JSON.stringify(uc)}`);
  t = await text(page);
  for (const s of ["Read from store data", "You have 2 black trousers", "From the store page", "Similar: Ferrosi Hoodie", "Styled like the store photos", "Add garment"]) if (!t.includes(s)) fail(`${tag} smart preview: missing "${s}"`);
  await noHScroll(page, `${tag} smart preview`);
  await shot(page, `${tag}-smart-preview`);
  await sr(page, "const f = root.querySelector('form[data-submit=saveSmart]'); f.querySelector('input[name=name]').value = 'Black Ferrosi'; f.querySelector('input[name=size][value=M]').checked = true; f.requestSubmit();");
  await page.waitForTimeout(300);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/import/save").pop());
  if (!uc || uc.token !== "tok1" || uc.edits.name !== "Black Ferrosi" || uc.edits.size !== "M") fail(`${tag}: smart save ${JSON.stringify(uc)}`);
  await click(page, '[data-act="closeGarment"]').catch(() => {}); await settle(page);
  await page.evaluate(() => { window.__clip = ""; });
  await click(page, '[data-act="tab"][data-tab="add"]'); await settle(page);
  await sr(page, "const i = root.querySelector('input[data-input=pasteLink]'); i.value = 'https://blocked.example.com/products/x'; i.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'insertFromPaste' }));");
  await page.waitForTimeout(300);
  t = await text(page);
  if (!t.includes("Add a screenshot") || !t.includes("blocks automatic imports")) fail(`${tag}: screenshot offer`);
  await page.evaluate(() => { window.__payload.drafts = [{ ...window.__payload.garments[1], id: "d1", name: "Draft sweater", lifecycle: "draft" }]; window.__push({ changed: true }); });
  await page.waitForTimeout(400);
  t = await text(page);
  if (!t.includes("Drafts to review · 1") || !t.includes("Draft sweater")) fail(`${tag}: drafts queue`);
  await click(page, '[data-act="draftAction"][data-id="d1"][data-action="keep"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/garment/drafts").pop());
  if (!uc || uc.action !== "keep" || uc.garment_ids[0] !== "d1") fail(`${tag}: draft keep ${JSON.stringify(uc)}`);
  await page.evaluate(() => {
    const p = window.__payload;
    p.drafts = [];
    Object.assign(p.garments.find((g) => g.id === "g01"), { care: "Machine wash cold.", styling_notes: "Tucked into wide-leg trousers", styled_with: ["wide-leg trousers"],
      styled_owned: [{ descriptor: "wide-leg trousers", id: "g02", name: "Red sweater" }], related_items: [{ name: "Linen Trousers", kind: "pairs_with", url: "https://shop.example.com/p/t", price: 98, currency: "USD", owned_like: null }] });
    window.__push({ changed: true });
  });
  await page.waitForTimeout(400);
  await click(page, '[data-act="tab"][data-tab="closet"]'); await settle(page);
  await click(page, '.gcard[data-id="g01"]'); await settle(page);
  t = await text(page);
  for (const s of ["From the store page", "Tucked into wide-leg trousers", "Pairs with", "Linen Trousers", "You already own wide-leg trousers", "Refresh from link", "Machine wash cold."]) if (!t.includes(s)) fail(`${tag} store page: missing "${s}"`);
  await click(page, '[data-act="refreshLink"]'); await page.waitForTimeout(200);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/garment/refresh_from_link").pop());
  if (!uc || uc.garment_id !== "g01") fail(`${tag}: refresh ${JSON.stringify(uc)}`);
  await click(page, '[data-act="closeGarment"]'); await settle(page);
  await click(page, '[data-act="tab"][data-tab="closet"]'); await settle(page);

  // Add: listening, then a live unknown tap fills the UID
  await click(page, '[data-act="tab"][data-tab="add"]'); await settle(page);
  if (!(await text(page)).includes("Waiting for a tag")) fail(`${tag}: add step 1`);
  await shot(page, `${tag}-add`);
  await page.evaluate(() => window.__push({ tap: { event_type: "unknown", uid: "11223344", station: "closet_1" } }));
  await settle(page);
  t = await text(page);
  if (!t.includes("Is this from a recent order?") || !t.includes("Old Navy") || !t.includes("None of these")) fail(`${tag}: order question not shown`);
  if (await page.evaluate(() => window.__xss)) fail(`${tag}: XSS executed (purchase card)`);
  await noHScroll(page, `${tag} add order`);
  await shot(page, `${tag}-add-order`);
  await click(page, '[data-act="pickOrder"][data-card="p1"]'); await settle(page);
  t = await text(page);
  if (!t.includes("11223344") || !t.includes("Wash bin")) fail(`${tag}: live tap did not fill the UID`);
  if (!t.includes("From your Old Navy order")) fail(`${tag}: order banner missing`);
  const prefilled = await sr(page, "return root.querySelector('input[name=name]').value");
  if (!prefilled.startsWith("High-Waisted Wow Jeans")) fail(`${tag}: name not prefilled from card (${prefilled})`);
  const loc = await sr(page, "return root.querySelector('[data-field=location][aria-pressed=true]')?.dataset.value");
  if (loc !== "closet_1") fail(`${tag}: location not prefilled from station (${loc})`);
  await noHScroll(page, `${tag} add basics`);
  await shot(page, `${tag}-add-basics`);
  await sr(page, "root.querySelector('input[name=name]').value = 'Tee'; root.querySelector('form[data-submit=saveBasics]').requestSubmit();");
  await page.waitForTimeout(250);
  const created = await page.evaluate(() => window.__calls.find((c) => c.type === "laundry_hub/garment/create"));
  const matched = await page.evaluate(() => window.__calls.find((c) => c.type === "laundry_hub/purchases/match" && c.card_id === "p1"));
  if (!matched || matched.card_id !== "p1" || matched.garment_id !== "g01") fail(`${tag}: card not matched after create ${JSON.stringify(matched)}`);
  if (!created || created.uid !== "11223344" || created.location !== "closet_1" || created.wash_bin !== "b1") fail(`${tag}: create payload ${JSON.stringify(created)}`);
  if (!(await text(page)).includes("Photos")) fail(`${tag}: wardrobe step not shown`);
  // v0.2.8: "No tag (wardrobe only)" creates without a uid; a seen tag can link to an untagged garment.
  await click(page, '[data-act="addAnother"]').catch(() => {}); await settle(page);
  await click(page, '[data-act="tab"][data-tab="add"]'); await settle(page);
  t = await text(page);
  if (!t.includes("No tag (wardrobe only)") || !t.includes("Link to an untagged garment")) fail(`${tag}: add no-tag / link options`);
  await click(page, '[data-act="openSheet"][data-kind="linkTag"][data-field="AABBCCDD"]'); await page.waitForTimeout(150);
  await click(page, '[data-act="linkTag"][data-id="g06"]'); await settle(page);
  uc = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/garment/attach_tag").pop());
  if (!uc || uc.uid !== "AABBCCDD" || uc.garment_id !== "g06") fail(`${tag}: link unknown tag ${JSON.stringify(uc)}`);
  await click(page, '[data-act="noTag"]'); await settle(page);
  await click(page, '[data-act="noOrder"]').catch(() => {}); await settle(page);
  if (!(await text(page)).includes("No tag (wardrobe only)")) fail(`${tag}: no-tag basics`);
  await sr(page, "root.querySelector('input[name=name]').value = 'Scarf'; root.querySelector('form[data-submit=saveBasics]').requestSubmit();");
  await page.waitForTimeout(250);
  const untaggedCreate = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/garment/create").pop());
  if (!untaggedCreate || "uid" in untaggedCreate || untaggedCreate.location !== null || untaggedCreate.name !== "Scarf") fail(`${tag}: untagged create ${JSON.stringify(untaggedCreate)}`);

  // Settings
  await click(page, '[data-act="tab"][data-tab="settings"]'); await settle(page);
  t = await text(page);
  for (const s of ["Stations", "Online", "Offline", "Not set up", "Wardrobe catalog"]) if (!t.includes(s)) fail(`${tag} settings: missing "${s}"`);
  const pe = await sr(page, "return root.querySelector('[data-section=purchase-emails]')?.textContent || ''");
  if (!/1[2-4] min ago/.test(pe)) fail(`${tag} settings: last check time missing`);  // the run takes a while
  for (const s of ["Connected", "Stores", "3", "Last check", "New cards", "Last problem", "None", "Change in Configure", "1 email couldn't be read · Outdoor Research", "Retry unreadable emails", "Cleaned up: 31 marked not clothing (restorable), 2 health items removed, 10 duplicates grouped", "Archived cards and their photos are deleted 1 year after archiving."]) if (!pe.includes(s)) fail(`${tag} settings: purchase row missing "${s}"`);
  await click(page, '[data-act="cleanupSeen"]'); await settle(page);
  if (!(await page.evaluate(() => window.__calls.some((c) => c.type === "laundry_hub/purchases/cleanup_seen")))) fail(`${tag}: cleanup_seen call`);
  // v0.2.7: the AI was unavailable after the retries: a note and "Reclassify old cards".
  await page.evaluate(() => { window.__payload.purchases.cleanup = { skipped: true }; window.__push({ changed: true }); });
  await page.waitForTimeout(700); await settle(page);
  const note = await sr(page, "return root.querySelector('[data-section=purchase-cleanup]')?.textContent || ''");
  if (!note.includes("Cleanup skipped: AI unavailable — use Reclassify old cards")) fail(`${tag}: cleanup skipped note ${note}`);
  await click(page, '[data-act="reclassify"]'); await settle(page);
  if (!(await page.evaluate(() => window.__calls.some((c) => c.type === "laundry_hub/purchases/reclassify")))) fail(`${tag}: reclassify call`);
  await page.evaluate(() => { window.__payload.purchases.cleanup = { not_clothing: 31, health: 2, grouped: 10 }; });
  await click(page, '[data-act="retryUnreadable"]'); await settle(page);
  if (!(await page.evaluate(() => window.__calls.some((c) => c.type === "laundry_hub/purchases/retry_unreadable")))) fail(`${tag}: retry unreadable call`);
  await noHScroll(page, `${tag} settings`);
  await shot(page, `${tag}-settings`);

  // Reconnecting pill
  await page.evaluate(() => window.__listeners.disconnected?.forEach((fn) => fn()));
  await settle(page);
  if (!(await text(page)).includes("Reconnecting")) fail(`${tag}: reconnecting pill`);
  await page.evaluate(() => window.__listeners.ready?.forEach((fn) => fn()));
  await settle(page);

  if (errors.length) fail(`${tag}: console/page errors: ${errors.join(" | ")}`);
  await context.close();
}

// Wardrobe off: no wardrobe UI, v0.1 behaviour.
{
  const { context, page, errors } = await setup(browser, { width: 390, height: 844 }, false);
  await click(page, '[data-act="tab"][data-tab="closet"]'); await settle(page);
  const t = await text(page);
  if (t.includes("Filters") || t.includes("Needs review")) fail("wardrobe off: wardrobe chips shown");
  await click(page, '.gcard[data-id="g01"]'); await settle(page);
  const d = await text(page);
  if (d.includes("Re-describe") || d.includes("Purchase")) fail("wardrobe off: wardrobe detail shown");
  await shot(page, "phone-wardrobe-off-detail");
  if (errors.length) fail(`wardrobe off: errors ${errors.join(" | ")}`);
  await context.close();
}

// v0.2.8: error text never shows "[object Object]"; loads never overlap; a load
// during a reconnect retries quietly; ?tab=closet&view=purchases opens Purchases.
{
  const { context, page, errors, logged } = await setup(browser, { width: 390, height: 844 }, true, { failData: 2 });
  // The first two data calls failed like a reconnect: no toast, then the data.
  if (await sr(page, "return Boolean(root.querySelector('.toast'))")) fail("reconnect at startup: a toast was shown");
  const dataCalls = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/data").length);
  if (dataCalls !== 3) fail(`reconnect at startup: ${dataCalls} data calls (want 3)`);
  if (!logged.some((l) => l.includes("laundry_hub/data failed"))) fail("reconnect at startup: raw error not logged");
  if (!(await text(page)).includes("Purchases · 4 to review")) fail("reconnect at startup: data not shown");
  // errorText covers HA's message-less rejections.
  const texts = await page.evaluate(async () => {
    const lib = await import("/laundry_hub_static/lib.js?v=0.2.0");
    return [
      lib.errorText({ code: 3 }),
      lib.errorText({ error: { code: "not_found", message: "Nested message" } }),
      lib.errorText({ code: "unknown_command" }),
      lib.errorText({ foo: { bar: 1 } }),
      lib.errorText({}),
      lib.errorText(new Error("Plain error")),
      lib.errorText({ message: { nested: true } }),
      String(lib.isTransient({ code: 3 })),
    ];
  });
  const want = ["Lost connection to Home Assistant", "Nested message", "Laundry Hub is still starting"];
  want.forEach((w, i) => { if (texts[i] !== w) fail(`errorText case ${i}: ${texts[i]}`); });
  if (texts.some((x) => x.includes("[object Object]"))) fail(`errorText shows [object Object]: ${texts.join(" | ")}`);
  if (texts[4] !== "Something went wrong" || texts[5] !== "Plain error" || texts[7] !== "true") fail(`errorText fallbacks: ${texts.join(" | ")}`);
  // Overlapping loads (init, "ready", change events) collapse to one call.
  const before = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/data").length);
  await page.evaluate(async () => {
    window.__slowData = 300;
    const el = document.querySelector("laundry-hub-panel");
    const a = el._load();
    (window.__listeners.ready || []).forEach((fn) => fn());
    const b = el._load();
    await Promise.all([a, b]);
    window.__slowData = 0;
  });
  const after = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/data").length);
  if (after - before !== 1) fail(`overlapping loads made ${after - before} calls`);
  if (errors.length) fail(`startup/error tests: errors ${errors.join(" | ")}`);
  await context.close();
}
{
  const { context, page, errors } = await setup(browser, { width: 390, height: 844 }, true);
  await page.goto("http://hub.test/laundry?tab=closet&view=purchases");
  await page.evaluate(async ({ payload }) => {
    const hass = {
      themes: { darkMode: false },
      callWS: async (msg) => (msg.type === "laundry_hub/data" ? JSON.parse(JSON.stringify(payload)) : {}),
      fetchWithAuth: async () => ({ ok: true, json: async () => ({}) }),
      connection: { subscribeMessage: async () => () => {}, addEventListener: () => {} },
    };
    await import("/laundry_hub_static/laundry-panel.js?v=0.2.0");
    const el = document.createElement("laundry-hub-panel");
    document.body.appendChild(el);
    el.hass = hass;
  }, { payload: data(true) });
  await page.waitForFunction(() => document.querySelector("laundry-hub-panel")?.shadowRoot?.querySelector("main .page-head"));
  await settle(page);
  if (!(await text(page)).includes("Match to garment")) fail("deep link ?tab=closet&view=purchases did not open Purchases");
  if (errors.length) fail(`deep link: errors ${errors.join(" | ")}`);
  await context.close();
}

// HEIC: converted to JPEG in the browser; undecodable HEIC shows the friendly message.
{
  const { context, page, errors } = await setup(browser, { width: 390, height: 844 }, true);
  const result = await page.evaluate(async () => {
    const lib = await import("/laundry_hub_static/lib.js?v=0.2.0");
    const out = {};
    out.detect = [
      lib.isHeic(new File(["x"], "IMG_1.HEIC", { type: "" })),
      lib.isHeic(new File(["x"], "a.jpg", { type: "image/heif" })),
      lib.isHeic(new File(["x"], "a.jpg", { type: "image/jpeg" })),
    ];
    // Chromium can't decode HEIC: the upload is skipped with the friendly message.
    const panel = document.querySelector("laundry-hub-panel");
    window.__fetches = 0;
    const realFetch = panel.hass.fetchWithAuth;
    panel.hass.fetchWithAuth = async (...args) => { window.__fetches += 1; return realFetch(...args); };
    await panel.upload("g01", [new File(["not really heic"], "IMG_2.HEIC", { type: "image/heic" })]);
    out.toast = panel.shadowRoot.querySelector(".toast")?.textContent || "";
    out.fetchesAfterBad = window.__fetches;
    // A browser that can decode it (Safari): stand in with a decodable bitmap.
    const canvas = document.createElement("canvas");
    canvas.width = 30; canvas.height = 20;
    const real = window.createImageBitmap.bind(window);
    window.createImageBitmap = async () => real(canvas);
    const jpeg = await lib.prepareUpload(new File(["heic bytes"], "IMG_3.heic", { type: "image/heic" }));
    out.converted = [jpeg.type, jpeg.name, jpeg.size > 0];
    await panel.upload("g01", [new File(["heic bytes"], "IMG_4.HEIC", { type: "" })]);
    out.fetchesAfterGood = window.__fetches;
    window.createImageBitmap = real;
    return out;
  });
  if (JSON.stringify(result.detect) !== "[true,true,false]") fail(`heic: detection ${JSON.stringify(result.detect)}`);
  if (!result.toast.includes("Most Compatible")) fail(`heic: unsupported message missing (${result.toast})`);
  if (result.fetchesAfterBad !== 0) fail("heic: undecodable HEIC was uploaded");
  if (JSON.stringify(result.converted) !== '["image/jpeg","IMG_3.jpg",true]') fail(`heic: conversion ${JSON.stringify(result.converted)}`);
  if (result.fetchesAfterGood !== 1) fail("heic: converted photo not uploaded");
  const real = errors.filter((e) => !e.includes("Most Compatible"));
  if (real.length) fail(`heic: errors ${real.join(" | ")}`);
  await context.close();
}

// v0.3.19: closets and wash bins: add, rename, delete with a move (390x844, light and dark).
for (const dark of [false, true]) {
  const mode = dark ? "dark" : "light";
  const { context, page, errors } = await setup(browser, { width: 390, height: 844 }, true, { dark });
  await click(page, '[data-act="tab"][data-tab="settings"]'); await settle(page);
  let t = await text(page);
  for (const s of ["Closets", "Closet 1", "Closet 2", "Add closet", "Add wash bin"]) if (!t.includes(s)) fail(`closets ${mode}: missing "${s}"`);
  let call;
  if (await page.evaluate(() => window.__xss)) fail(`closets ${mode}: XSS executed`);
  // Home tiles follow the server's closets.
  await shot(page, `closets-settings-390-${mode}`);
  if (!t.includes("Closet 1 · Heather")) fail(`closets ${mode}: people on the row`);
  // Rename
  await click(page, '[data-act="editCloset"][data-closet="closet_2"]'); await settle(page);
  // v0.3.20: whose closet (their default closet).
  t = await text(page);
  if (!t.includes("Whose closet") || !t.includes("moves them from their other closet")) fail(`closets ${mode}: people picker`);
  await click(page, '[data-act="toggleClosetPerson"][data-closet="closet_2"][data-person="person.sam"]'); await settle(page);
  call = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/closet/assign").pop());
  if (!call || call.closet_id !== "closet_2" || JSON.stringify(call.people) !== '["person.sam"]') fail(`closets ${mode}: assign call ${JSON.stringify(call)}`);
  await shot(page, `closets-people-390-${mode}`);
  await sr(page, "root.querySelector('[data-submit=renameCloset] input[name=name]').value = \"Jenna's closet\"");
  await shot(page, `closets-rename-390-${mode}`);
  await sr(page, "root.querySelector('[data-submit=renameCloset]').requestSubmit()"); await settle(page);
  call = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/closet/rename").pop());
  if (!call || call.closet_id !== "closet_2" || call.name !== "Jenna's closet") fail(`closets ${mode}: rename call ${JSON.stringify(call)}`);
  // Delete Closet 1 (2 garments): pick Hall, then confirm.
  await click(page, '[data-act="editCloset"][data-closet="closet_1"]'); await settle(page);
  await click(page, '[data-act="startDelete"][data-kind="closet"]'); await settle(page);
  t = await text(page);
  if (!t.includes("2 garments are in Closet 1") || !t.includes("Not put away")) fail(`closets ${mode}: delete choices`);
  await sr(page, "const r = root.querySelector('input[name=move_to][value=closet_01hall]'); r.checked = true; r.dispatchEvent(new Event('change', {bubbles:true}));"); await settle(page);
  if (!(await text(page)).includes("Move 2 and delete Closet 1")) fail(`closets ${mode}: delete button`);
  await noHScroll(page, `closets ${mode} delete`);
  await shot(page, `closets-delete-390-${mode}`);
  await click(page, '[data-act="askDelete"]'); await settle(page);
  t = await text(page);
  if (!t.includes("Delete Closet 1?") || !t.includes("2 garments move to Hall")) fail(`closets ${mode}: confirm text`);
  await shot(page, `closets-confirm-390-${mode}`);
  await click(page, '[data-act="confirmDelete"]'); await settle(page);
  call = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/closet/delete").pop());
  if (!call || call.closet_id !== "closet_1" || call.move_to !== "closet_01hall") fail(`closets ${mode}: delete call ${JSON.stringify(call)}`);
  // Wash bin: rename + color, delete with a move, add.
  await click(page, '[data-act="editZone"][data-zone="b1"]'); await settle(page);
  if (!(await sr(page, "return !!root.querySelector('[data-submit=saveBinName] input[name=color]:checked')"))) fail(`bins ${mode}: color picker`);
  await shot(page, `bins-edit-390-${mode}`);
  await click(page, '[data-act="startDelete"][data-kind="bin"]'); await settle(page);
  t = await text(page);
  if (!t.includes("4 garments wash in Darks") || !t.includes("Move 4 and delete Darks")) fail(`bins ${mode}: delete panel`);
  await shot(page, `bins-delete-390-${mode}`);
  await click(page, '[data-act="askDelete"]'); await settle(page);
  await click(page, '[data-act="confirmDelete"]'); await settle(page);
  call = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/zone/remove").pop());
  if (!call || call.zone_id !== "b1" || call.move_to !== "b2") fail(`bins ${mode}: remove call ${JSON.stringify(call)}`);
  await click(page, '[data-act="editZone"][data-zone="__new"]'); await settle(page);
  await sr(page, "root.querySelector('[data-submit=addBin] input[name=name]').value = 'Towels'");
  await shot(page, `bins-add-390-${mode}`);
  await sr(page, "root.querySelector('[data-submit=addBin]').requestSubmit()"); await settle(page);
  call = await page.evaluate(() => window.__calls.filter((c) => c.type === "laundry_hub/zone/create").pop());
  if (!call || call.name !== "Towels" || call.copy_from !== "b1" || call.color.length !== 3) fail(`bins ${mode}: create call ${JSON.stringify(call)}`);
  await noHScroll(page, `bins ${mode}`);
  if (errors.length) fail(`closets ${mode}: errors ${errors.join(" | ")}`);
  await context.close();
}

// v0.3.28: the outfit card's button opens the picker for that person, once.
{
  const { context, page, errors } = await setup(browser, { width: 390, height: 844 }, true, { query: "?page=wearing&person=person.heather" });
  await settle(page);
  if (!(await text(page)).includes("What are you wearing?")) fail("wearing link: picker not open");
  if (await page.evaluate(() => window.location.search)) fail("wearing link: left in the URL");
  if (errors.length) fail(`wearing link: errors ${errors.join(" | ")}`);
  await context.close();
}

// v0.3.29: the garment page's pickers, care icons and the status menu (390x844, light and dark).
for (const dark of [false, true]) {
  const mode = dark ? "dark" : "light";
  const { context, page, errors } = await setup(browser, { width: 390, height: 844 }, true, { dark });
  await page.evaluate(() => {
    const g = window.__payload.garments.find((x) => x.id === "g01");
    Object.assign(g, { name: "FeatherFree Vest", lifecycle: "stored",
      details: { colors: [{ family: "green", shade: "forest", name: "Estate Green" }], materials: [{ name: "polyester", percent: null }], shape: { hood: "none" }, care_symbols: ["w30", "gentle", "nonchlor", "tlow", "nodryclean"], v: 1 },
      structured: { kind: "outerwear", size: { system: "letter", label: "XL", length: "tall" }, colors: [{ family: "green", shade: "forest", name: "Estate Green" }], pattern: "solid",
        materials: [{ name: "polyester", percent: null }], shape: { hood: "none", warmth: "mid", sleeve_length: "sleeveless" }, care_symbols: ["w30", "gentle", "nonchlor", "tlow", "nodryclean"] } });
    window.__push({ changed: true });
  });
  await page.waitForTimeout(300);
  await click(page, '[data-act="tab"][data-tab="closet"]'); await settle(page);
  await click(page, '[data-act="toggleFlag"][data-flag="archived"]'); await settle(page);
  await click(page, '.gcard[data-id="g01"]'); await settle(page);
  if (!(await sr(page, "return root.querySelector('[data-section=lifecycle-badge]')?.textContent === 'Stored'"))) fail(`garment ${mode}: Stored badge`);
  if ((await sr(page, "return root.querySelectorAll('[data-section=care-icons] svg').length")) !== 5) fail(`garment ${mode}: care icons`);
  await shot(page, `garment-top-390-${mode}`);
  await click(page, '[data-act="toggleMenu"]'); await settle(page);
  await shot(page, `garment-status-menu-390-${mode}`);
  await click(page, '[data-act="toggleMenu"]'); await settle(page);
  await click(page, '[data-act="editDesc"]'); await settle(page);
  await sr(page, "root.querySelector('[data-section=garment-structured]').scrollIntoView({ block: 'start' })");
  await page.waitForTimeout(150);
  await noHScroll(page, `garment ${mode} pickers`);
  await shot(page, `garment-pickers-390-${mode}`);
  await sr(page, "root.querySelector('[data-section=rv-shape]').scrollIntoView({ block: 'start' })");
  await page.waitForTimeout(150);
  await shot(page, `garment-shape-390-${mode}`);
  if (await page.evaluate(() => window.__xss)) fail(`garment ${mode}: XSS executed`);
  if (errors.length) fail(`garment ${mode}: errors ${errors.join(" | ")}`);
  await context.close();
}

await browser.close();
if (failures.length) { console.error(`${failures.length} failure(s)`); process.exit(1); }
console.log("Panel smoke test passed (phone 390x844 + wide 1280x800, wardrobe on/off)");
