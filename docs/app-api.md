# Laundry Hub app API (api_version 1)

The contract a second client, such as the `laundry-hub-ios` app, builds against. Everything goes
through Home Assistant: the app logs in to HA (OAuth, as the HA companion app does), opens
HA's websocket (`/api/websocket`) and sends Laundry Hub commands on it. HA stays the only
source of truth; the sidebar panel uses the same commands.

- Available from integration **0.2.3**.
- `api_version` changes only when a field or command is **removed or renamed**. Adding
  fields, commands or capabilities never bumps it, so clients must ignore unknown fields.
  See **Compatibility** below.
- Errors use HA's websocket error format: `{"success": false, "error": {"code", "message"}}`.
  Codes the app should handle: `unauthorized`, `conflict` (with extra fields, see below),
  `not_loaded`, `unknown_garment`, `invalid_format`, `no_owner_mapping`, `owner_not_allowed`,
  `tag_not_yours`, `tag_not_enrolled` and `invalid_action`, plus the validation codes listed
  per command.

## Compatibility (0.2.6)

Policy:

- **`api_version`** is the server's preferred API version. It is bumped **only** when a
  field or command is removed or renamed. Additions (fields, commands, capabilities, error
  codes) **never** bump it.
- **`api_versions_supported`** lists every API version this server can still serve
  (currently `[1]`). When version 2 arrives, the server keeps serving 1 for a while, so
  older apps keep working.
- **`min_client`** is the lowest app build the server accepts (starts at `1`). It is raised
  **only** when a server change would break older builds; adding things never raises it.

Clients may say hello once after connecting (optional; the panel and older apps never do):

```json
{"type": "laundry_hub/hello", "client_api_versions": [1], "client_build": 42}
→ {"compatible": true, "reason": null, "api_version": 1,
   "min_client": 1, "api_versions_supported": [1]}
```

- `reason` is `client_too_old` (the build is below `min_client`, or the app only speaks
  versions the server no longer serves), `server_too_old` (the app only speaks newer
  versions), or `null`.
- `api_version` is the newest version both sides support. When incompatible, it's the
  server's preferred one.
- Both fields are optional; without `client_api_versions` the server assumes `[1]`.
- On `client_too_old`, ask the user to update the app. On `server_too_old`, ask them to update
  the Laundry Hub integration. `api_info` carries the same `min_client` and
  `api_versions_supported`, so a client can also decide on its own.

## Roles and access

| Who | When | Can |
|---|---|---|
| **admin** (HA administrator) | always | everything (what the panel does) |
| **member** (any other HA user) | only when Configure → **App access** is *Household* | read their own owner's garments (and all zones), phone-tap, **enrol a garment for themselves from a tag they just tapped** (0.2.4), edit their own garments' name, notes, photos, size and wear_for, and **use the purchase cards assigned to them** (0.2.6) |

With App access set to *Admins only* (the default), a member gets `unauthorized` for every
command, and 401/404 from the photo endpoints.

A member's **owner** is a `person` entity: the one chosen for their HA user under App access →
people. Otherwise it's the person linked to their HA user in Settings → People. A member without
an owner sees no garments.

Admin only, even with *Household*:

- deleting garments, zones, bulk reassign and set-field, location changes outside phone taps;
- unknown-tag dismissal and the unknown-tag list;
- URL import;
- manual AI describe and re-describe, `garment/describe_fields` and `garment/reset_field`
  (admin-only from 0.2.4);
- brand, purchase details and uniform;
- purchase emails and store settings; assigning cards, quantity, split and merge;
- purchase cards that aren't assigned to the member (or matched to their garments);
- other owners' garments.

**AI descriptions for members (0.2.4):** when a member adds the first photo to their own
garment, the automatic description runs, exactly as when an admin adds it in the panel. It runs
server-side, with the AI Task entity chosen in Laundry Hub's settings, not as the member.

**Member enrolment (0.2.4, capability `member_enroll`):**

1. The member taps the new tag with their phone (`tap`, no action). The answer has
   `"known": false, "can_enroll": true, "owner": "<their person>"`.
2. The member calls `garment/create` with `uid` (that tag), `name`, `wash_bin`, `dry_type` and
   optionally `notes`. `owner` may be left out or set to their own owner; it is forced to it.
3. Photos, size and wear_for follow with the usual commands (`photo/upload`, `garment/wardrobe`).

Rules:

- A member may enrol only the unknown tag they tapped last, with their own phone, within
  30 minutes. A station tap of that tag hands it back to the admins.
- A member sees only that one unknown tag in `data` and `changes`, never the household list.
- Enrolling removes the tag from the unknown list, as for admins.
- `location`, `brand`, purchase, uniform and lifecycle are admin-only (`unauthorized`).
- Errors:
  - `no_owner_mapping`: the member's HA user isn't linked to a person.
  - `owner_not_allowed`: another owner was given.
  - `tag_not_yours`: not the member's recent phone tap.

**Purchase cards for members (0.2.6, capabilities `purchase_assign`, `purchase_groups`):**

- An admin assigns a card to an owner (`purchases/assign`). A member sees only cards
  assigned to their owner (plus cards already matched to their garments), in `data`,
  `changes` and the photo endpoints. This replaces the 0.2.4 rule that members never see
  cards.
- A member may `purchases/match` an assigned card to one of their own garments (to make a
  garment from it: enrol the tag with `garment/create`, then match), and `purchases/dismiss`
  it (with `not_clothing` too). Other cards and other garments get `unauthorized`.
- A card that stops being assigned to the member comes back in `changes` under `deleted`.

## Garments without a tag (0.2.8, capability `untagged_garments`)

A garment no longer needs an NFC tag. Every garment has always had its own `id` (a ULID),
independent of its tags; `uids` may now be empty. Nothing about existing garments changes
(ids, tags, photos, history), and every command still accepts a tag UID wherever it takes a
`garment_id`; answers carry the `id` as well.

New garment fields (additive):

- `tagged`: `false` when `uids` is empty.
- `state_source`: `"tap"` (a station or phone tap) or `"manual"`; `state_updated`: when.
- `state_confidence`: how far to trust the laundry state, 0..1. Tagged garments: 1.
  Untagged: 1 for 2 days after a manual update, fading to 0.25 at 30 days; 0.5 if never
  set. Use it to weigh an untagged garment's state.

An untagged garment's `location` is `null` (no station has seen it): `state: "put_away"`
with `location: null` means "clean, somewhere". It's never `missing`, and it's left out of
the closet, in-wash and drying counts and the bin sensors.

Commands:

- `garment/create` without `uid` (or `uid: null`) creates an untagged garment. `location`
  must then be empty (`untagged_location`). Members may do this for themselves (owner
  forced).
- `garment/manual_state {garment_id, action}` (own): `to_laundry` → in the wash,
  `put_away` → clean and put away. Untagged garments only (`garment_has_tag`).
- `garment/attach_tag {garment_id, uid?, replace?, move?}` (own):
  - With `uid`: attach that tag now. A tag on another garment → `tag_in_use` (the message
    names it); send `move: true` to move it here (the other garment may become untagged).
  - Without `uid`: the next **unknown** tap, at any station or from the app, within
    **2 minutes** links to this garment → `{linked: false, waiting_until}`. `data.link` is
    `{garment_id, replace, expires}` while waiting (members see only their own). A phone
    `tap` that completes it answers `{known: true, linked: true, garment, …}`.
  - `replace: true` removes the garment's current tags first (a lost tag).
- `garment/attach_cancel {garment_id}` (own): stop waiting.
- `garment/remove_tag {garment_id, uid?}` (own): remove one tag, or all (back to untagged;
  history is kept).
- `unknown/link_candidates {uid?}` (read): untagged garments to link an unknown tag to, the
  tapper's own garments first, then the newest. Members get only their own.

Members may attach a tag they just tapped with their phone (or one already on another of
their own garments) to their own garments; anyone else's tag or garment → `unauthorized`.

## Wears (0.2.8, capability `wear_log`)

"Wore it" works on every garment, tagged or not. Garment fields (additive):

- `wear_count`: how many wears are in the log; `last_worn`: ISO time of the latest, or
  `null`.
- `worn_since`: set by a wear, `null` again once the garment's laundry state next changes
  (a tap, or a manual To laundry / Clean). A wear never changes `state` itself.

The wear log is stored per garment as a list of entries. The shape is fixed so that later
versions only add fields or sources, never migrate:

```json
{"id": "01JD…", "at": "2026-11-29T08:10:00+00:00", "source": "manual"}
{"id": "01JD…", "at": "2026-11-29T08:10:00+00:00", "source": "station", "station": "closet_1"}
```

- `id`: a ULID, the handle for undo and (later) edits.
- `at`: when it was worn (ISO 8601, UTC).
- `source`: `manual` ("Wore it"), or `station` (0.3.0) with `station`: the closet, pile
  or laundry station that logged it (`laundry` for an untapped grab).
- Unknown keys must be ignored; entries without `at` are skipped by the server.

Commands:

- `garment/wear {garment_id}` (own) → `{wear, garment}`.
- `garment/wear_undo {garment_id, wear_id}` (own) → the garment. Only `manual` entries;
  anything else → `unknown_wear`. The panel offers Undo on its toast for 10 s; the server
  itself has no time limit.

## Outings, the pile and fit (0.3.0, capabilities `wear_tracking`, `fit`)

### States and outings

`state` may now be `wearing`: taken out of the closet. Clients that don't know it should
show it as "Out". New garment fields (additive):

- `out`: `null`, or `{since, pile, wear_logged}` while `state` is `wearing`. `pile: true`
  means "out, could wear again" (on a pile station, or the phone's `out` action).
  `location` is the pile station's id while it's on the pile, otherwise `null`.
- `wash_count`: times it went into the wash. `cost_per_wear`: purchase price / wears
  (`null` without a price or a wear).

How wears are logged (one per outing, never two):

- A tap at the closet it's put away in starts an outing (`wearing`). A second tap within 60 s
  of putting it away is just a repeat.
- Back at a closet within 4 h: no wear (tried on, packed).
- A laundry tap while out, or still out after 4 h: one `station` wear, dated when it left.
- A laundry tap of a garment that's still "in the closet": an untapped grab, one wear.
- "Wore it" during an outing *is* that outing's wear: a second call answers the same entry
  with `"already": true`.
- Pile stations (`station_roles` option, e.g. `{"closet_2": "pile"}`): at most one wear a day
  and three per out period.

### Phone actions

`tap … action` also accepts `wore` (log a wear now), `wearing` (taken out) and `out` (out,
could wear again; logs the wear if it came straight from the closet). The answer's
`event_type` is `wore`, `wearing` or `pile`.

### Fit

Garment fields (additive):

- `fit_question`: `null` or `{asked_at, kind, reason, stage, text, length_label}`.
  `stage` is `tightness` (5 steps), `details` (optional length and look & feel) or
  `still_fits` (children's yes/no). Show `text` as is: it's neutral and never mentions
  weight.
- `fit_hints`: e.g. `["shrinkage"]`. `retire_suggested`: two extreme ratings in a row; a
  suggestion only, nothing happens on its own. `length_label`: `inseam`, `hem`, `sleeves`
  or `length`.
- `fit`: `{score, confidence}` **only** when that person turned on "Show fit scores".

Commands:

- `fit/answer {garment_id, tightness?, length?, look?, still_fits?}` (own). `tightness`
  and `length` are -2..2 (0 = just right; negative = tight/short), `look` is 1..5.
  Returns `{hints, retire_suggested, follow_up, garment}`. `follow_up: true` means show
  the details card.
- `fit/skip {garment_id}` (own), `fit/retire_dismiss {garment_id}` (own).
- `fit/pause {owner?}` (read; members: their own) → `{paused_until, owner}`. 30 days.
- `owner/settings {owner?, fit_enabled?, child?, show_fit_scores?, weight_entity?,
  measurements?, notify?, pile_reminder?}` (read; members: their own person only) → the
  person's settings. `measurements` keys: `chest`, `waist`, `hips`, `inseam`, `height`
  (cm). `pile_reminder` is `{enabled, time: "HH:MM"}`. Turning `child` on clears
  `weight_entity`.
- `garment/pile_action {garment_id, action: "closet"|"laundry"}` (own): an out garment back
  to its closet or to the laundry; `not_out` if it isn't out.
- `garment/standby {garment_id}` (own; 0.3.20, capability `standby_manual`) →
  `{garment}`: on the standby pile by hand, tagged or not (like the phone's `out` action). Taken
  from a closet it logs one wear; already out it only sets `out.pile`. `invalid_action` for a
  garment that isn't active.
- `garment/structured {garment_id, review}` (own; 0.3.29, capability `garment_structured`) →
  `{garment}`: the purchase review's pickers on a garment's page. `review` has the shape of
  `purchases/new_garment`'s `review` (checked the same way, `invalid_review_value` naming the
  field). Only the sections that differ from the garment's `structured` are saved (and locked);
  an emptied section clears what it held (colors, materials, care symbols and the care text they
  wrote, a Fit & shape row). Members may change only the size of their own garments; any other
  change is `forbidden`. Each garment's view (Wardrobe on) has `structured`: its values as the
  pickers hold them (`kind`, `size`, `colors`, `pattern`, `materials`, `shape`,
  `care_symbols`), every section valid, so saving it unchanged changes nothing.
- 0.3.20 (`closet_people`): `garment/pile_action` with `closet` puts the garment back in the
  closet it came out of; when that isn't known (or was deleted), in the owner's default closet;
  else the first closet (tagged) or no closet (untagged).

Questions are asked at the tap-out moment: after the first wear, when the 14-day weight
average drifts 3 % or more, or 6 months after the last answer (children: "Still fits?"
every 3 months, never weight). At most 1 a day and 3 a week per person, opt-in, with Skip
and Pause. **Privacy:** weight, measurements and fit answers never leave Home Assistant:
not sent to the AI provider, not in notifications, redacted from diagnostics. Members only
ever see their own person's settings.

### Attach sessions

One link session at a time. `garment/attach_tag` without `uid` while someone else's session
is open → `link_busy` ("Alex is linking a tag — try again in 90s", placeholders `name` and
`seconds`). The same person restarting their own session is fine. The answer and `data.link`
include `by` (the starter's name); members see someone else's session with `garment_id:
null`.

## Suggestions, "Still want this?" and stats (0.3.1, capabilities `suggestions`, `donate_sell`)

Both capabilities need the wardrobe on.

### Days

Each person's `schedule` (in `owners[...]` and `owner/settings`):

```json
{"source": "schedule", "calendar": null,
 "week": {"mon": "work", "tue": "work", "wed": "work", "thu": "work", "fri": "work",
          "sat": "off", "sun": "off"},
 "rotation": {"anchor": "2026-11-30", "pattern": ["uniform", "off", "off"]},
 "shift_start": "07:00", "shift_hours": 12, "evening": "21:00", "uniform": true,
 "deliver": "before_shift", "morning": "07:00",
 "overrides": {"2026-12-24": "away"}}
```

- `source`: `schedule` (rotation if set, else `week`), `calendar` (event titles: "shift",
  "work"… → work, or uniform with `uniform: true`; "DMAT", "deployment", "travel",
  "vacation"… → away) or `inferred` (from what was worn on that weekday).
- Day types: `work`, `off`, `uniform`, `away`. `deliver`: `off`, `morning`,
  `before_shift` (an hour before `shift_start`, or the calendar event's start).
- `owner/settings {schedule: {...}}` merges: send only what changes. In `overrides`, a
  `null` value removes that day.

### Suggestions

- `suggest/get {owner?, context?: "auto"|"work"|"off"|"uniform"|"occasion"|"athletic",
  refresh?: true}` (read; members: their own). 0.3.5: the weather is the forecast for the
  next 12 hours (pushes: the shift, or the morning to 21:00). `weather` adds `high_c`,
  `low_c`, `precip_chance`, `wind_kmh`, `layer`, `source` (`forecast`|`current`) and
  `window`. The latest answer per person survives restarts and is regenerated (local
  ranking) after midnight, a day-type change or a forecast change that changes the clothes;
  `refreshed_because` says which. 0.3.6: `window_label` names the hours used ("Shift
  06:30–06:30 from calendar", "Shift 07:00–07:00 shift length", "Day 07:05–21:00", "Next
  12 hours"). A calendar work event's own start and end set the shift; `shift_length` is the
  fallback. 0.3.25: those regenerations, and `outfit_card` making a missing or stale
  answer, use the person's own hours like the push (the shift, else the day) while at least
  2 of them are left, else the next 12 hours; `suggest/get` on demand still uses the next 12
  hours. `data.weather` is `{entity, name, available, hourly, twice_daily, daily,
  recommended}` (with no entity chosen, `recommended` is a suggestion). 0.3.30
  (capability `weather_units`): `data.units` is `{temperature: "°F"|"°C", wind_speed:
  "mph"|"km/h"}`, the units Home Assistant shows weather in; `weather` stays in °C and km/h,
  so convert for display only. Without the capability, show °C and km/h. Returns →

```json
{"owner": "person.heather", "date": "2026-11-30", "day_type": "uniform",
 "context": "uniform", "weather": {"temperature_c": 4.0, "condition": "rainy",
 "warmth": 5, "rain": true}, "anchor": null,
 "outfits": [{"id": "3f2a…", "garment_ids": ["01J…", "01J…"], "source": "ai",
              "wildcard": false, "note": "Warm and dry", "score": 1.42}],
 "generated_at": "…"}
```

  `source` is `ai` or `local`; one outfit may be the `wildcard`. `anchor` is the garment
  just tapped out (every outfit includes it). `refresh: false` returns the latest one
  without recomputing. `data.suggestions` holds the latest per person.
- `suggest/respond {owner?, outfit_id, response: "wear"|"skip"}` (read) → `{outfit}`.
  Skip adds 1 to each garment's `skip_count`; wear only marks it chosen (taps log wears).
  `unknown_outfit` if it's no longer the latest.

Garment fields (wardrobe on): `skip_count`, `last_suggested`, `still_want`
(`null` or `{asked_at, skips, eligible_days}`), `listing` (`null` or
`{title, text, price, currency, method: "ai"|"local"}`), `sale_price`,
`lifecycle_changed`.

### Keep, store, donate, sell

- `garment/still_want {garment_id, choice: "keep"|"store"|"donate"|"sell"}` (own) →
  `{garment}`. Sell writes a listing and sets `for_sale`.
- `garment/lifecycle {garment_id, lifecycle: "active"|"stored"|"for_sale"|"sold"|"donated"}`
  (own) → `{garment}`. **Sold and donated free the garment's tags** (`uids` becomes `[]`).
- `garment/listing {garment_id}` (own) → `{listing}`: write or rewrite it.

### Stats

- `stats/get {owner?}` (read) and `data.stats[owner]`:
  `{garments, worn_90d, unworn_90d, worn_90d_pct, unworn_ids, most_worn,
  best_cost_per_wear}`. Uniforms and non-active garments aren't counted.
- Sensors: `sensor.laundry_hub_<person>_worn_90d_pct` and
  `sensor.laundry_hub_<person>_unworn_90d`.

The AI only ever sees garment names and descriptions for combinations and listings: no
photos, fit answers, weight or measurements.

## Try-ons and returns (0.3.2, capability `tryons`)

A try-on (`data.tryons[owner].items` / `tried_in_store`, and `tryon/list`):

```json
{"id": "01J…", "owner": "person.heather", "at": "…", "source": "card",
 "card_id": "c1", "garment_id": null, "store": "Old Navy", "store_key": "old_navy",
 "order_ref": "ON-99812", "name": "Wow Jeans", "brand": "Old Navy", "size": "M",
 "price": 34.99, "currency": "USD", "photo": null, "product_url": null,
 "outcome": "returning", "reasons": ["too_small"], "reason_labels": ["Too small"],
 "note": null, "returned_at": null, "refund": null, "reminded_at": null}
```

- `source`: `card`, `garment` or `in_store`. `outcome`: `returning`, `returned`,
  `refunded` (`refund: {amount, currency, at}`), `kept`, `not_bought`.
- Reasons: `too_small`, `too_big`, `too_short`, `too_long`, `fit`, `quality`, `colour`,
  `not_as_pictured`, `changed_mind`, `other` (max 5).
- `tryon/list {owner?}` (read) → `{items, tried_in_store, count, waiting_refund, refunded,
  overdue, size_notes}`. `size_notes`: `{brand: [{size, outcome, reasons, name}]}`.
- `tryon/from_card {card_id, reasons?, note?}` (purchase) → `{tryon, card}`. The card is
  archived.
- `garment/returned {garment_id, reasons?, note?}` (own) → `{tryon, garment}`.
  Lifecycle becomes `returned` (new value) and the tags are freed.
- `tryon/update {tryon_id, outcome?, reasons?, note?, size?}`, `tryon/delete {tryon_id}`
  (members: their own).
- `tryon/add {owner?, store?, name?, brand?, size?, price?, currency?,
  outcome: "not_bought"|"kept", reasons?, note?}` (read) → `{tryon, garment}`. `kept`
  also creates an untagged garment.
- `tryon/read_label {owner?, content_type, data}` (read; base64 photo) →
  `{brand, name, size, price, material, care, tried_before, size_notes}`. Needs an AI Task
  entity (`ai_not_configured`). The photo is deleted right after the read.

Card and garment fields (wardrobe on): `tried_before` (`null` or
`{tryon_id, at, size, outcome, reasons}`); cards add `tryon_id`, garments add `tryon`
(`{id, outcome, reasons}`).

Return and refund emails are matched by store and order number only: they never create
cards.

## Smart add (0.3.4, capability `smart_add`)

Adding by link, screenshot or photos. Members add for themselves (the owner is forced);
admins pass `owner` or get the smart default (the person adding, or the size line's
person). A preview is kept for 30 minutes and nothing is saved until `import/save`.

- `import/preview {url, size?, owner?}` (read) → a preview:

```json
{"token": "01J…", "method": "store_data", "method_label": "Read from store data",
 "name": "Ferrosi Pants", "brand": "Outdoor Research",
 "size": {"label": "M", "system": "other"}, "sizes": ["S", "M", "L"], "size_needed": false,
 "purchase": {"store": "shop.example.com", "price": 99.0, "currency": "USD",
              "product_url": "https://shop.example.com/products/ferrosi-pants?variant=112",
              "source": "url"},
 "colors": [{"name": "black", "hex": "#1C1B19"}], "material": ["nylon"],
 "care": "Machine wash cold. Tumble dry low.",
 "styling_notes": "Cuffed at the ankle with a tucked tee",
 "styled_with": ["fitted tee", "wide-leg trousers"],
 "related_items": [{"name": "Ferrosi Hoodie", "url": "…", "image": "…", "price": 129.0,
                    "currency": null, "kind": "similar", "owned_like": null}],
 "duplicates": {"count": 3, "text": "You have 3 black trousers", "garment_ids": ["…"]},
 "owner": "person.heather", "images": ["/api/laundry_hub/photos/pending/…/0?authSig=…"]}
```

  `method`: `store_data` (Shopify `.js`/`.json`, JSON-LD, Open Graph), `ai_text` (the
  page's text read by AI), `ai_screenshot`, `ai_photo`. When the store blocks reading:
  error `import_needs_screenshot`, so offer `import/screenshot`. Tracking parameters are
  removed from every stored link.
- `import/screenshot {content_type, data, url?, owner?}` (read; base64) → a preview.
- `garment/from_photos {photos: [{content_type, data}] (1–3), owner?}` (read) → a preview
  (`type`, `subtype` added). Only the first photo is kept.
- `import/save {token, garment_id?, owner?, edits?, fields?, images?}` (read; own garment
  when `garment_id` is given) → the garment. Without `garment_id` a new untagged garment
  is created. `edits`: `name, brand, size, color, material, care, store, price` replace what
  was read.
- `garment/refresh_from_link {garment_id}` (own) → `{filled: [...], method, garment}`.
  Re-reads `purchase.product_url`, fills only empty fields and never touches fields the
  user edited. `no_link` if there's no link.
- `garment/drafts {action: "list"|"create"|"edit"|"keep"|"discard", photos?,
  garment_ids?, edits?, owner?}` (read) → `{drafts, count, action, done}` (0.3.5: `edit`,
  `edits` on `keep`, `count`/`action`/`done`, the `draft` block).
  - `create`: up to 20 photos become drafts (`lifecycle: "draft"`), each read like
    `garment/from_photos`. `done` lists the new ids.
  - `edit`: `edits` (`name, brand, size, color, material, care, type, subtype, wash_bin,
    dry_type`, and `owner` for admins only: members get `owner_not_allowed`) on
    `garment_ids`; they stay drafts.
  - `keep`: optional `edits` first, then they become normal untagged garments.
    `discard`: deleted with their photos.
  - Each draft is a full garment view (signed `photo_urls` with `thumb`/`full`, `brand`,
    `size`, `description` with `type`/`subtype`/`colors`/`material`, `care`, `owner`) plus
    `draft: {created, read_by: "ai"|"none", fields_read: [...], duplicates}`, oldest first.
    Members get their own; admins all, or one person's with `owner`.
  - Drafts are never in `data.garments` or `changes`. `data.drafts` has the same views.
- `purchases/new_garment {card_id}` (purchase) → the garment. It's matched to the card (whose
  size, colour, price and order date win) and, if the card has a product link, the link fills
  in photos, material, care, styling and related items.
  0.3.7: `care: "accept"` (default) | `"later"` | `{wash_bin, dry_type}`. It never needs a
  bin; see "Care suggestions".

Garment fields (wardrobe on): `care`, `styling_notes`, `styled_with`, `related_items`
(each with `owned_like`), `styled_owned` (`[{descriptor, id, name}]`: "You already own
wide-leg trousers"). Suggested outfits gain `styled: true` (and the note "Styled like the
store photos") when they follow the store's styling.

## Care suggestions (0.3.7, capability `care_suggest`)

Purchase cards (and the app's swipe queue) never need a wash bin or dry type. Every garment
view gains:

- `care_status`: `"confirmed"` (also every garment from before 0.3.7) or `"to_confirm"`.
- `care_suggestion`: `null` or `{wash_bin, dry_type, confidence (0–1), source:
  "rule"|"ai"|"local"|"default", reasons: [...], label: "Darks · Hang rod", asked?}`.
  While `to_confirm`, the garment's own `wash_bin`/`dry_type` already hold the suggestion, so
  sorting works. Show "(suggested)" next to them.

Commands:

- `purchases/new_garment {card_id, care?}`: `"accept"` confirms if `confidence >= 0.75`,
  otherwise the garment is `to_confirm`. `"later"` is always `to_confirm`.
  `{wash_bin, dry_type}` confirms (and teaches a rule if it differs from the suggestion).
- `care/confirm {garment_id, wash_bin?, dry_type?}` (own) → `{garment, rule}`. Without bins
  it confirms the suggestion. With changes it learns a rule (`rule.text`: "red cotton
  t-shirt → Reds · Hang rod"), otherwise `rule` is `null`. Call it when a `to_confirm`
  garment is opened and the user answers "Darks · Hang rod — right?".
- `care/bulk_confirm {items?: [{garment_id, wash_bin?, dry_type?}], accept_high?, owner?}`
  (read; items must be own garments) → `{done: [ids], rules_learned, to_confirm: [garment
  views]}`. `accept_high` accepts every suggestion with `confidence >= 0.75` (members: their
  own; admins: all, or one person's with `owner`).
- `care/suggest {garment_id}` (own) → `{garment}`: a new suggestion, which leaves it
  `to_confirm`.
- `care/rules` (read) → `{rules: [{id, key: {color, material, kind}, wash_bin, dry_type,
  uses, example, created, updated, text}]}`. Household-wide.
- `care/rule_delete {rule_id}` (admin) → `{rules}`. `unknown_rule` if it's gone.

Phone taps: while `to_confirm`, `available_actions` offers `in_wash:<every bin>`. Choosing
another bin than the suggestion confirms it and learns a rule. The phone notification then
offers Undo (`LH_CARE|<id>|undo`). A station tap sends "… — right?" with Yes / Change once.
**Privacy:** the AI receives only name, brand, type, colours, material, care text and the bin
and dry-type names: never photos, size, fit, weight or measurements.

## Washer settings, the washer and loads (0.3.8, capabilities `wash_settings`, `washer_link`, `loads`, `care_fields`)

**Care, one field at a time (`care_fields`):** garment views gain
`care_confirmed: {wash_bin: bool, dry_type: bool}`. `care/confirm` takes
`fields: ["wash_bin"]` or `["dry_type"]` (default both); `care_status` becomes
`"confirmed"` once both are. A phone tap into another bin confirms only `wash_bin`.

**Settings:** every zone in `data.wash_bins` / `data.dry_types` gains `settings` and a
one-line `summary`.
- Wash bins: `{cycle, water_temperature: tap_cold|cold|warm|hot|extra_hot, spin:
  no_spin|extra_low|low|medium|high|extra_high, soil: extra_light|light|normal|heavy|extra_heavy,
  detergent: none|less|standard|extra, softener: none|less|standard|extra, bubble_soak,
  extra_rinse, wrinkle_prevent, cycle_minutes, notes}`.
- Dry types: `{method: machine|hang|flat|drip, cycle, heat: none|low|medium|high, dryness:
  damp|less|normal|more|very, minutes, instructions}`.
- `zone/settings {zone_id, settings}` (admin) → the zone. Send only what changes; `null` goes
  back to the default. `invalid_setting` for an unknown key or value.

**Plan:** `load/plan {wash_bin}` (read) →

```json
{"wash_bin": "…", "name": "Darks", "count": 12, "wash": {…}, "wash_summary": "Normal · Cold · Medium spin · Detergent standard",
 "notes": "Inside out; wash with like colors", "cycle_minutes": 60, "suggested": 1, "combo": true,
 "machine": {"count": 9, "garments": [ref], "heat": "low", "dryness": "normal", "minutes": 60,
             "label": "Low, Normal dry", "reason": "Low because of the Black leggings",
             "text": "Dry in machine: 9 (Low, Normal dry)"},
 "take_out": {"count": 3, "label": "hang 2, lay flat 1", "text": "Take out before drying: 3 — hang 2, lay flat 1",
              "groups": [{"dry_type": "…", "name": "Hang rod", "method": "hang", "instructions": "…", "count": 2, "garments": [ref]}]}}
```

  `ref` is `{id, name, owner, dry_type, photo, photo_url, suggested}`. `suggested` means the
  dry type isn't confirmed yet. `heat`/`dryness` are the gentlest among the machine-dry
  garments' dry types. Members get only their own garments in the lists (counts stay
  household-wide) and no `reason`.

**Loads (one at a time):**
- `load/start {wash_bin}` (tap) → `{load}`. `load_running`, `empty_bin`. With a linked washer it
  puts the bin's settings on the machine first (if `apply_settings`, and only while it isn't
  running) and starts it remotely only if `remote_start` is on and the machine allows remote
  control.
- `load/done {step: "wash"|"all"}` (tap) → `{load}`. `wash` = the wash phase is over (take out
  the air-dry garments); `all` = the load is done. `no_load`.
- `load/cancel` (tap) → `{load: null}`. Garment states are left as they are.
- `data.load` (and the answers above): `{id, wash_bin, name, mode: manual|device|power, combo,
  phase: washing|drying|done, started, wash_ends, ends, finished, dry: {heat, dryness, minutes,
  label, reason}, applied: [{role, value}], machine: [ref], take_out: [ref], take_out_text,
  status}`. Members also get `machine_count`/`take_out_count`, and `take_out_text: null`.
- After the wash phase, take-out garments are `drying` (with their dry type). When the load
  ends, machine-dried garments are `put_away` with `location: "laundry"`: clean, not put away
  yet. History entries say `station: "load"`, `event: "clean"`; `state_source: "load"`. With a
  separate dryer (`combo: false`) machine-dry garments are `drying` between the washer and
  the dryer.

**Washer link (admin):**
- `washer/devices` → `{devices: [{id, name, manufacturer, model, profile}]}`.
- `washer/detect {device_id}` → `{profile, profile_name, status_only, roles: {role: entity_id|null},
  candidates: {role: [...]}, combo, device, entities: [{entity_id, name, options}]}` (nothing saved).
- `washer/config {mode?, device_id?, roles?, combo?, apply_settings?, remote_start?,
  power_entity?, power_threshold?}` → the config. With no fields it just reads. A new
  `device_id` fills roles from detection. `roles` merges (`null` clears one role).
- Roles: `machine_state, job_state, completion_time, time_remaining, progress, power,
  remote_control, water_temperature, spin, soil, detergent, softener, bubble_soak,
  extra_rinse, wrinkle_prevent, dry_heat, dry_level, dry_time, start`.
- `data.washer` is the config plus `role_labels` and `status: {running, phase, job, ends}`.
  Members get only `{mode, combo, status, profile_name}`.

## Pause, offline fallback, clean to put away (0.3.9, capabilities `washer_pause`, `washer_fallback`, `clean_to_put_away`)

- `load/pause {resume?: bool}` (tap) → `{load}`. Pauses the linked washer, or resumes it with `resume: true` (admins with remote start on, from 0.3.14).
  - `cant_pause` unless the washer is linked, its remote control is on and it's running (or paused, for resume).
  - `data.load` and `data.washer` gain `can_pause` and `can_resume`; `data.load` gains `paused`. Show the buttons only when these are true. Never pause automatically.
- **Offline fallback:** after 10 minutes with every mapped washer entity unavailable, `data.washer.mode` becomes `manual`.
  - `data.washer` then carries `fallback: {since, previous_mode, device_name, device_id}`, `offline_text: "Washer not connected — settings shown as instructions"` (show it as a banner) and `redetect: {devices: [...], power_sensors: [{entity_id, name}]}`.
  - Re-detect with `washer/config {device_id}` or `washer/config {mode: "power", power_entity}`. Any change to mode, device or roles clears `fallback`.
- `load/plan` gains `instructions` (written steps: cycle, temperature, spin, soil, detergent, softener, options, dry, notes) and `offline`.
- Garment refs' `suggested` is now true while any of the garment's care is unconfirmed (it was the dry type only).
- **Try-on from an unassigned card (`tryon_assign`):** `tryon/from_card {card_id, owner?, reasons?, note?}`.
  - If the card has no owner, it's assigned first: to `owner` (admins), or to the acting person.
  - Members may only use themselves (`unauthorized`). An admin who isn't a household person must pass `owner` (`owner_needed`).
  - Assigned cards keep their owner.
  - `data.me` is the acting person's id (or `null`): preselect it in "Whose was this?".
- `owner/settings` and each `data.owners[...]` include `owner` (the person id the settings belong to).
- Stats sensors exist for every person who owns a garment: `sensor.laundry_hub_<slug>_worn_90d_pct`, `_unworn_90d`. `data.unowned_garments` counts active garments without an owner.
- **Clean, not put away:** garments with `state: "put_away"` and `location: "laundry"`. `sensor.laundry_hub_clean_to_put_away` gives the count, with attributes `garments` (names), `by_person` and `truncated`.

## Power meters and owners (0.3.10, capability `assign_unowned`)

- `washer/devices` also returns `power_sensors: [{entity_id, name, likely}]`: every live sensor in W or kW, likely washer meters first.
- `washer/config` takes `power_quiet_minutes` (1–60, default 5) and `power_dry_watts` (default 700), besides `power_threshold` (default 15 since 0.3.11; 5 before).
  - On a washer-dryer in power mode, a reading under the threshold after 15 minutes running, followed by at least `power_dry_watts` for 5 minutes, ends the wash phase. That sends the take-out list.
- `garment/assign_unowned {owner}` (admin) → `{updated}`: every active garment without an owner goes to that person.
- Matching a card with an `owner` to a garment without one sets the garment's owner. So does assigning a person to an already-matched card.
- `garment/create`: admins who don't send `owner` get themselves (the acting person). Send `owner: null` for none.

## Calibrate drying, undo, remote start (0.3.11, capabilities `calibrate_drying`, `care_undo`, `remote_start_admin`)

- `washer/calibrate {action: "start"|"cancel"|"from_load"|"apply"|"discard", watts?}` (admin) → the washer config.
  - `start` measures the next washer-dryer load in power mode (`calibrate_next`).
  - `from_load` measures the current or last load. `no_drying_seen` if it saw none.
  - Either way the proposal is `calibration: {median, suggested, idle_peak, suggested_threshold, minutes, from_spin_drop, load_id}`.
  - `apply` saves `suggested`, or `watts` if given, as `power_dry_watts`, and `suggested_threshold` (max(3 × idle peak, 15 W)) as `power_threshold`.
  - `washer/devices` `power_sensors` gain `span`; SPAN circuits come first.
  - A finished load has `drying_missed: true` when a washer-dryer in power mode never showed drying: offer "Calibrate from this load?".
- Tap results (`tap` with `source: "phone"`) include `event_id` and `learned: {event_id, previous_bin, wash_bin, rule_id}` when an in_wash tap into another bin taught a care rule; otherwise null.
- `care/undo_learned {garment_id, event_id?}` (own) → `{undone, garment}`. The previous bin comes back, the wash bin is unconfirmed again, and the rule that tap created is removed (or put back as it was). If another confirmation used it since, it stays with one use fewer. `unknown_event` if the event doesn't match.
- `load/start {wash_bin, confirm_remote_start?}`: the washer is started remotely only for an admin who sends `confirm_remote_start: true` (and with remote start enabled and allowed by the machine).
  - `data.washer.remote_start_allowed` is always false for members.
  - Members' loads still get the bin's settings applied.

## Power sensor picker (0.3.12, capability `power_candidates`)

- `washer/power_candidates` (admin) → `{sensors: [{entity_id, name, watts, source: "span"|"likely"|"other"}]}`.
  - Only live sensors with device class `power` in W or kW (`watts` converted to W).
  - SPAN circuits first, then likely washer meters, then the rest by name.
  - Show it as a picker with "None"; don't offer free text.
- `data.washer.power_candidates` carries the same list while `mode` is `power`.
- `washer/config {power_entity}` is validated: `invalid_power_sensor` for anything else; `null` clears it.
- Dry-type `summary` strings now join with " · " (e.g. "Medium · Normal dry · 60 min").
- `washer/devices` → `{devices: [{id, name, manufacturer, model, profile, integration, roles_filled, roles_total, combo}], reason, power_sensors}`.
  - `reason` explains an empty list: show it with a "Use Manual mode" action.
  - Show a spinner while the call runs.
- Suggested app layout, matching the panel:
  - the linked washer first, then mode (Manual / Power sensor / Linked washer, with a helper line), then options;
  - power fields only once a sensor is chosen;
  - "Put the bin's settings on the washer" and "Start it remotely" disabled with "Link a washer first" until linked;
  - remote start only when `remote_start_allowed`.

## Find washer and roles (0.3.13)

- `washer/devices` → `{devices, others, reason, power_sensors}`.
  - `devices` are candidates: a washer signal (a machine-state or job role, or washer/dryer in the model or entity ids) and at least 4 roles filled, sorted by `roles_filled`, the first with `best: true`.
  - `others` are the rest, offered under "Other devices (N)". Media players and Laundry Hub itself are never listed.
  - Each item adds `candidate`.
- `washer/detect` and the washer config (when linked) add:
  - `roles_text` ("14 of 19 roles filled · 5 not available on this washer");
  - `roles_filled` / `roles_total`;
  - `roles_missing` (role labels);
  - `roles_derived` (`[{role, from, label, text: "Calculated from Completion time"}]`).
- `washer/detect` entities' `name` is the friendly name, or "Washer · Start" for an entity without a name of its own. Show the entity id on a second line.
- Roles: one entity per role (`machine_state` and `job_state` may share). `washer/config {roles}` refuses a duplicate with `duplicate_role`.
- Plans' `machine` and loads' `dry` add `by_hand` and `hand_text` ("Set drying on the washer: Low · Less dry · 60 min") when a washer-dryer can't take drying settings. Show the steps; don't imply they were applied.

## Roles, Done I set it, resume, clean counts (0.3.14, capabilities `dry_set_by_hand`, `clean_counts`)

- `roles_text` now counts calculated roles apart: "14 of 19 roles filled · 1 calculated · 4 not available". `roles_missing` never includes a role listed in `roles_derived`.
- Time remaining takes a duration sensor only (device class `duration`, or unit `min`/`s`/`h`), never a timestamp. Completion time takes a timestamp only.
  - `washer/config {roles}` refuses the wrong kind with `invalid_role_entity`.
  - A saved Time remaining that points at a timestamp is dropped when read, and the role shows as calculated.
  - Saved duplicates and wrong kinds are removed from storage on the next `washer/config` save.
- `load/dry_set` (tap) → `{load}`: "Done, I set it" for drying set by hand. The load's `dry.hand_done` becomes `true`; hide the by-hand banner for that load. Refused with `nothing_to_set` when the load has no drying to set by hand.
- Resume is a remote start:
  - `can_resume` (washer and load) is true only while `remote_start_allowed`, and it's always false for members.
  - `load/pause {resume: true}` from a member is refused with `remote_start_admin`.
  - `can_pause` and pausing are unchanged for everyone.
  - The paused notification offers Resume only when the load's starter is an admin and remote start is on.
- `data.clean_to_put_away` → `{total, by_person: {person: count}}`. Members get only their own count. `sensor.laundry_hub_clean_to_put_away` stays.

## Progress flow (0.3.15, capability `flow`)

- Steps, defined once on the server (`flow.py`). Every active garment with a tracked state is in exactly one:

  | Step | Garment state |
  |---|---|
  | `standby` (Standby pile) | `wearing` (out, not in a bin), unless someone has it on now |
  | `bin` (Laundry bin) | `in_wash` (a wash bin or a washer load, queued or running) |
  | `drying` (Drying) | `drying` (dryer, hang rod, rack), or `put_away` at `location: "laundry"` (to put away) |
  | `closet` (Closet) | `put_away` anywhere else (a closet, or put away by hand) |
  | `untracked` | `new` (never tapped): not shown in the flow |
  | `wearing` (0.3.31, capability `flow_wearing`) | `wearing`, and someone has it on right now: not a step, not shown in the flow |

  Being worn (0.3.31) means, until local midnight: it's in the owner's pick (`wearing/set`); or,
  with no pick, it's out and in the outfit they chose with "Wear this"; or it was taken out today
  ("Wearing") after the last pick. Putting it on the pile ends it. A garment's `rev` moves when
  this changes, so `changes` carries it (at midnight too).

  Archived garments (`lifecycle` other than `active`, drafts included) aren't counted at all.
- `data.flow` → `{standby, bin, drying, drying_put_away, closet, untracked, wearing}` (`wearing` from 0.3.31) for the **requesting user's own garments**, admins included. `drying` includes `drying_put_away` (show it as "+N to put away"). `null` when the user isn't linked to a person.
- Each garment view adds `flow` (the step, `untracked`, or `null` when archived) and `to_put_away` (bool).
- `garment/list {state?: "standby"|"bin"|"drying"|"closet"|"untracked"|"wearing"}` (read) → `{state, garments, flow}`: the caller's own active garments, sorted by name, photo URLs signed. Without `state`, all of them. Admins also get only their own here.
- `out.pile` on a garment (0.3.31) is true exactly when it's out and not being worn, so "Out" and
  "Wearing" labels match the flow. `out.since` is when they put it on while it's worn.
- Counts change with taps and loads; they arrive with the usual `changed` push (re-read `data`).

## Purchase review, one card at a time (0.3.16)

The existing calls cover the review; two optional fields and one card field are new:

- `purchases/new_garment {card_id, owner?, size?, care?}`:
  - `owner` is the review's "Whose is it?" step. Admins send any person or `null` ("No owner"); members may only send themselves, or leave it out. When given, it wins over the card's owner. Left out, the card's owner is used, as before.
  - `size` sets the garment's size label (up to 20 characters).
  - `care` is unchanged: `"accept"`, `"later"`, or `{wash_bin, dry_type}`.
  - Each call adds one garment and matches one unit. A ×N card stays in To review until every unit is matched.
- "Tag it now" is the existing `garment/attach_tag {garment_id}` without `uid` (waits for the next unknown tap at a station or phone). "Wardrobe only" is just the `new_garment` call.
- Cards add `order_key`: equal for cards from one order (store + order number, else the email). Use it for "Next item in this order": the same card while `remaining > 0`, then other `status: "new"` cards with the same `order_key`.
- No card needs an owner before review.

### Review fields from the email (capability `purchase_prefill`)

- Each card adds `review_fields`: `{field: {value, source, ...}}` for the next unit to review. Fields the email didn't give are left out (show them blank).
  - `name`, `brand`, `color`, `material`, `care`, `quantity`: `source: "email"`.
  - `size`: `{value, label, system, cut, note, raw, source: "email"}`.
    - `value` is what the review shows ("L Tall", "32x30", "8.5 W").
    - `label`, `system` and `cut` are the closet's size format.
    - `raw` is the email's own text.
  - `wash_bin`, `dry_type`: `{value, source: "suggested", basis}`, with `basis` `"care"` / `"material"` (from the care or fabric text) or `"history"` (the owner's past choices for the same brand and kind of garment). Left out when there's nothing to go on ("Suggest for me").
  - A card with several units of different sizes (one product, two sizes in one order) gives each unit its own size and colour, in the order bought. History lines add `size` and `color`.
- `purchases/review_values {card_id, owner?}` (purchase policy) → `{card_id, owner, fields}`: the same, with wash bin and dry type suggested for that owner. Call it after the owner step. Members always get their own.
- `purchases/new_garment` adds `fields: {name?, brand?, color?, material?, care?}`: the values the user confirmed or edited, saved as set by the user.
  - Colour words map to the closet's colours, and fabric words to its materials.
  - `size` is normalized the same way ("L Tall" → L, letter, tall).
- Nothing finishes on its own: the user still picks Tag it now or Wardrobe only.

## `if_rev` on every write (0.3.17, capability `if_rev_all`)

- Every write now declares `if_rev` and `if_revs` (see "Optimistic writes" below). Before 0.3.17,
  28 writes added after 0.2.3 refused the key as unknown ("not a valid option at 'if_rev'"),
  among them `tryon/from_card` and `purchases/new_garment`. The full list is in
  `docs/releases/v0.3.17.md`.
- `if_rev_all` is always listed. Without it, send `if_rev` only to the writes that took it before.
- A `card_id` write checks the card's rev (`conflict` with `kind: "purchase"`); writes that name
  no record accept `if_rev` and ignore it.

## Structured review, suggestions and care symbols (0.3.18)

Capabilities `review_suggestions`, `structured_review` and `care_symbols` (wardrobe on), and
`purchase_reread` (purchase emails connected). Show the pickers only when `structured_review`
is listed; without it keep the plain text boxes of 0.3.16.

- `data` adds `review_vocabulary` (`null` with the wardrobe off), the choices every picker offers:
  - `kinds[]`: `{key, label, size_systems[], length, shape[]}`. `size_systems` is the order to offer
    (first = default) out of `letter`, `numeric`, `waist-inseam`, `shoe`, `one-size`, plus `other`
    ("as printed") always. `length: true` means offer Petite / Regular / Tall (letter and number
    sizes only). `shape[]` are the optional Fit & shape rows: `{key, label, choices[{value, label}]}`.
  - `size`: `letters[{value, label}]`, `numeric_us[]`, `regions` (US, UK, EU), `lengths[]`,
    `waist[]` and `inseam[]` (inches), `genders[]` (womens, mens, kids), `shoe_sizes{gender: []}`
    (women's to 15), `widths[{value, label, short}]` and `conversions` (US → UK/EU offsets for
    `numeric`, `womens`, `mens`; kids' shoes are US only).
  - `colors`: `max` (3), `families[{key, label, hex, shades[{key, label, hex}]}]`, `patterns[]`.
  - `materials`: `max` (4), `groups[{key, label, choices[{value, label}]}]`.
  - `care`: `groups[{key, label, hint}]`, `symbols[{code, group, row, label, word, detail, kind}]`
    (`kind`: `pick` = one per row, `add` = an add-on beside a pick, `never` = "Do not", which turns
    the rest of its row off) and `turns_off{code: [codes]}` (more codes a pick disables, such as
    hand wash turning the machine cycles off).
  - Labels are US English (Gray, Color). Stored keys are unchanged (`grey`, `multicolour`).
- Each purchase card adds `review_structured`:
  - `values{kind?, size?, colors?, materials?, shape?, care_symbols?}`, each `{value, source}`
    with `source` `email` or `name`, in the same shapes `review` takes below. Missing = blank.
  - `options{brand[], size[{label, value}], colors[{family, shade}], materials[], basis}`:
    tap-to-use suggestions from the owner's closet, same kind and brand first. A single-brand
    store's own brand (Lands' End, Old Navy...) comes first in `brand`.
- `review_fields.brand` may now have `source: "store"` (the store's house brand when the email
  prints none).
- `purchases/new_garment` adds `review`: `{kind?, size?, colors?, pattern?, materials?, shape?,
  care_symbols?}`.
  - `size`: `{system, label?, region?, length?, waist?, inseam?, gender?, width?}`.
    `letter` takes a letter label (XL, 2XL; XXL becomes 2XL); `numeric` a number and a region;
    `waist-inseam` whole inches; `shoe` a size from `shoe_sizes` (US) or a number (UK/EU), a
    gender and an optional width; `other` the size as printed (up to 20 characters).
  - `colors`: up to 3 `{family, shade?, name?}`, first = main; `name` keeps the store's name.
  - `materials`: up to 4 `{name, percent?}`; percentages for all or none, adding up to 100.
  - `care_symbols`: codes, one per row, none that contradict (`invalid_review_value` otherwise).
  - With `review.size`, the plain `size` is ignored. The garment's care text is written from
    the symbols, so "Suggest for me" bin and drying use them.
  - Errors: `invalid_review_value` with the field and a message to show.
- Garments add `details`: `{colors, materials, shape, care_symbols, v}` as picked; their `size`
  keeps `region`, `gender`, `width`, `waist`, `inseam`, `length` and `kind` when given.
- `purchases/reread {card_ids?}` (admin) → `{cards, found, messages, new_cards, updated_cards,
  error}`: reads those cards' emails again (by Message-ID) and fills fields still empty. Without
  `card_ids`, every card waiting for review. For cards whose color and size didn't come through.

## Closets and wash bins (0.3.19, capabilities `manage_closets`, `manage_bins`)

Both are always listed. Without them, closets are the fixed `closet_1` / `closet_2` and bins can
only be removed when unused.

- `data` adds `closets[]`: `{id, type: "closet", name, order, usage, station, rev, updated_at}`
  in display order. `usage` counts garments put away there (tagged or not). `station` is the tap
  station that puts garments there (`closet_1`, `closet_2` or null). Every closet id starts with
  `closet_`; garments' `location` and phone actions (`put_away:<closet id>`) use it.
- `changes` adds `closets[]` (same shape, name or order changed) and tombstones with
  `kind: "closet"`. Older apps skip unknown kinds.
- 0.3.20 (`closet_people`): each closet adds `people` (person entity ids, possibly empty): whose
  default closet it is. A person has at most one. The owner's closet comes first in a phone tap's
  `put_away:` actions.
- Admin writes (all take `if_rev` / `if_revs`):
  - `closet/create {name}` → the closet. Names are 1–40 characters, unique ignoring case
    (`closet_name_taken`, `closet_name_required`, `closet_name_too_long`; at most 30 closets).
  - `closet/rename {closet_id, name}` → the closet. Garments stay put.
  - `closet/reorder {closet_ids}` → `{closets}`.
  - `closet/assign {closet_id, people}` → `{closets}` (0.3.20, `closet_people`): exactly these
    people's default closet; each is removed from any other closet. `[]` clears it.
    `unknown_person` for a person that isn't a `person.*` entity in Home Assistant.
  - `closet/delete {closet_id, move_to?}` → `{closet_id, moved, move_to}`. `move_to` is another
    closet's id, or `""` for not put away (tagged: clean at the laundry; untagged: clean, place
    unknown). Required when the closet holds garments (`closet_not_empty`); `last_closet` for the
    only one; `closet_move_same`.
  - `zone/create {zone_type, name, color?, copy_from?}` → `{zone_id}`. `copy_from` (same type)
    copies its washer/dryer settings.
  - `zone/update {zone_id, name?, color?}` → `{zone_id}`. A rename keeps the current settings.
  - `zone/remove {zone_id, move_to?}` → `{moved}` (was null). With `move_to`, every garment using it
    moves there first (in the wash too) and learned care rules follow. `last_zone` for the only one
    of its type; `zone_move_same`.
  - Any bin change reloads Laundry Hub for a second or two: expect a reconnect, then `changes`.
- `garment/manual_state` (untagged garments) takes `closet` with `action: "put_away"`: put away
  in that closet. Without it, clean with no known place, as before; 0.3.21 (`clean_to_closet`):
  in the owner's closet when it has one.
- `garment/set_location` and `garment/create` take any closet id (the schema no longer lists them;
  unknown ones give `invalid_location`).

## Outfit card and outfit displays (0.3.23, capability `outfit_card`)

For the dashboard card; the app doesn't need these.

- `outfit_card {people: [person ids, 1–6]}` (outfit) → `{enabled, people: [{owner, allowed,
  name?, answer?, garments?}]}`. `answer` is the stored suggestion (as `suggest/get` returns it),
  made on the spot with local ranking when there is none or it is out of date. `garments` maps
  each garment id in it to `{id, name, thumb}` (a signed thumbnail URL or null). A person the
  caller may not see comes back as `{owner, allowed: false}`. Wardrobe off: `{enabled: false,
  people: []}`.
- `outfit_card/respond {owner, outfit_id, response: "wear"|"skip"}` (outfit) → `{outfit}`;
  `unauthorized` for a person the caller may not see.
- Policy **outfit**: any signed-in user; per person, admins see everyone, a member their own
  owner, and a login listed in the `outfit_displays` option (`{user_id: [person ids]}`, set in
  Configure → Outfit displays) its people, even with App access "admins". Such a login may also
  load the photos of the garments in its people's current suggestions, and nothing else.
- From 0.3.23, `wear` on an outfit clears `response: "wear"` from that person's other outfits
  (one chosen outfit at a time), for `suggest/respond` too.

## Outfit displays from the card editor (0.3.24, capability `outfit_card_editor`)

For the card's visual editor; the app doesn't need these.

- `outfit_displays {}` (admin) → `{users: [{id, name, people}]}`: active, non-admin,
  non-system logins, each with the people it may show.
- `outfit_displays/set {user_id, people: [person ids, 0–6]}` (admin) → `{user_id, people}`.
  Replaces that login's people; an empty list removes the share. `outfit_display_user` for an
  admin, unknown or system login, `outfit_display_person` for an unknown person. Doesn't reload
  the integration (shares are read live), and writes nothing when the people are unchanged.

## What a person is wearing (0.3.28, capability `wearing_today`)

- `wearing/set {owner?, garment_ids: [0–20 ids]}` (read; members: themselves) → `{owner,
  wearing}`. Replaces that person's pick for today; an empty list goes back to suggestions.
  `not_wearable` for a garment that isn't theirs or isn't active. A garment that wasn't out
  becomes `wearing`; leaving it out of a later call before its wear is logged (4 hours) puts
  it back where it was.
- `wearing` is `{garment_ids, set_at}` (main pieces first) or `null`: nothing picked today, or
  everything picked has since gone to a bin, a closet or the pile. It ends at local midnight.
- `data.wearing` holds it per person (people without one are left out). `outfit_card` people
  gain `wearing`, with those garments in `garments`, and `can_pick` (this login may call
  `wearing/set` for that person). Show `wearing` instead of the suggestions.
- `response: "wear"` on a suggestion clears that person's pick.
- Suggestions now use the Standby pile (`flow: "standby"`) first and the closet for the rest.
  Same fields as before.

## Commands

All types are prefixed with `laundry_hub/`. "Policy" is the access rule from the table above:

- **read**: anyone allowed in; results are filtered to the caller's owner.
- **purchase**: admins, or a member acting on a card assigned to their owner (0.2.6).
- **own**: admins, or a member acting on their own garment.
- **tap**: admins, or members (actions on own garments only).
- **admin**: admins only.

### `api_info` (read)

What the server supports and who you are.

```json
{"api_version": 1, "api_versions_supported": [1], "min_client": 1,
 "integration_version": "0.2.8", "wardrobe_enabled": true,
 "capabilities": ["phone_tap", "changes", "if_rev", "untagged_garments", "wear_log", "member_enroll", "url_import", "ai_describe", "purchases", "purchase_groups", "purchase_assign"],
 "role": "member", "owner": "person.alex", "app_access": "household", "rev": 412}
```

`capabilities` lists only what this server has *now*:

- `member_enroll` is listed when App access is *Household* (members may enrol their own tags).
- `purchases` needs a connected mailbox; `purchase_groups` and `purchase_assign` (0.2.6) are
  listed with it.
- `ai_describe` needs an AI Task entity.
- `url_import` and `ai_describe` need Wardrobe on.
- `wear_log` (0.2.8): "Wore it" and the wear fields below. v0.3 will add station wears and
  `out_state`. Show a feature only when its capability is listed.

### `hello {client_api_versions?, client_build?}` (read, 0.2.6)

Optional compatibility handshake; see **Compatibility**.

### `data` (read)

The full snapshot, the same one the panel reads. Adds `rev` (top level), `role`, and per
record `rev` and `updated_at`.

For a member:

- `garments` holds only their owner's garments.
- `unknown_tags` holds at most the one tag they just tapped with their phone (to enrol it), and
  `last_unknown` is `null`.
- `owners` holds only theirs.
- `purchases` is `{connected, cards, archived, uniform_offers: [], mine}`: `cards` are the
  waiting cards assigned to them, `archived` their dismissed or archived ones, and `mine`
  the matched ones (assigned to them or matched to their garments). No status fields.

Photo URLs in `photo_urls` are pre-signed for 24 h.

### `subscribe` (read)

A websocket subscription. Each event carries the store `rev`:

- `{"changed": true, "rev": 413}`: something changed. Call `changes` with your last rev.
- `{"tap": {...}, "rev": 413}`: a tap happened. The tap object has `event_type` (`in_wash`,
  `drying`, `put_away` or `unknown`), `garment_id`, `name`, `owner`, `uid`, `station`, `mode`,
  `zone`, `repeat` and `time`.

`station` is `laundry`, `closet_1` or `closet_2` for a station, or `phone:<device_name>` for a
phone. Members get only taps of their own owner's garments, and never unknown-tag taps.

### `changes {since_rev}` (read)

Offline sync. Returns every record with `rev > since_rev`, plus deletions:

```json
{"reset": false, "rev": 420,
 "garments": [...], "zones": [...], "unknown_tags": [...], "purchases": [...],
 "deleted": [{"id": "01J…", "kind": "garment", "rev": 418, "deleted": true}]}
```

- Each record has the same shape as in `data`, including `rev` and `updated_at`.
- `kind` is one of `garment`, `zone`, `unknown_tag` or `purchase`.
- Tombstones are kept for **30 days**. If `since_rev` is older than that, or newer than the
  server's `rev` (for example after an HA restore), the answer is `{"reset": true, "rev": n}`.
  Re-read `data` then.
- For a member, garments and cards that aren't (or are no longer) theirs come back in `deleted`,
  so the app drops them. The only unknown tag a member gets is the one they just tapped.
- Revs come from one store-wide counter. Store `rev` from each answer and use it as the next
  `since_rev`.

### Optimistic writes: `if_rev` / `if_revs`

Every mutating command accepts an optional `if_rev`, the rev of the record you based the change
on:

- `garment_id` → that garment
- `card_id` → that purchase card
- `zone_id` → that zone
- `uid` → that unknown tag (for `tap`, the garment with that tag)

Bulk commands (`reassign`, `garment/set_field`) take `if_revs: {garment_id: rev}`.

If any record moved on, nothing is written and the answer is:

```json
{"success": false, "error": {"code": "conflict", "message": "…", "kind": "garment",
 "record_id": "01J…", "current": {…the record as it is now…}}}
```

Without `if_rev`, writes behave exactly as before. The panel never sends it.

Before v0.3.17 some writes added after v0.2.3 (among them `tryon/from_card` and
`purchases/new_garment`) refused `if_rev` as an unknown key. From v0.3.17 every write
accepts it, and `api_info` lists the capability `if_rev_all`. Without that capability,
send `if_rev` only to the writes that took it before (see `docs/releases/v0.3.17.md`).

### `tap {uid, source: "phone", device_name?, action?}` (tap)

A phone acting as a tap station. `uid` is the tag's hex UID; separators are ignored.

- **Without `action`:**
  - An unknown tag is recorded like a station tap. It shows up as an unknown tag, the panel's
    Add page fills in, and the enrolment notification is sent. Answer:
    `{"known": false, "uid": "99AABBCC", "can_enroll": true, "owner": "person.alex", "rev": n}`.
    For an admin, `owner` is `null`. For a member without an owner, `can_enroll` is `false`.
  - A known tag answers
    `{"known": true, "uid", "garment": {…}, "available_actions": [...], "rev"}`, where
    `available_actions` is:
    - `put_away:closet_1`
    - `put_away:closet_2`
    - `in_wash:<the garment's wash bin id>`
    - `drying:<the garment's dry type id>`
    - `wore`, `wearing`, `out` (0.3.0; see "Outings, the pile and fit")
- **With `action`** (one of `available_actions`): applied through the same state machine as a
  station tap.
  - `put_away` acts as that closet station.
  - `in_wash` acts as the laundry station in *sort* mode, `drying` as the laundry station in
    *dry* mode.
  - The zone light flashes, the `event.laundry_hub_tap` entity fires (automations see phone
    taps, `station: "phone:<device_name>"`), and the tap goes into the garment's
    `recent_taps` with that station.
  - Phone taps never count towards station health and never send LED feedback to a station.
  - Answer: `{"known": true, "applied", "event_type", "repeat", "garment", "available_actions", "rev"}`.
- **Errors:**
  - `tag_not_enrolled`: an action on an unknown tag.
  - `invalid_action`: the action isn't one of `available_actions`.
  - `unauthorized`: a member tapping someone else's garment.

### `photo/url {garment_id, filename, size: "thumb"|"full"}` (read)

Signs one photo URL on demand: `{"url": "/api/laundry_hub/photos/…?authSig=…", "expires_in": 86400}`.
The signature is the auth, so the URL works in an image view without headers.

Errors: `unknown_photo`, and `unauthorized` for someone else's garment.

### Purchase import status (admins)

`data.purchases` includes `unreadable`: emails that couldn't be read after 3 attempts, as
`[{store, date, sender_domain, error}]`, newest first. They are skipped so the rest of the import
continues. `purchases/retry_unreadable` (admin) clears the marks, reads them again and answers
with the check summary plus `retried`.

Purchase cards gain `cut` (0.2.5): the fit or cut printed in the order email ("slim", "tall"),
or `null`. Like every added field, clients that don't know it should ignore it.

### Purchase cards are groups (0.2.6)

One card per item. Emails about one order (confirmation, shipping, delivery) are the same
units and never add up; a new order of the same item joins the card. Added fields:

- `quantity`: total units; `quantity_locked`: `true` once set by a person (later emails add
  history, not units, until unlocked).
- `history`: one line per purchase, oldest first: `{id, order_ref, order_date, store,
  unit_price, currency, quantity}`.
- `matches`: `[{garment_id, units}]`; `remaining`: units neither matched nor dismissed;
  `dismissed_units`. A card stays `new` until `remaining` is 0. `garment_id` is the first
  matched garment (unchanged meaning for one-unit cards).
- `owner`: the assigned person, or `null`; `suggested_owner`: a suggestion for unassigned
  cards (admins act on it; it's never applied by itself).
- `brand` is read from the email again (0.2.6); `fit` (the cut mapped to a fit option, or `null`) and `size_cut` (`tall`,
  `petite`, `plus`, `maternity`, or `null`).

Commands (admin unless noted):

- `purchases/match {card_id, garment_id, units?}` (purchase): `units` 1..N, default all
  remaining units.
- `purchases/dismiss {card_id, not_clothing?}` (purchase): dismisses the remaining units.
- `purchases/set_quantity {card_id, quantity}`: `quantity` 1..999 locks it; `null` unlocks
  and recounts from the history. Error `quantity_too_low` below the matched units.
- `purchases/split {card_id, purchase_id}` → `{card, new_card}`. Error `cannot_split`.
- `purchases/merge {card_id, other_id}` → the kept card (the fuller one). Error
  `cannot_merge` for matched cards.
- `purchases/assign {card_id | card_ids, owner}`: `owner` a person entity or `null`.
  → `{cards}`. Error `invalid_owner`.
- `purchases/cleanup_seen`: hides the one-time cleanup line. `data.purchases.cleanup` is
  `{not_clothing, health, grouped}` until then (0.2.7), `{skipped: true}` when the AI was
  unavailable and the retries ran out, otherwise `null`.
- `purchases/reclassify` (0.2.7): runs the cleanup of old cards again now →
  `{classified, cleanup}`.

All take `if_rev` (of `card_id`).

### Existing commands

Unchanged from v0.2.2; they gain only `if_rev` / `if_revs` and the policies.

- **enrol** (0.2.4): `garment/create` (admins: any; members: their own recent tap, their own owner)
- **purchase** (0.2.6): `purchases/match`, `purchases/dismiss`
- **own**:
  - `garment/update` (members: `name`, `notes` only)
  - `garment/wardrobe` (members: `size`, `wear_for` only)
  - `photo/upload`, `photo/delete`, `photo/remove`, `photo/reorder`
- **admin**: everything else:
  - `garment/delete`, `garment/set_location`, `garment/describe`, `garment/set_field`
  - `garment/describe_fields`, `garment/reset_field` (admin-only from 0.2.4)
  - `reassign`, `zone/remove`, `zone/flash`, `unknown/dismiss`
  - `import_product_url`, `import/apply`, `owner/update`
  - `purchases/*` (including `purchases/retry_unreadable`, 0.2.4, and `set_quantity`,
    `split`, `merge`, `assign`, `cleanup_seen`, 0.2.6, and `reclassify`, 0.2.7), except
    match and dismiss

## HTTP

- `POST /api/laundry_hub/photos` (multipart: `garment_id`, `file`) uploads one photo of up to
  10 MB. JPEG, PNG and WebP are accepted; HEIC must be converted on the device. Members may
  upload to their own garments only (otherwise 403).
- `GET /api/laundry_hub/photos/<filename>` serves a photo or thumbnail.
  - Use the signed URLs from `data`, `changes` or `photo/url`, or send a bearer token.
  - Members only get their own garments' photos, and photos of cards assigned or matched
    to them;
    anything else is 404.
- Signed URLs expire after 24 h. Ask `photo/url` again when one has expired.

## Suggested sync loop

1. Call `api_info`; show features by `capabilities` and `role`.
2. Read `data`, and store `rev` and the records.
3. Call `subscribe`. On `changed`, call `changes {since_rev}` and apply records and `deleted`.
   On `reset`, go back to step 2.
4. Offline edits: queue them with the `rev` the record had, and send them with `if_rev`. On a
   `conflict`, show `current` and let the user choose.
