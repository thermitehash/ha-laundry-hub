# Decisions (v0.3.31)

Worn clothes and the Standby pile (Heather 2026-12-23: "If I'm wearing an item it should not show as in pile."). Choices made without asking. Each line: decision, then reason.

1. **"Wearing" means what the app already calls wearing**: today's pick; the outfit chosen with "Wear this"; or a garment taken out today with a closet or phone tap. One rule on the server (`WearingToday.worn_since`), so Home, the garment page and the app can't disagree.
2. **It ends when it goes on the pile, in a bin or in a closet, and at local midnight**, like the pick (v0.3.28). From then on it's on the Standby pile.
3. **The latest choice wins.** Something tapped out earlier and left out of a later pick is on the pile; so is what was removed from the pick after it counted as worn.
4. **A worn garment isn't in any of the four steps.** Home shows it under Wearing today (a pick) and in the Out tile. Counting it as Closet would be wrong, and a fifth step wouldn't fit the row.
5. **`out.pile` now follows the same rule**, so a garment picked from the pile says "Wearing", and yesterday's says "Out". Installed apps get this without an update.
6. **The picker lists "Wearing now" above the Standby pile.**
7. **The pile reminder leaves out what's being worn.** It asks "back to closet or to laundry?", which makes no sense for clothes you have on.
8. **Suggestions still use what's being worn, with the pile's priority**, as before: ideas made today are often for tomorrow.
9. **API additions behind `flow_wearing`; api_version stays 1.** Apps that don't know the step `wearing` leave those garments out of the pile, which is right.
10. **Version 0.3.31**: 0.3.30 is the weather change (#44).

# Decisions (v0.3.30)

Weather units (Heather 2026-12-23: "Laundry hub should use same weather units as linked home assistant server. Including on iOS app."). Choices made without asking. Each line: decision, then reason.

1. **Only what's shown changes; storage and the API stay in °C and km/h.** Warmth, layering and "did the forecast change" compare against fixed °C and km/h limits, so the same day gives the same outfits in either unit, and older apps keep working. A test sweeps -30 to 45 °C from both units.
2. **`data.units` tells apps which units to show** (capability `weather_units`, `api_version` stays 1). It comes from Home Assistant's unit system, not from the weather entity, which can carry its own override.
3. **Wind is mph or km/h**, Home Assistant's own default for weather. The metric unit system's general wind unit is m/s, which its weather cards don't use.
4. **The panel reads the unit from Home Assistant's live settings**, like the outfit card, so a change shows at once. Apps get it with their next full read.
5. **The AI's prompt uses the same unit**, since its reason can repeat the temperature.
6. **Care symbols keep °C.** The number is part of the printed ISO symbol (30°, 40°), not weather.
7. **One temperature, not a range, when high and low round to the same number.**

# Decisions (v0.3.29)

The garment page's pickers (Heather 2026-12-23: "opening any of the descriptor selectors is missing the items already chosen. Also selectors don't match the version we built." and "the active stored etc selector shouldn't be so prominent … Maybe should be in top left dropdown submenu."). Choices made without asking. Each line: decision, then reason.

1. **Edit on the garment page opens the purchase review's pickers** (kind, size, colors with shades, pattern, materials with blend, Fit & shape, care symbols), filled from the garment. The old pickers couldn't hold a shade, a size's length or waist × inseam, a blend, Fit & shape rows or care symbols, so those looked unset.
2. **The server sends each garment's values as the pickers hold them (`structured`)**, every section valid, built from the description, the review's details and the size. Older and AI values are mapped (navy → blue/navy; "32x30" → waist 32, inseam 30); a word that isn't one of a row's choices is left out rather than guessed.
3. **Saving sends everything; the server saves only the sections that changed** and locks those. Saving unchanged changes nothing, so an editor that opens wrong can't wipe what it didn't show.
4. **An emptied section clears what it held**: colors, materials, care symbols (and the care text they wrote, not text from an email), a Fit & shape row.
5. **Subtype, seasons, occasions, formality and summary stay**, under "More details" below the pickers, sent only when changed. The review has no picker for them.
6. **Members can change the size of their own garments, as before**; the rest stays admin-only, as `describe_fields` is.
7. **Status (Active, Stored, For sale, Sold, Donated, Returned) moved into the ⋯ menu.** Heather suggested the top left, but Back is there on both the panel and the iPhone; ⋯ is the page's only menu.
8. **A garment that isn't Active shows its status beside where it is** (and the sale listing card stays). Coordinator's suggestion, so a stored item isn't mistaken for an active one.
9. **The care label's symbols show under the name** when the garment has them (queued request 2026-12-21: "each garment page should show care icons near top").
10. **API additions behind `garment_structured`; api_version stays 1.**
11. **Screenshots 79–82**, the next numbers free in both repos (the app's 69–75 are taken and 76–78 are in its open 1.17 change), so the app reuses the names.

# Decisions (CI, 2026-12-23)

Heather gets an email for every run GitHub cancels ("I get a ton of these emails all the time. Stop them."). Choices made without asking. Each line: decision, then reason.

1. **The macOS jobs (tests, firmware host tests, ESPHome) no longer run on pushes and pull requests.** GitHub had no macOS runner free, cancelled them after 15 minutes and marked the whole run cancelled. On main that also stopped the Release workflow. macOS tests run on Heather's Mac; every Linux job stays automatic.
2. **They can still be started by hand**: Actions → Validate → Run workflow, with "macOS" ticked. It's off by default, so a manual Linux run can't be cancelled by a missing macOS runner.
3. **A new push no longer cancels the pull request's earlier run.** GitHub reports the replaced run as cancelled too. Runs overlap for a few minutes instead.

# Decisions (v0.3.28)

What I'm wearing (Heather 2026-12-22: "Allow me to select what I'm currently wearing today from the laundry hub, and then update the outfit card to show what I'm wearing instead of what's proposed at that point", then "Clothes pile should be first source of suggestions. Closet second."). Choices made without asking. Each line: decision, then reason.

1. **"Clothes pile" is the Standby pile as Home counts it**: everything out and not in a bin (`flow.step_of`), not only garments marked "could wear again". Before, a garment taken out with a closet tap was on the Standby pile on Home but never suggested. Bins and drying are never a source.
2. **Pile first is an order, not a bonus.** Outfits made only of pile clothes come first, then pile plus closet, then closet only; the score decides within each. The same order goes to the AI, and its answers are sorted the same way.
3. **The wildcard stays last**, usually from the closet: it exists to bring back neglected clothes.
4. **A skipped outfit's pile clothes lose their priority for 3 days** (the existing skip cooldown). Otherwise "Suggest again" would return what was just refused.
5. **The pick is stored apart from the suggestions**, so a refresh can't clear it, and ends at local midnight like the suggestions do.
6. **Any active garment of that person can be picked**, socks included, and also from a bin or the dryer: the list records what is true, not what is advisable.
7. **Picking moves the garment out** (state `wearing`), so the normal rules log one wear after 4 hours and tomorrow it's on the pile. Unpicking before that restores its old place; after it was worn, it stays on the pile.
8. **A garment that moves on leaves the card**: a bin, a closet, or the pile after the pick. With nothing left, suggestions return.
9. **The newest choice wins**: "Wear this" after a pick clears the pick. Skipping doesn't.
10. **"Show ideas" changes nothing on the server** and ends after 5 minutes, so a stray tap on the wall screen can't lose the pick.
11. **A screen login can show a pick but not make one.** Picking needs the person's whole closet, which the outfit display share deliberately leaves out. The card offers the button only to a login that can open Laundry Hub for that person.
12. **Known limit: re-wearing something that was already on the pile adds no extra wear** to its count. A pile station tap or "Wore it" still does.
13. **API additions behind `wearing_today`; api_version stays 1.** The iOS app needs matching work to show and make the pick.
# Decisions (v0.3.27)

The garment page (Heather 2026-12-22): "On a garment page show current location at top. Only show closets assigned to user assigned to clothing. Unless no user assigned to clothing item." and "This just needs to be cleaner and take up less room." Choices made without asking. Each line: decision, then reason.

1. **An owner with no closet assigned gets every closet**, like a garment with no owner. Otherwise it couldn't be put away from the page.
2. **A garment in someone else's closet still shows that closet as its location.** The limit is on where it can go, not on where it is.
3. **What can't be used now isn't shown** (the closet it's already in, To laundry while in the wash), instead of a greyed button. The location at the top already says it.
4. **Several closets are one "Put away" tile** that opens the list, with "Clean, not put away" at the end. The row stays one line high however many closets there are.
5. **The location sits over the top of the photo**, between Back and the menu, so it's the first thing on the page and takes no extra room. The app has it just above the photo, because its Back button is in the system's bar.
6. **Edit → Set location follows the same closet rule** ("Leave as is" covers where it is now).
7. **Tagged garments keep moving by tap or Edit in the panel.** The app also offers their moves in the row, as it did before.
8. **No API change, no capability flag:** `closets[].people` (v0.3.20) and `manual_state` with `closet` (v0.3.19) were already there.

# Decisions (v0.3.25)

Refreshed suggestions keep the person's hours (Heather 2026-12-21, asked why her and Jenna's work-day temperatures differed on the outfit card; "1 is fine" to keeping the shift on a refresh). Choices made without asking. Each line: decision, then reason.

1. **Background refreshes and the card's on-the-spot suggestion use the same hours as the morning suggestion**: the shift on a work or uniform day (calendar, else shift length), else the day (morning to "Evening ends at"), from now to the end. Before, they used the next 12 hours, so the card's high/low stopped matching the person's day.
2. **Days off use the day window too**, not only work days: the morning suggestion already does, and one rule is easier to read on the card than two.
3. **Fewer than 2 hours left, or away: the next 12 hours.** At 8 PM a "Day 20:00–21:00" forecast says little about what to wear; the next 12 hours covers tomorrow morning.
4. **On-demand `suggest/get` (the panel's and phone's Suggest again) is unchanged**: still the next 12 hours, as documented since v0.3.6. Not asked about.
5. **The forecast-change check compares against the person's hours too**, so an answer made on demand for the next 12 hours can be replaced by the shift version at the next check. Intended: the card then shows the person's hours.
6. **No API change, no capability flag:** same fields, only which hours they cover. api_version stays 1.

# Decisions (v0.3.24)

Outfit card editor (Heather 2026-12-21: "Shouldn't it be a multi select dropdown in the card itself?", then "Yes" to having a people multi-select in the card editor that also saves the share for the screen). Choices made without asking. Each line: decision, then reason.

1. **The editor names the screen's login (`display_user`, a user id) as well as the people.** A card editor runs in the admin's browser and can't know which login will show the dashboard, so the admin picks it from the non-admin logins.
2. **The share is saved when an admin's browser shows the saved card, not when the editor changes.** Lovelace gives cards no "saved" hook; writing on every editor change would share people the admin then cancels. Right after Save, the dashboard redraws the card from the saved config, and that copy (not the editor preview) sends `outfit_displays/set` once per page. The screen's own login never writes, and the server accepts the write only from an admin.
3. **The card is the source of truth for its screen.** If an admin later views a card whose people differ from the share (for example after a change in Configure), the share is set back to the card's people. Two cards naming the same screen with different people would overwrite each other; give one screen one card.
4. **Removing the screen login from a card doesn't remove the share.** A card with no screen login can't tell "removed" from "never set". To stop sharing, clear that login's people in Configure → Outfit displays, which stays as the fallback.
5. **Shares are read live; changing only them doesn't reload Laundry Hub.** Reloading for a share would drop every open panel and phone connection. Any other option or subentry change still reloads.
6. **Only non-admin, active, non-system logins can be picked.** Admins already see everyone.
7. **API additions behind `outfit_card_editor`; api_version stays 1.** `outfit_displays` and `outfit_displays/set` are admin-only.

# Decisions (v0.3.23)

Outfit card for the master bath display (Heather 2026-12-21: "add outfit suggestion tab to master bathroom, should run custom card from laundry hub that shows current suggested outfit"; mockup approved the same day: "sounds good"). Choices made without asking. Each line: decision, then reason.

1. **Display access is granted on the server, per login, in Configure → Outfit displays**, not by the card's own `people` list. A card's config is written in the browser, so trusting it would let any login read anyone's outfits. The grant covers only outfit suggestions, their answers and the photos of the garments in them (current suggestions only), and works with App access "admins".
2. **The card loads on every dashboard via `add_extra_js_url`**, so there is no Lovelace resource to add or keep in step with the version (the URL carries `?v=`).
3. **The card shows the stored suggestion** and only makes one (local ranking, no AI) when there is none or it is out of date. Loading the card never costs an AI call; the morning push and the panel's Suggest again still use the AI.
4. **One chosen outfit per person per day.** Wear this on another outfit clears the earlier "chosen" mark, in the panel too, so "Change" means change. Garments keep their "chosen at" time.
5. **No live push to the card; it reloads every 2 minutes and when the screen wakes.** The live subscription is members-only, and a display login isn't a member.
6. **People the screen may not show are listed in one line under the card**, not as empty columns, so a missing grant is obvious without wasting space.
7. **Temperatures follow Home Assistant's unit system** (°F on Woodbine); the server keeps °C.
8. **No visual card editor yet.** YAML config is three lines; the card picker still lists it with a two-person stub.
9. **No iOS counterpart:** the card is for dashboards; the phone already has suggestions. API additions are behind `outfit_card`; api_version stays 1.

# Decisions (v0.3.22)

Link import from Blauer (Heather's report 2026-12-21: "Laundry hub couldn't read this site to import", a blauer.com product link). Choices made without asking. Each line: decision, then reason.

1. **Three causes, all fixed.** (a) `_get` read only the first network chunk of every response (`StreamReader.read(n)` returns what has arrived, not n bytes), so a 2.9 MB Magento page was cut to ~18 KB before its product JSON-LD; photos over one chunk were cut too. (b) Magento puts a "no image" placeholder in og:image and JSON-LD; placeholder URLs are now dropped and the real photos come from Magento's gallery script. (c) Blauer's CDN sometimes answers 200 with a JavaScript bot check ("Client Challenge"); its text went to the AI as the page.
2. **A bot-check page is reported as blocked, not worked around.** Smart Add then offers the screenshot path it already has for blocked stores. Laundry Hub doesn't try to pass or dodge bot checks.
3. **No automatic retry after a bot check.** On Blauer the check showed up on about half of the requests from the test machine; Heather can tap import again. Retrying on our own would look like evading the check.
4. **The page size cap goes from 3 MiB to 6 MiB.** Blauer's page is 2.9 MB with the product data 2.6 MB in; 3 MiB left no headroom. Memory is freed right after parsing.
5. **Brand stays empty for Blauer.** The page has no brand field; the store name ("Blauer Store") is not copied into brand, matching how other house brands are handled.
6. **Version 0.3.22**, after v0.3.21 (PR #35).

# Decisions (v0.3.21)

1. **Untagged Clean puts it in the owner's closet** (Heather 2026-12-21: "clean on an untagged item should put it in that owners closet"). `garment/manual_state` `put_away` without `closet` uses the owner's closet; no owner closet keeps the old "clean, place unknown". Behind `clean_to_closet` so the app can name the closet on the button. The only way left to mark an owned garment clean without a closet is a closet delete to "Not put away"; not asked for, easy to add.

# Decisions (v0.3.20)

Standby pile by hand and a default closet per person (Heather's request 2026-12-21: "Need a standby tile option for not tagged items. Also need to be able to assign closets to home assistant users. This is their default closet for their clothes items."). Choices made without asking. Each line: decision, then reason.

1. **Standby works for every garment, not only untagged ones.** The panel has no way to scan a tag, so tagged garments couldn't be put on the pile there either. `garment/standby` behaves like the phone's "Out (could wear again)": from a closet it logs one wear, already out it only marks the pile.
2. **Leaving the pile is unchanged:** Back to closet / To laundry, or a tag tap. For untagged garments, To laundry and Clean also end the outing (they never could be out before).
3. **"Assign closets to users" is stored on the closet** as `people` (person entities, which is how Laundry Hub already knows owners; each is linked to a Home Assistant user). Several people can share a closet; each person has at most one, so assigning someone moves them from their other closet.
4. **What "default closet" does:** Back to closet uses the closet the garment came out of when that's known and still exists; otherwise the owner's default closet; otherwise the old rule (first closet tagged, no closet untagged). The phone's put-away actions list the owner's closet first. Station taps are unchanged: a tap at a closet station still puts the garment in that closet.
5. **Not changed:** untagged **Clean** still means clean, not put away (v0.3.19's choice); new garments still start "Not placed". Neither was asked; both would change existing behavior. Easy to add if wanted.
6. **Deleting a closet hands its people to the destination closet**; to "Not put away" they get no default.
7. **Admins assign; members can put their own garments on the pile.** Same split as closet management (v0.3.19) and pile actions (v0.3.0).
8. **API:** additive behind `closet_people` and `standby_manual`; api_version stays 1. Closets gain `people` (always present, possibly empty). A closet's rev moves when its people change; the fingerprint only includes `people` when set, so updating doesn't bump every closet.

# Decisions (v0.3.19)

In-app add, rename and delete for closets and wash bins (Heather's request 2026-12-21, mockup approved the same day). Choices made without asking. Each line: decision, then reason.

1. **"Basket types" means wash bins.** Dry types keep their current management (Home Assistant's integration page); the server commands accept both types, so the app can add them later without a server change.
2. **Closets are stored data, not tap stations.** The two existing closets keep the ids `closet_1` and `closet_2`, so stored garments, phone actions and the stations keep working. New closets get `closet_<ulid>`, and every closet id starts with `closet_`, which is how stored data is checked without loading the list first.
3. **Stations stay fixed.** A tap at the `closet_1` or `closet_2` station puts away in the closet with that id. When that closet was deleted, it puts away in the first closet rather than refusing the tap. Woodbine has no stations set up, so there was no need for a station picker per closet.
4. **Deleting asks where the garments go, then confirms.** A closet's choices are the other closets or "Not put away" (tagged: clean at the laundry, the v0.3.9 state; untagged: clean, place unknown). A bin's choices are the other bins. Without a choice the server refuses a closet or bin that holds garments. The last closet and the last bin of each type can't be deleted.
5. **A bin's garments move whatever their state**, including those in the wash now (they're shown under the new bin). Learned care rules and pending care suggestions that pointed at the deleted bin point at the new one.
6. **Renaming a bin pins its washer settings first.** Default settings follow a bin's name ("Towels" defaults to hot), so a rename would otherwise change how it washes.
7. **A new bin copies the washer settings of a bin you pick** (the first bin by default), so it starts from something sensible.
8. **Closet count sensors follow the closets.** One per closet, named after it ("Hall closet count"), added and removed with the closet. Existing entity ids don't change on rename.
9. **Closet names:** 1 to 40 characters, unique (ignoring case), spaces tidied. Same rules for new bin names.
10. **Untagged garments:** `garment/manual_state` takes an optional `closet` with `put_away`, so the app's Move row can put one in a closet. `garment/set_location` already worked for admins.
11. **API:** additive behind `manage_closets` and `manage_bins`; api_version stays 1. `data` adds `closets`; `changes` adds `closets` and a `closet` tombstone kind (older apps skip unknown kinds). `zone/remove` now answers `{moved}` instead of null. Services take a closet id or name.
12. **Panel:** Closets and Add closet / Add wash bin live in Settings next to the wash bins, with the same delete flow as the app (choose, then confirm), so both match.
13. **Found and fixed:** a restart turned "Clean (to put away)" garments into "Not placed" (the load-time repair only knew closets). It now keeps them.

# Decisions (v0.3.18)

Review suggestions, structured pickers and care symbols (mockups approved by Heather on 2026-12-20). Choices made without asking. Each line: decision, then reason.

1. **One structured value per field, validated on the server** (`review.py`). The app and panel only offer choices from `review_vocabulary`, so both stay in step and nothing free-text reaches sorting. "As printed" stays as the escape hatch for sizes no system covers (baby sizes, brand codes), as the only free text.
2. **Stored keys unchanged, labels US English.** `grey` and `multicolour` stay as keys (existing garments, filters and the AI describe vocabulary use them); every label says Gray, Multicolor, Color.
3. **Size systems follow the kind of item**, first one preselected: bottoms default to waist × inseam, shoes to shoe sizes, socks and accessories add One size. Length is offered only for letter and number sizes; for waist × inseam the inseam is the length.
4. **Country sizes:** the picker shows UK/EU numbers by fixed offsets from US (women's clothing +4 / +32, women's shoes −2 / +30.5, men's shoes −1 / +33.5). Approximate by nature, and saved with the country so nothing is converted after the fact. Kids' shoes are US only.
5. **Length from the product name:** when the email's size has no length but the name says Tall or Petite (Heather's "Tall FeatherFree Vest"), the length is prefilled.
6. **Colors:** up to 3, the first is the main color (the bin suggestion uses it). A shade is optional and is saved as the closet color when the shade is itself a stored color (navy, olive, burgundy...). The store's color name is kept on the garment's details.
7. **Camera match runs on the device**: the middle 40% of the picture is averaged and matched to the nearest family or shade (CIE Lab distance). No photo is uploaded or stored. The panel uses the phone's camera through the file picker (`capture`), since a live viewfinder isn't available inside the HA panel; the iPhone app has the live camera.
8. **Materials:** up to 4 (was 2), percentages all or none and adding up to 100. Merino, down, acrylic, modal and lyocell are materials of their own now (merino was folded into wool and acrylic into knit). Blend percentages are prefilled when the email prints them for every material.
9. **Fit & shape** rows are optional and differ by kind (tops: sleeve, neckline, fit, length; pants: rise incl. ultra high, leg shape, fit, length, waistband; outerwear: sleeve, length, warmth, hood, water; shoes: heel, style, closure, boot shaft). Rows that match the closet's description fields are saved there too, so existing filters pick them up.
10. **Care symbols:** one per row; "Do not" turns the rest of its row off; hand wash turns off the machine cycles; add-ons (In shade, No steam) sit beside a pick. The server refuses contradictions (`invalid_review_value`). The symbols are written out as care text, which the existing bin and drying suggestion reads, and they're prefilled from care words in the email.
11. **Suggestions come from the owner's own closet**, ranked by same kind and brand; a single-brand store's house brand (Lands' End, Old Navy, J.Crew...) is suggested first and fills an empty brand, marked "from store".
12. **The lost color and size:** the look call is retried once (not after a schema refusal, which would only be refused again) and then logged as a warning. It also runs when the combined call answered without any color or size. `purchases/reread` reads waiting cards' emails again by Message-ID and only fills empty fields.
13. **API:** all additive behind `review_suggestions`, `structured_review`, `care_symbols` and `purchase_reread`; api_version stays 1. The plain `size` and text `fields` still work for older apps.
14. **Panel layout:** the pickers sit on the existing Details and Care steps (Fit & shape collapses when empty), so the step dots and flow from v0.3.16 are unchanged.

# Decisions (v0.3.17)

Fix for "not a valid option at 'if_rev'" on "Tried — returning" in the iPhone app. Choices made without asking. Each line: decision, then reason.

1. **The server was wrong, not the app.** `docs/app-api.md` says every mutating command accepts an optional `if_rev`; `tryon/from_card` (v0.3.2) and 27 other writes added later didn't declare it, so HA's schema refused the key. The app followed the contract.
2. **Every write now declares `if_rev` and `if_revs`**, not only the one that failed. Five other writes the app can send with a record id (`purchases/new_garment`, `care/undo_learned`, `care/suggest`, `garment/listing`, `zone/settings`) had the same gap. Writes without a record id accept it and ignore it.
3. **A test enforces it** (`tests/test_v0317.py`): every registered command not on a short read-only list must accept `if_rev`, so a new write can't miss it again.
4. **New capability `if_rev_all`** (additive, api_version stays 1). The app uses it to decide whether to send `if_rev` on these writes, so it keeps working against v0.3.16.
5. **`tryon/from_card` checks the card's rev** (`card_id` → purchase), like the other purchase commands. A card changed elsewhere gives a `conflict`, and the app offers to re-apply.

# Decisions (v0.3.16)

Review one purchase card at a time, with whose it is as the first step (the iOS app will match). Choices made without asking. Each line: decision, then reason.

1. **The review is "a new garment from this card":** owner → size, wash bin, dry type, care → Tag it now / Wardrobe only.
   - "New garment from this" is gone from the cards, because Review replaces it.
   - "It's a garment I have" (Match) and Not clothing stay on the review's first step.
   - Skip appears only in the top Review.
2. **Owner step:**
   - Chips for every person plus "No owner", preselected to the signed-in person, as asked. It isn't preselected to the card's owner or to a suggested owner.
   - Members skip the step and the server keeps the garment theirs. Sending someone else is refused.
   - The chosen owner, `null` included, wins over the card's owner. Before, matching gave an unowned garment the card's owner; that still happens when no owner is sent.
3. **No owner control on cards:** the "Assign to…" button and the "Suggested: …" chip are gone. Bulk "Assign to…" in Select mode stays: it isn't on a card, and households already use it to route cards to members' phones. The "For <person>" line stays as information.
4. **Care step:**
   - Wash bin and dry type chips start on "Suggest for me", so the existing suggestion runs and is confirmed only when sure.
   - Picking either chip confirms the pick. "Decide care later" leaves it to confirm.
   - Size is prefilled from the card and saved as the garment's size label, marked as set by you.
5. **Tag it now:** the garment is added, then the usual 2-minute attach session starts. The screen shows the countdown with Done and Next. If nobody taps in time, the garment stays untagged, and the tag can be attached later from the garment.
6. **Next item in this order:** the same card while units remain, then other waiting cards with the same `order_key`.
   - `order_key` is a short hash of store + order number, falling back to the email it came from, so cards from one email count as one order.
   - Reviewing one card with nothing else from its order returns straight to Purchases with a toast. Otherwise a short "added" screen offers Next and Done.
7. **Returning:** Done restores the scroll position saved when the review started. The card is gone and the To review count updates from the reloaded data.
8. **API:** `purchases/new_garment` gains optional `owner`, `size` and `fields`, and cards gain `order_key` and `review_fields`. Tagging reuses `garment/attach_tag`. One new command, `purchases/review_values`, because the wash bin and dry type suggestion depends on the owner picked in the review.
9. **Review answers:** the owner picked last stays picked for the rest of that review session (Next item, Next card, the top Review's next card); a new session starts from the signed-in person. Next and Done stay available while Tag it now waits.
10. **Fields from the email:**
    - There are no per-store email parsers. Every store's email goes through the same AI read; the store list only decides which emails are read. So the new fields (material, care) were added to that read.
    - The combined detail call would go over the 12-property budget with them, so a small follow-up call asks for name, material and care. The split "look" call carries them within budget.
    - Product pages aren't fetched at import, only when the garment is created, so nothing extra comes from them yet.
11. **What's stored:** each card keeps `review` (name, brand, colour, normalized size with the raw text, material, care, quantity, each with source `email`) at import, after an email fills a gap, and in a one-time backfill for cards still waiting for review when the integration starts. The card view works the fields out again from the card's current values, so a merge or split never shows stale ones.
12. **Size format:**
    - Letter sizes (and "Large" → L) are read as letter sizes.
    - Waist × inseam ("32x30", "32/30", "W32 L30") becomes 32x30.
    - US shoe sizes with a width ("8.5 W"), or half sizes, are US shoes; 34–49 with a shoe-like name is an EU shoe.
    - Plain numbers are numeric sizes, and "One Size" is one size.
    - Anything else is kept as written ("other").
    - Tall, petite, plus and maternity become the cut. The review shows label + cut + width, and saving parses it back.
13. **Suggestions:**
    - Care or fabric text goes through the existing local care guess. This uses no AI, so it's instant and works offline.
    - Without either, the most common confirmed wash bin and dry type among the owner's active garments of the same brand and type is used (type from the description, else guessed from the name).
    - Otherwise nothing is preselected ("Suggest for me").
14. **Mixed sizes:**
    - Two sizes or colours of one product in the same order were treated as another email about the same units, so the second size was lost. They're now separate purchases in the group card.
    - The v0.2.6 rule that buying the same product again forms one ×N card is kept.
    - Each purchase line keeps its size and colour, and units are prefilled in the order bought.
15. **Shopify variants:** a "M / Heather Grey" suffix (size first) is read the right way round when only the first part reads as a size.
16. **Fabric in the product name:** none of the sample emails prints a material line or care instructions. When there's no material line, a fabric word in the product name ("Cotton Rib Turtleneck", "Wool Hiking Socks") is used, still marked "from email".
17. **Saving edited values:**
    - Name, brand and care text are saved as given.
    - Colour words map to the closet's palette (longest names first, so "light blue" isn't also "blue").
    - Fabric words map to its materials.
    - Each is marked as set by the user.

18. **Per-store field table:** `docs/purchase-email-fields.md` lists which of name, brand, colour, size, material, care and quantity each store's emails provide, built from the test fixtures and labelled as hand-written samples. No per-store parsers or new fixtures: extraction is one AI read for every store. The `lands_end_care` fixture is relabelled hypothetical, since no real sample prints material or care; it stays because it proves those fields pass through when an email does print them.

# Decisions (v0.3.15)

A progress flow at the top of the Laundry Hub panel's Home (the iOS app will match). Choices made without asking. Each line: decision, then reason.

1. **One mapping, on the server** (`flow.py`), from the stored state alone:
   - `wearing` → Standby pile;
   - `in_wash` → Laundry bin (a bin and a washer load are the same state, so both count);
   - `drying` → Drying;
   - `put_away` at the laundry station → Drying, also counted as "to put away";
   - any other `put_away` → Closet. That includes untagged garments put away by hand, whose location is unknown.
   - `new` → untracked. Archived garments, drafts included, aren't counted at all.
   - Missing garments stay in the step of their stored state. "Missing" is a separate warning on Home.
2. **Whose garments:** always the signed-in person's own (`data.me`), for admins too. An admin who isn't linked to a person gets `flow: null`, and the strip is hidden instead of showing zeros.
3. **Placement:** just below the "Laundry Hub" title, above every other card (Heather's review: "above everything" meant the other cards). It shows only when there are garments; the empty-state card stays as it was.
4. **Filtered view:** the Closet list with a `flow` filter, not a new screen.
   - The title becomes the step's name, with a Home back button.
   - A removable "Yours · <step>" chip drops the filter and stays in the Closet. The tab bar leaves the flow view too.
   - The other filter chips still work inside it.
   - The "without a tracked state" footer appears only in flow views, because the plain Closet list shows every garment.
5. **Icons:**
   - Standby pile uses MDI's tshirt-crew-outline in the panel, matching the app's SF Symbol "tshirt" (Heather's review; the drawn pile was dropped).
   - Hamper, dryer and hanger are drawn line icons.
   - The shared icon map gains `flow-standby` (tshirt), `flow-bin` (basket), `flow-drying` (dryer) and `flow-closet` (hanger), with MDI equivalents.
   - Each icon is tinted with its state colour on the accent tint.
   - Review answers: one tap target per step, so "+N to put away" doesn't open its own view; the flow's Closet step doesn't link to each closet, because the Closets tiles already do.
6. **`garment/list`:** read policy, the caller's own active garments, sorted by name, with signed photo URLs. It also returns `flow`, so the app can refresh the counts and the list in one call. Without `state` it lists all of them.
7. **Live updates:** the counts are part of `data`, so the existing change push refreshes them. No new event.

# Decisions (v0.3.14)

Heather's answers to the v0.3.13 review, plus fixes from the iOS app review. Choices made without asking. Each line: decision, then reason.

1. **Roles summary:** "14 of 19 roles filled · 1 calculated · 4 not available". The "on this washer" tail is dropped to keep it on one phone line. Parts with a count of 0 are left out.
2. **Typed time roles:**
   - Time remaining needs device class `duration` or a unit of min, s or h, and is never a timestamp. Completion time needs a timestamp.
   - The rule's units check accepts device class duration in place of a unit; a timestamp class rules the entity out even when it's named "remaining" and in minutes.
   - The same check runs when settings are read (a wrong kind is dropped, so Time remaining shows as calculated) and when roles are saved (`invalid_role_entity`). The kind check runs before the duplicate check, because it explains more.
   - Heather's fixture still doesn't reproduce the duplicate: its Completion time sensor has no unit, so the old matcher never scored it for Time remaining. The likeliest remaining source is a pick in the role picker, which lists every entity of the device; saving now refuses that.
   - An entity with no state at the moment isn't judged, so an unavailable washer doesn't lose its roles.
3. **Rewrite on save:** every washer save writes the cleaned roles (no duplicates, no wrong kinds). Nothing is rewritten at startup.
4. **Done, I set it:** `load/dry_set` (tap policy, so members running a load can use it) sets `dry.hand_done` on the load. The plan screen before starting still shows the steps.
5. **Resume:**
   - `can_resume` needs the remote-start rule (remote start on, device mode, not status-only, not in fallback), and members' views always say false.
   - The websocket refuses a member's resume with `remote_start_admin`.
   - A notification has no caller, so its Resume button is offered only when the load's starter is an admin, and the action checks that again.
7. **Privacy and README (iOS distribution):**
   - PRIVACY.md lives at the repo root, so its GitHub URL can be the App Store privacy policy URL.
   - It names the fit guardrail (weight, measurements and fit scores never leave Home Assistant) and the optional purchase-email account, because both are real data paths.
   - Settings → About is a new card: the version, "Privacy policy" and "Help and bug reports", each opening in a new tab.
   - The README's new sections come first; the feature sections are kept as they were. Removal became Uninstall (with the app), and Data and privacy became Privacy, keeping the storage details.
   - The compatibility table says app builds need server 0.2.6 or later (the `hello` handshake), because the app's real minimum isn't in this repo. Heather updates it as builds ship.
6. **Clean counts:** `data.clean_to_put_away = {total, by_person}`. Members get only their own count, and `total` is their own, following "members see only their own data". The sensor keeps its attributes and now uses the same count.

# Decisions (v0.3.13)

Heather checked v0.3.12 on her phone: Find washer works and linked her SmartThings washer. These are the fixes from that check. Choices made without asking. Each line: decision, then reason.

1. **Find washer:**
   - Never offered: Laundry Hub's own device(s) (any entity from this integration, or an entity id with `laundry_hub`, which covers HACS's update entity), and devices whose entities are all media players.
   - A **candidate** needs a washer signal: a filled machine-state or job role, or "washer", "dryer" or "washing" in the model or entity ids. "Laundry" alone doesn't count, since a speaker can be called that. It also needs at least 4 roles filled.
   - Candidates sort by roles filled, and the first is marked `best`. Everything else is returned as `others`, shown under a collapsed "Other devices (N)" and still pickable.
   - With no candidate, the reason now describes these rules.
2. **One entity per role:**
   - Detection already gave each entity one role, and Heather's fixture reproduces no duplicate, so where her duplicate came from isn't confirmed.
   - It's now guarded at every layer: saved configs drop a duplicate (the later role in the role order loses) when read, and saving roles refuses one (`duplicate_role`).
   - Machine state and job may share one entity, because some brands report the phase there.
   - "Time remaining" with no sensor of its own but a completion time is reported as derived ("Calculated from Completion time"). The machine's end time was already worked out from the completion time first.
3. **Role names:**
   - A pick shows the entity's friendly name, with its id on a second, smaller line under the picker.
   - An entity without a name of its own shows as the device name and the role ("Washer · Start"), or the domain if it has no role.
   - Native pickers can't show two lines per option, so options show names only and the chosen entity's id sits below.
4. **Roles collapsed:**
   - Picking a washer no longer opens the roles form; Roles opens it.
   - The washer config carries `roles_text`, `roles_filled`, `roles_missing` and `roles_derived`.
   - Unfilled roles are listed as "Not exposed by this washer: …", each still pickable by hand.
5. **Drying by hand:**
   - For a washer-dryer, the machine-dry group is flagged `by_hand` unless a linked washer in device mode exposes a dryer heat, dryness or dry-time role.
   - The plan and load carry `hand_text` ("Set drying on the washer: Low · Less dry · 60 min"), shown on the plan and load card, and the take-out notification adds "set them by hand".
   - Nothing about drying is listed under `applied` unless it really was applied.

# Decisions (v0.3.12)

Settings page cleanup (the iOS app will match). Choices made while building v0.3.12 without asking. Each line: decision, then reason.

1. **Power sensors** are now strict: device class `power` and unit W or kW, live (not unavailable or unknown).
   - That drops v0.3.10's "any sensor in W" without a device class; HA's power sensors set it.
   - Order: SPAN (by name or the `span_panel` integration), then likely washer meters (plug, clamp, circuit, washer…), then the rest by name. At most 60.
   - Each carries `watts` (kW converted) and `source` (`span` / `likely` / `other`).
   - `washer/power_candidates` (admin, capability `power_candidates`) returns that list. The washer config carries it too while in power mode, so the panel needs no extra call.
2. **Validation:** `washer/config` refuses a `power_entity` that doesn't exist or isn't a power sensor (`invalid_power_sensor`); `null` clears it. A sensor saved earlier that's no longer listed still shows in the picker, so it can be seen and changed.
3. **One save model:** every Washer control saves on change and shows "Saved" (mode chips, the sensor picker, number fields on blur or Enter, checkboxes). The roles form keeps its own "Save roles", since it's a batch of picks.
4. **Order:** linked washer, then mode, then options. The mode is three short chips with one helper line; "Linked washer" is disabled until a washer is linked.
   - "Off" is no longer offered in the panel (it's still accepted by the API).
   - The roles form shows only while a washer is linked.
5. **Options:** "Put the bin's settings on the washer" and "Start it remotely" are disabled with "Link a washer first" until a washer is linked. Remote start appears only for admins; members get a one-line washer summary, not the section.
6. **Zone rows:**
   - The whole row is a button that opens the settings form below it, with the chevron turning.
   - Line 2 is the summary plus "Light: …" only when a light is assigned.
   - One hint appears under the dry types when no zone has a light.
   - A swatch whose colour is close to white gets a 1 px border.
7. **Dry-type summaries** join with " · " like bins: "Medium · Normal dry · 60 min".
8. **Closet badge:** it sits inside an icon wrapper, off the icon's top-right corner (18 px, with a ring in the card colour), on the phone tab bar. The wide top tabs keep the inline badge.
10. **"Find washer"** (Heather: "does nothing visible").
   - **Cause not confirmed:** her Home Assistant couldn't be reached from here (connection failed), so her log couldn't be read.
   - **What the code shows:** in v0.3.11 the click handler was wired and errors raised a toast. But the result appeared as a plain list (or a one-line "No washer found") below the button, and the call gave no visible sign while it ran. A slow or empty answer looked like nothing happened.
   - **Now:** the search opens a sheet at once with a spinner, then shows candidates (name, integration, "N of 19 roles", washer-dryer), or "No washer found" with the reason and "Use Manual mode". An error shows in the sheet with "Try again".
   - Every search logs `Washer search: N candidate(s): …` at debug. Heather's SmartThings washer is found with 14 of 19 roles; earlier reports said 15, which was a miscount.
   - Searching never links anything; picking does.
11. **"Change in HA"** is removed from the panel's Settings header; the per-section "Change in Configure" links stay. The iOS app keeps its own button.
9. **No entity-like placeholders** anywhere in Settings: the weight, notify and calendar fields got plain descriptions too.

# Decisions (v0.3.11)

Heather's answers to the v0.3.10 questions:
- Q1: she'll check 120 V vs 240 V before Dec 15; the wiring advice stays.
- Q2: yes to "Calibrate drying" (about 80% of the median drying draw, confirmed before saving), also offered from a load where drying wasn't detected. Also catch a spin that goes straight into drying.
- Q3: no "by store".

Q1 update: Heather will use her SPAN panel's circuit sensor once SPAN's local API reaches her MLO panel, and Manual mode until then. Her washer circuit is 120 V / 20 A and idles at 1–5 W, so 5 W false-triggers: the running default goes to 15 W, and calibration also sets it from the idle baseline.

Queued earlier and also in v0.3.11: the HA deprecations, `care/undo_learned`, and remote start for admins only.

Choices made while building v0.3.11 without asking. Each line: decision, then reason.

1. **Power curve:** power-mode loads keep `[minutes, watts]` readings: one per change, at most 3000, stored with the load and never sent to clients. It only feeds calibration.
2. **Calibration:**
   - The dry phase starts at the recorded spin drop, or at the end of the wash portion (the bin's cycle length) if there was no drop. Readings under the running threshold are left out.
   - The median is time-weighted (each reading counts for how long it lasted).
   - The proposal is 80% of it, rounded to 10 W. It's kept as `washer.calibration` until saved or discarded; "Calibrate drying" arms `calibrate_next` for the next washer-dryer load in power mode.
   - If a load shows no drying, it stays armed.
2b. **Idle baseline and running threshold:**
   - Idle readings come from two places: one sample a minute while calibration is armed and no load runs, and the load's readings under 50 W before its first high reading or after its last one.
   - The proposal sets "Running above" to max(3 × idle peak, 15 W), saved together with the drying level.
   - The default is now 15 W. Saved configs still holding the old 5 W default read as 15 W unless the value was set by hand (`threshold_set`).
   - SPAN circuit sensors (by name or by the `span_panel` integration) are listed first in Re-detect.
3. **No-dip drying:** with no spin drop, a draw at or above the drying level for 5 minutes counts as drying once the wash portion has passed (`wash_ends`). Before that, water heating can't trigger it.
4. **Deprecations:**
   - Device lookups now go through each config entry with `device_registry.async_entries_for_config_entry`, skipping Laundry Hub's own entry. Nothing uses `registry.devices` as a mapping any more.
   - A device's entry is read from `config_entry_id`. Older cores, which predate that field, use the `primary_config_entry` field. The deprecated `config_entries` property is never read.
   - Manufacturer and model are read only from full device entries, never from child devices.
   - A test makes HA's `report_usage` raise during device lookups, detection, auto-link, Re-detect and the station checks.
5. **Undo:**
   - A phone tap into another bin stores the undo record on the garment: event id, previous bin, the rule it touched and that rule as it was before.
   - `care/undo_learned` (and the notification's Undo) puts the bin back and marks the wash bin unconfirmed. If the tap created the rule and nothing else used it, the rule is removed; if it changed an existing rule and nothing else used it since, the rule goes back to how it was; otherwise only this tap's use is taken off. A wrong or already-undone `event_id` gets `unknown_event`.
   - The tap result returns `event_id` and `learned`.
6. **Remote start:**
   - `load/start` sends the start command only when the caller is an admin, passes `confirm_remote_start: true`, and remote start is enabled with the washer's remote control on.
   - Members' requests are never started remotely, but settings are still applied.
   - `data.washer.remote_start_allowed` is false for members. For admins it says whether remote start is on and possible. The panel asks admins "Start the washer remotely too?" (Cancel still starts the load, without starting the machine).

# Decisions (v0.3.10)

Heather's answers to the v0.3.9 questions:
- Q1: yes after Dec 15. The meter depends on the wiring: a 15 A smart plug on 120 V, or a CT clamp or SPAN circuit on 240 V (SPAN isn't set up in HA yet). Accept any W sensor, make the threshold and quiet period adjustable, and detect a combo's drying phase from power.
- Q2: a matched card's person goes to its garment (new matches), plus a one-time "Assign all to…" and "Review one by one". New garments default to their creator.
- Q3: no laundry station yet. Flash 0.3.9+ when the stations are built; older firmware stays compatible.

Choices made while building v0.3.10 without asking. Each line: decision, then reason.

1. **Power sensors:**
   - Any live sensor in W or kW (or device class power) is offered, at most 40.
   - Likely meters sort first: names with washer, laundry, dryer, plug, outlet, clamp, CT, circuit or SPAN.
   - kW readings are converted to W. `washer/devices` now also returns `power_sensors`.
2. **Settings:** `power_threshold` (5 W), `power_quiet_minutes` (5, 1–60) and `power_dry_watts` (700 W) are all in Settings → Washer. The 120 V / 240 V wiring advice is shown there and in the docs.
3. **Drying from power** (washer-dryer, power mode):
   - A "spin drop" is a reading under the running threshold after at least 15 minutes running.
   - After a spin drop, a draw at or above the drying level for 5 minutes counts as drying, and "take out before drying" goes out.
   - The 5 minutes and the 700 W default sit above a final spin's burst. Early pauses and water heating don't count, because no spin drop has happened yet.
   - The cycle-length timer stays as a backup, 30 minutes after the expected end of the wash.
   - These are heuristics, adjustable by the drying level; not tested on real hardware.
4. **Owners from cards:**
   - On match, a card with a person gives that person to an unowned garment. Assigning a person to an already-matched card does the same.
   - A garment that belongs to someone else is never changed. Older matches aren't changed retroactively; "Assign all to…" covers them.
5. **Assign all:** `garment/assign_unowned {owner}` (admin) gives every active garment without an owner to one person, after a confirm. "Review one by one" opens the Closet with the new "No owner" filter.
6. **Creator default:** admins creating a garment without saying whose get themselves; sending `owner: null` (the Add form's "No owner") keeps none. The Add form preselects the acting person. Members always own what they create, and smart add already defaulted to the person adding.

# Decisions (v0.3.9)

Heather's answers to the v0.3.8 questions:
- Q1: Pause washer, then Resume, only when the washer is linked and its remote control is on; never automatic.
- Q2: her washer as a washer-dryer, settings auto-applied, remote start off. Fall back to Manual when SmartThings ends (Dec 15, 2026).
- Q3: a "Clean (to put away)" tile and a sensor.
- Also: "(suggested)" in the laundry notifications and lists.
- v0.3.6 shipped (release v0.3.6, `c39e738`): calendar events' own start/end, per-person "Evening ends at", and the weather entity in Settings. Nothing to redo.

Choices made while building v0.3.9 without asking. Each line: decision, then reason.

1. **Pause and Resume:**
   - Both use the mapped `start` select's own options (`pause`, and `run`/`start`/`resume`).
   - They're offered only when: the washer is linked in device mode, it's not status-only and not offline, the remote-control sensor is on, and the machine is running (Pause) or paused (Resume).
   - Pause on the notification sends a follow-up notification with Resume.
   - The take-out notification offers Pause only on a washer-dryer, where it matters.
2. **Auto-link** (Q2):
   - It runs only while nothing was ever saved for the washer, during the first 30 minutes after start, and only when exactly one appliance with a known profile is found.
   - It sets device mode, washer-dryer from detection, apply settings on, remote start off, and logs one info line.
   - Any save, even switching to Manual, stops it for good.
3. **Offline fallback:**
   - The check runs every minute. "Gone" means every mapped entity is missing or `unavailable`. After 10 minutes the washer switches to Manual and keeps `fallback {since, previous_mode, device_name, device_id}`.
   - A running device-mode load becomes a manual load, and the timer finishes it.
   - One info line is logged at the switch. Nothing is logged after it: manual mode doesn't follow entities, and Laundry Hub writes nothing to the washer.
   - Re-detect offers other washer-like devices with live entities, and live power sensors named washer, laundry or dryer, but not the old device. Choosing one, or any change to mode, device or roles, clears the banner.
   - It never switches back by itself, because SmartThings coming back isn't the expected path.
4. **Settings as instructions:** every plan carries `instructions`: cycle, temperature, spin, soil, detergent, softener, options, the machine-dry choice, and notes. The panel shows them whenever the washer isn't in device mode, so in Manual too.
5. **"Clean (to put away)":** `put_away` with location `laundry`, as in v0.3.8.
   - The sensor is household-wide, like the other count sensors (Home Assistant entities can't be filtered per user). Its attributes are names and a count per person.
   - The app and panel tile read `data.garments`, which members get filtered to their own.
6. **"(suggested)":** shown for any garment whose care isn't fully confirmed:
   - in the "right?" question, which now reads "Darks · Hang rod (suggested) — right?";
   - against each take-out line;
   - in a count of machine-dry garments with care still suggested;
   - on the Wash a bin and load lists.
7. **Try-on from an unassigned card** (appended):
   - `tryon/from_card` takes `owner`. With no owner on the card, it's assigned to `owner` (admins) or the acting person, then the try-on is made.
   - An admin who isn't a household person and gives no owner gets `owner_needed`.
   - Members may act on an unassigned card only for this command and only for themselves (`unauthorized` otherwise), so a member can't claim cards for others.
   - Assigned cards keep their owner; `owner` is ignored.
   - `data.me` tells the panel and app who the acting person is, for preselection. Capability `tryon_assign`.
8. **Stats sensors** (appended):
   - They're made for every person who owns a non-draft garment. They're no longer tied to owner settings or try-ons, and need nothing else set up.
   - They're added on the next change and removed when the person entity is removed or owns no garments any more. Stale registry entries are pruned at start.
   - On Heather's install (v0.3.5) her Home Assistant shows the count sensors but no per-person ones, all counts at 0, and no Laundry Hub errors. The likely reason is that her garments have no owner yet, which no setting can fix, so Settings → Wardrobe now says "N garments have no owner yet".
9. **Station "check":**
   - A new feedback result, `check`: bright amber, three blinks. It's sent for a laundry tap that puts a garment whose care is `to_confirm` into the wash.
   - It's only sent to stations whose device reports firmware 0.3.9 or newer (`sw_version`). Older stations get `known`, because their firmware would show unknown results as red errors. The phone's "— right?" goes out as before.
10. **`owner/settings`** (and `data.owners[*]`) gain `owner`.


# Decisions (v0.3.8)

The request said "add to v0.3.7, or ship as v0.3.8 if v0.3.7 is already scoped".
- Part A (care suggestions) was already built as v0.3.7 (PR #19). It was merged and released before this work started.
- Part B (washer and dryer settings), plus the one new item in A (confirming wash bin and dry type separately), ship as **v0.3.8**.

Choices made while building v0.3.8 without asking. Each line: decision, then reason.

1. **Drying is per garment** (the correction). A bin's settings are wash settings only. Each garment's own dry type and that dry type's settings decide how it dries. A load is grouped by dry type into "dry in machine" (dry types whose method is `machine`) and "take out" (hang, flat, drip).
2. **Settings live in the hub's store, not the config subentries:**
   - `zone_settings[zone_id]` holds only what you changed.
   - Defaults come from the zone's name every time, so a rename picks up new defaults.
   - Bin defaults by name:
     - "Delicates": Delicates, low spin, light soil, less detergent, 45 min, mesh bag.
     - "Lights & whites": warm, softener/bleach compartment standard.
     - "Reds" and "Darks": cold, medium spin, wash with like colours.
     - "Towels"/"Bedding": hot, extra rinse.
     - Anything else: Normal, cold, high spin, 60 min.
   - Dry type defaults by name: "flat" lays flat; "hang", "rod", "line" or "rack" hang; "drip" drip-dries; "low" or "delicate" is machine low / less dry; anything else is machine medium / normal.
3. **One vocabulary, mapped to each machine:**
   - Values use one scale per setting, for example water temperature tap_cold < cold < warm < hot < extra_hot.
   - They're matched onto each entity's own `options` by exact name, then synonyms, then the nearest number (Home Connect's `…_g_c_40`, spin rpm), then the nearest position on the scale. Nothing is hard-coded per brand.
   - Dryer heat is matched "at most", so it's never hotter than asked.
4. **Roles:**
   - The 19 roles are filled by keyword rules over each entity's id, translation key and name, plus device class, unit and options.
   - A profile (SmartThings, Home Connect, LG ThinQ, GE Home, Miele, Whirlpool) only adds preferred translation keys. Each entity serves one role at most.
   - Heather's SmartThings washer (WD53DBA900, 25 entities) is the test fixture. Every role it has is filled correctly, with and without the profile.
   - It exposes no dryer heat or dryness selects, so the combo's dry choice is shown and notified but can't be set on that machine.
5. **Washer-dryer detection:** its job options include a drying phase, or it has dryer heat or dryness entities. Heather's job states include `drying`, so it's detected as a combo. It can be switched off.
6. **Phases from job states:**
   - `finish`/`complete`/`done` and `wrinkle_prevent` mean finished; the clothes are dry and it only tumbles.
   - `dry` and `cool` mean drying; `spin` means spinning; `none`/`idle`/`ready`/`delay_wash` mean idle.
   - Anything else (wash, rinse, pre_wash, weight_sensing, air_wash) means washing.
7. **"End of spin"** is the job leaving `spin`, or reaching `drying`. Laundry Hub doesn't pause the machine; it notifies. On Heather's Samsung, spin goes straight into drying, so the take-out list arrives as drying starts. Pausing remotely is a suggested next step.
8. **Applying settings** happens when a load starts, only while the machine isn't running, and only for mapped writable roles whose value differs.
   - On by default with a linked washer; it can be turned off.
   - **Remote start is off by default.** It's only sent when it's turned on and the machine's remote-control sensor is on.
   - Profiles marked "status only" (Whirlpool) never write anything.
9. **Power-sensor mode:** above the threshold (default 5 W) means running; below it for 5 minutes after running means finished. A power sensor can't see the spin end, so a washer-dryer's take-out list uses the bin's cycle-length estimate, as in manual mode.
10. **Manual mode is the default,** so "Start load" works with nothing linked:
    - The wash phase lasts the bin's cycle length.
    - The drying phase lasts the longest machine-dry type's time (60 min if unset).
    - "Wash done" and "Load done" skip ahead.
11. **Separate dryer** (washer-dryer off): when the washer finishes, machine-dry garments go "in the dryer" (state drying) and the rest hang. The dryer phase ends on its timer or with "Load done", and then machine-dry garments are clean. A washer-dryer that finishes without ever reporting a drying phase leaves machine-dry garments drying, not clean.
12. **"Clean, not put away yet" isn't a new state.** It's `put_away` with location `laundry` (a station that already exists), so the app API stays additive. A closet tap moves it as usual. History entries say `event: "clean"`, `station: "load"`, `state_source: "load"`.
13. **One load at a time** (`load_running`); it's stored, so a restart picks it up.
    - Starting needs `TAP` permission, so the household can run laundry. Set-up (`zone/settings`, `washer/*`) is for admins only.
    - Members see the load and plan counts, but only their own garments by name. Members get no take-out text or "because of" reason, since those name other people's clothes.
14. **Notifications** go to the person who started the load (their notify target), else the default notify target.
15. **Care, wash bin and dry type separately** (A, item 7 of the correction):
    - `care_confirmed: {wash_bin, dry_type}` is on every garment view. `care/confirm` takes `fields`, and `care_status` is `confirmed` once both are.
    - A phone tap into another bin confirms only the wash bin (this changes v0.3.7's behaviour).
    - A rule can now cover just one field; the other comes from the usual guess.
16. **A station tap can't choose a bin** (one reader for the whole laundry room), so in A item 3 the bin choice comes from the phone tap, as in v0.3.7. A station tap asks "… right?".

# Decisions (v0.3.7)

Heather asked for this as an addition to v0.3.6. v0.3.6 was already tagged and released, so it ships as **v0.3.7**.

Choices made while building v0.3.7 without asking. Each line: decision, then reason.

1. **Where a suggestion comes from, in order:**
   - a learned care rule (confidence 0.95);
   - the AI, which picks from the household's own bin and dry-type names and says how sure it is;
   - a local guess from colour words, delicate materials and care text (0.3–0.6).

   A rule wins over the AI, so a correction sticks. An AI answer naming a bin the household doesn't have falls back to the local guess.
2. **Confirmed or to confirm:**
   - "Accept" confirms only when confidence is at least 0.75. Below that, or with "Decide later", the garment is `care_status: "to_confirm"`.
   - An explicit bin/dry choice always confirms.
   - Garments from before v0.3.7 are `confirmed`.
3. **What the AI sees:** name, brand, type, colours, material, care text, and the bin and dry-type names. No photos, size, fit, weight or measurements.
4. **A care rule's key** is the garment's first colour, first material and subtype (or type), for example "red cotton t-shirt".
   - Matching is most specific first: colour 4, kind 2, material 1.
   - A rule never matches when a field it sets differs from the garment's.
   - Rules are household-wide (laundry is shared) and capped at 200. Members can list them; only admins delete (`care/rule_delete`), in Settings → Care rules.
5. **The natural moment:**
   - The first laundry tap of a garment still to confirm asks once ("asked" is stored, so never twice).
   - A **phone** tap offers every bin (`in_wash:<bin>`) while care is unconfirmed. Choosing a bin other than the suggestion confirms the wash bin and learns a rule silently. The notification says "Got it: … goes in Darks from now on." with Undo, which restores the bin, puts it back to confirm and forgets a rule used only once.
   - A **station** tap can't choose a bin, so it sends "Darks · Dryer — right?" with Yes / Change. Change opens the garment in the panel.
   - Opening the garment in the panel shows the same question. The app does this with `care/confirm`.
6. **Bulk confirm:** `care/bulk_confirm` takes per-row `items` (own garments) and/or `accept_high`. "Accept all" never learns rules, because nothing was changed. It returns the garments still to confirm as views, so the app can redraw the list without another call.
7. **Never blocking:** unconfirmed garments keep the suggested bin and dry type in their normal fields, so sorting, lights and counts work as before. The panel adds "(suggested)" next to them.

# Decisions (v0.3.6)

Heather's answers to the v0.3.5 questions:
- Q1: 21:00 stays the default, as a per-person "Evening ends at".
- Q2: no extra push for a weather-driven remake.

Choices made while building v0.3.6 without asking. Each line: decision, then reason.

1. **Calendar shifts:**
   - A timed work/uniform event gives the shift its own start and end (`shift_from: "calendar"`). When several fall on one day, the earliest wins.
   - The before-shift push is due an hour before that start, and the forecast window is the event itself.
   - All-day events have no times, so they fall back to "Shift start" + "Shift length" (`shift_from: "shift_length"`), as do weekly-plan, rotation, inferred and override days.
2. **A timed event belongs to the day it starts.** Its tail makes the next day a work day only if it runs past noon. So a 24 h shift 06:30 Mon → 06:30 Tue leaves Tuesday a day off, but a 36 h deployment still counts. Away still wins whenever an away event touches the day.
3. **The window label** is stored on the answer as `window_label`:
   - "Shift 06:30–06:30 from calendar" or "Shift 07:00–07:00 shift length";
   - "Day 07:05–21:00" for days off (from the later of the morning time and now, to "Evening ends at");
   - "Next 12 hours" on demand.

   A weather-driven remake keeps the label of the window it re-checked.
4. **Weather in Settings:**
   - The chosen entity's name and id, and whether it offers hourly / twice-daily forecasts (from `supported_features`).
   - Without one, it recommends `weather.kdec_daynight` when it exists on this Home Assistant, else the first weather entity with an hourly or twice-daily forecast. It never picks one by itself; you choose it in Configure.

# Decisions (v0.3.5)

Heather's answers to the v0.3 questions:
- Q1: leave v0.3.2 unreleased (its changes ship in v0.3.3+).
- Q2: no bundled size charts; try-ons and fit answers learn sizes.
- Q3: Linen & Teal stays the default look.
- Q4: drafts stay out of data/changes/stats/suggestions, but the iPhone app lists and reviews them through `garment/drafts`.

Choices made while building v0.3.5 without asking. Each line: decision, then reason.

1. **Drafts for the app:**
   - `garment/drafts` adds `edit` (with `edits`) and `keep` with `edits`, so the swipe queue can fix a field and keep in one call.
   - Each draft carries a `draft` block: `created`, `read_by` (`ai` / `none`), `fields_read`, and `duplicates`, which leaves out the draft itself.
   - The answer adds `count`, `action` and `done`. Admins can filter by `owner`; members can't change the owner (`owner_not_allowed`).
   - Drafts are listed oldest first, the order they were shot.
2. **Forecast source:** `weather.get_forecasts` hourly first, then twice-daily, then the current reading. A forecast period counts if it overlaps the window (hourly rows are 1 h, twice-daily 12 h). The daily forecast isn't used: its periods are too coarse for a shift.
3. **What's taken from the forecast:**
   - the high and low (templow counts toward the low);
   - the highest chance of rain;
   - the strongest wind (converted from mph, m/s or knots to km/h);
   - a rain condition if any hour has one, otherwise the most common condition.

   The warmth target comes from the average of the high and low.
4. **Layering:** an outer layer is suggested when the warmth target is 3+, the low is under 12 °C, there's rain (a rainy condition or a 50 %+ chance), or the wind reaches 30 km/h.
5. **The hours you're out:**
   - On work/uniform days: the shift, from its start for `shift_hours` (new setting, default 12; a calendar event's start is used when it has one).
   - On other days: from the morning push time to 21:00.
   - On demand: the next 12 hours.
   - A window that's already partly over starts now.
6. **Kept across restarts:** the latest answer per person, with its `generated_at`, `weather` (including the window) and responses, is stored in the person's settings (`suggestions_latest`, not shown in owner views).
7. **"Older than the day type's start"** = generated before local midnight of today, or the day type has changed since (for example an override to away). Starting "the day" at midnight rather than at the shift start means a suggestion pushed an hour before a shift isn't immediately stale.
8. **"The weather changed significantly"** = a fresh forecast for the rest of the same window gives a different warmth target, rain or layering, which is what would change the clothes. Small temperature moves don't count.
9. **Regeneration** runs in the 15-minute check, with local ranking only (no AI cost each time the weather moves). The reason is recorded as `refreshed_because`. Stale answers are left out of `data.suggestions` until they're regenerated. Asking explicitly (`suggest/get`) still uses the AI.

# Decisions (v0.3.4)

Choices made while building v0.3.4 without asking. Each line: decision, then reason.

1. **Link reading order:**
   1. Shopify `<product>.js`, then `.json` (any URL with `/products/<handle>`; not a Shopify store → skipped);
   2. JSON-LD / Open Graph / Twitter (the v0.2 parser);
   3. the page's visible text read by AI (scripts, styles and SVG left out; 12,000 characters at most; no cookies, ever);
   4. a screenshot read by AI, offered when the page can't be fetched (blocked, timeout or unreachable → `import_needs_screenshot`).

   `method` is `store_data`, `ai_text`, `ai_screenshot` or `ai_photo`, shown as "Read from store data" / "Read by AI…".
2. **Size:** the URL's `?variant=` wins, then a size passed in (a card's size), otherwise `sizes` lists the page's sizes and `size_needed` asks for one. Shopify `.js` prices are in cents, `.json` prices in units; both handled.
3. **New commands, old ones kept:** `import/preview` and `import/save` (apply with the user's edits; without `garment_id` it creates an untagged garment). The v0.2 `import_product_url` / `import/apply` (admin only) still work unchanged for older apps. Members may use the new ones for themselves (the owner is forced), as they can already create garments.
4. **The editable preview** sends `edits` (name, brand, size, colour, material, care, store, price). They replace what was read before saving. Colour and material go through the fixed vocabulary as always.
5. **Refresh from link** is on demand only (no polling). It fills only empty fields; anything the user edited (`provenance: user`) or that is already set is never touched. Photos are added only when the garment has none. The name is never changed.
6. **"New garment from this"** is one server call (`purchases/new_garment`). The card is matched first (its size, colour, price, order date and store win), then the email's product link is read and only fills gaps (photos, material, care, styling, related). Finding a product page by name on the store's site isn't done (no reliable way across stores): it only runs when the email had a link.
7. **Styling:**
   - Up to 6 of the page's other product images and in-page `<img>` photos (logos, icons, sprites and placeholders skipped) are fetched through the SSRF guard, offered to the AI as throw-away scans, and deleted.
   - Only the text is kept: `styling_notes` (notes + occasion + fit as worn, ≤ 400 characters) and `styled_with` (≤ 6 garment-type phrases, lower case).
8. **Related items** (≤ 8): JSON-LD `isRelatedTo` → "Pairs with", `isSimilarTo` → "Similar", and Shopify's `/recommendations/products.json` → "Similar". "Complete the look" HTML widgets aren't scraped, because they differ per store and are usually rendered by scripts. Links are stored without tracking parameters; nothing is ever added to a cart.
9. **Owned match:** a garment the person owns whose kind (subtype) appears in the descriptor ("wide-leg trousers" → their trousers), with colour and fit words as tie-breakers. **Duplicate check:** same subtype and the same first colour ("You have 3 navy cardigans").
10. **Suggestions** add 0.25 to an outfit where one garment's `styled_with` names another's kind, and note "Styled like the store photos" (local and AI outfits).
11. **Photos first:**
    - 1–3 photos are read together (front, label, care tag) into brand, size, material, care, colour, type and kind.
    - The first photo is kept as the garment's photo; the others are only read.
    - Without an AI entity it still works: the photo and a name to fill in.
12. **Bulk drafts:**
    - Up to 20 photos, each read like a single photo-first add.
    - Each becomes an untagged garment with lifecycle `draft`.
    - Drafts are left out of `data.garments`, `changes`, counts, stats, suggestions and sensors. They're listed in `data.drafts` (members: their own) and reviewed with Keep / Edit (opens the garment) / Discard (deletes it and its photos).
13. **Smart default owner:** members always themselves. For admins, a size line in the name or size (Kids, Girls, Boys, Toddler, Baby, Youth, Men's, Women's) picks the person most often assigned that line on purchase cards, otherwise the admin's own person. They can change it in the preview.
14. **Clipboard:** the Add page asks the browser for the clipboard once when opened. If it holds a product link, "Use link from clipboard?" appears; without permission nothing happens. Pasting a link into the Add page's link field starts the import straight away (typing doesn't).
15. **Tracking parameters stripped:** utm_*, fbclid, gclid, gclsrc, dclid, msclkid, mc_cid/mc_eid, _ga/_gl, igshid, yclid, twclid, ttclid, srsltid, ref, ref_src, spm, campaign_id, ad_id, cmpid, irclickid. Other parameters (`variant`, `color`) are kept.

# Decisions (v0.3.3)

Choices made while building v0.3.3 without asking. Each line: decision, then reason.

1. **`design/tokens.json` is the one spec.**
   - Colours are copied from the iOS app's `LaundryUI/Tokens.swift` (light/dark); a test checks they match. Type, spacing, radii and touch size come from the panel's existing tokens.
   - New: laundry-state colours, three shadows, and a 29-icon mdi ↔ SF Symbol map.
   - `script/gen_tokens.py` writes `frontend/tokens.css`, keeping the CSS variable names the panel already used, so no panel CSS had to be rewritten. CI checks it's up to date.
2. **The default look is Linen & Teal, not the HA theme**, as the brief says. Before, surfaces and text followed HA theme variables by default. Now only "Follow HA theme" does that (it also switches the accent). Dark mode still follows HA's dark mode switch.
3. **Narrow layout = ≤ 600 px wide or HA's `narrow` flag** (the switch was 900 px). Between 600 and 900 px the top bar with segmented tabs is used, now with a Scan pill.
4. **Scan on the web** waits 2 minutes for any station tap, with a live countdown sheet:
   - a known garment opens;
   - an unknown tag starts Add with the tag filled in;
   - no tap ends with "No tag tapped".

   It's client-side only, using the taps the panel already receives, so there's no server change and no conflict with "Attach tag" sessions.
5. **The tab bar and Scan stay visible over the garment page** on phones, as the app keeps its tab bar on pushed screens. Sheets (scrim) still cover it; that's listed in docs/parity.md.
6. **The garment page follows the app's order:** quick actions → status/actions → description, details, purchase → notes → tag → recent taps. The Tag section moved below the details.
7. **Review mode for purchases** (new in the panel) has the app's big buttons plus Tried — returning. Matching or marking a card moves to the next one; Skip moves on.
8. **Labels:** the purchase inbox's "Waiting" chip is now "To review", as in the app. Other shared labels already matched.
9. **Screenshot names:** the iOS repo's names without the device suffix, in light and dark (the app only has some in light). New screens continue the app's numbering (27–33) so the app can reuse the names. The PNGs are committed under docs/screenshots/panel-mobile and uploaded by CI. The check fails on layout (tab bar/Scan position, horizontal scroll, console errors), not on pixel differences, which vary between machines.
10. **The smoke test's stub and helpers moved to `tests/panel/harness.mjs`**, shared by smoke.mjs and parity.mjs. The parity run strips the XSS probe names from the demo data so the screenshots read normally.
11. **Neglect clock fix (from the v0.3 test list):** neglect counts *eligible in-season days* (clean, active, not a uniform, in one of its seasons or with none set), not calendar days. The first daily count seeds the clock with the days since the last wear, so upgrading doesn't reset every garment to zero. A wear resets it.
12. **A panel CSS reference to an undefined variable** (`--hub-accent`, from v0.3.0) is fixed. A new test fails if panel.css uses a variable tokens.css doesn't define.

# Decisions (v0.3.2)

Choices made while building v0.3.2 without asking. Each line: decision, then reason.

1. **Try-ons are their own records** (store key `tryons`, kept on save by older versions as an unknown top-level key). Fields:
   - `{id, owner, at, source, card_id, garment_id, store, store_key, order_ref, name, brand, size, price, currency, photo, product_url, outcome, reasons, note, returned_at, refund, reminded_at}`.
   - Outcomes: returning, returned, refunded, kept, not_bought.
   - Reasons: too small/big/short/long, didn't fit right, quality, colour, not as pictured, changed my mind, other (max 5).
2. **"Tried — returning" archives the card** (Restore still works) and links it with `tryon_id`. Making it twice returns the same try-on.
3. **"Returned it" adds a new lifecycle `returned`** to the fixed list (additive). Like sold and donated, it frees the garment's tags and keeps its history.
4. **Return and refund emails:**
   - Recognised by the subject (whole words: return(ed/s), refund(ed/s), return label/request, exchange; refund wins). Generic IMAP accounts let these subjects through the order-keyword filter.
   - The order number comes from the AI read of the email, else the subject.
   - They match only cards, try-ons and garments of the same store with the same order number (the same reference comparison as grouping). With several items in the order, names in the email narrow it down.
   - **They never create cards**, even if the AI calls the email an order.
   - A matched card with a garment makes a "Returned it" on that garment; a card without one makes a returned try-on.
   - A refund records the amount (the email's item total, shared between the matched items; else the price).
5. **The reason is asked by notification** (the person's notify target, else the integration's) when an email marks something returned and no reason was given. The buttons are Too small / Too big / Changed my mind; the rest are in the panel.
6. **Throw-away label photos:** a label/price-tag photo is resized and stripped like any photo, written as `scan-*.jpg`, shown to the AI through the media source only while the read runs, then deleted. Leftovers from a crash are swept at start-up. They never become garment photos.
7. **The label read** asks for brand, name, size, price, material and care, copied as printed (empty or 0 when not shown). It needs an AI Task entity (`ai_not_configured` otherwise) and fits the schema budget.
8. **In-store add:**
   - "Left it there" records a `not_bought` try-on.
   - "Bought it" records `kept` and creates an untagged garment: the name, the first wash bin and dry type, brand/size/price/store as a manual purchase. Tagging comes later, like any untagged garment.
9. **"Tried before"** matches the same owner's earlier try-on (not kept) by product link, or by the same normalised name and brand. It's shown on purchase cards, garments and the in-store form, never for the item's own try-on.
10. **Size notes** are per brand: newest first, size, outcome and reasons.
11. **Fit prior:** an unrated garment whose brand and size were returned as too small (−1.5) or too big (+1.5), or kept (0), averaged, starts with that tightness. Confidence is 0.3, below a size chart's 0.4.
12. **Totals:**
    - "Waiting for refunds" sums the prices of returning and returned items.
    - "Refunded" sums the refund amounts.
    - The 14-day reminder goes once per try-on still marked returning, then it shows as overdue.
13. **Members** see and change only their own try-ons (`tryon/update`, `tryon/delete` check the owner). A person with only try-ons still appears as a person.

# Decisions (v0.3.1)

Choices made while building v0.3.1 without asking. Each line: decision, then reason.

1. **Day types come from one of three sources per person**, stored in owner settings (`schedule`):
   - `schedule`: a weekly plan, or a rotation (pattern + start date) for 24 on / 48 off style shifts;
   - `calendar`: an HA calendar, read hourly with `calendar.get_events` for the next 14 days;
   - `inferred`: the most common day type on the same weekday over the last 8 weeks, judged by what was worn (any uniform → uniform day, any work-only garment → work day).

   Per-day `overrides` beat every source. A schedule editor lives in the panel's Settings, because members set their own.
2. **Calendar words (whole words, any case):** away = DMAT, deploy(ed/ment), travel, trip, vacation, holiday, away, PTO, leave; work = shift, work, duty, on call, 24. Away wins when both match. With "Work days are uniform days" on, a work event makes a uniform day. A multi-day event (a DMAT deployment) makes every day it covers away. The shift start is the event's start time when it starts that day, else the person's usual shift start.
3. **Contexts:**
   - Work: wear for any/work.
   - Off and away: any/off-duty.
   - Uniform: uniform garments only, plus "any" outer layers and shoes.
   - Occasion and athletic: only on request ("Occasion", "Athletic" buttons), and only those garments plus "any" outer layers and shoes.

   So athletic clothes only ever compete with athletic clothes. Uniforms never appear on other days.
4. **Candidates:**
   - The person's active garments that are put away, or out on the pile.
   - Untagged garments count only while their hand-set state is still fairly trusted (confidence ≥ 0.3).
   - Underwear, socks, sleepwear, swimwear and accessories are never suggested.
   - An undescribed uniform piece stands alone as a complete outfit.
5. **Local ranking:**
   - Availability, plus 0.3 for being on the pile.
   - Up to 0.5 for neglect (21 → 90 days; occasion clothes 21 → 180; uniforms never).
   - Minus 0.15 per warmth step away from the weather.
   - Minus 0.3 when out of season. Plus 0.3 for a rain shell in rain.
   - Minus 0.6 if worn in the last 2 days, minus 0.3 if skipped in the last 3.
   - Small minuses for a retire suggestion or a low fit score. These are local only; fit never leaves HA.
6. **Weather:** current temperature and condition of the chosen weather entity (°F converted). Warmth target: <5 °C → 5, <12 → 4, <18 → 3, <24 → 2, else 1. An outer layer is added at warmth 3+ or in rain. A forecast isn't used, because the current state works with every weather integration.
7. **Outfits:** a dress/jumpsuit, or a top plus a bottom, with an optional outer layer (shoes when described). Up to 3 outfits, with main pieces not repeated. One "wildcard" outfit is built around the most neglected main piece not shown otherwise (never on uniform days or for a tap-out suggestion).
8. **AI combinations:**
   - The AI gets up to 15 top candidates as aliases (c1…c15) with name, type, subtype, colours, pattern, formality and warmth. No photos, no fit, no weight, no measurements, no prices.
   - Its outfits are checked (valid slots, known ids, anchor included) and scored by the same local ranking.
   - When the AI and local ranking produce the same outfit, the AI's copy (with its short reason) is kept. Any AI failure falls back to local silently.
   - The structure is registered in the schema budget test.
9. **Delivery:**
   - On demand: Home → Suggest.
   - On a closet "out" tap: local only, so it's instant, and every outfit includes that garment.
   - A daily push, per person, opt-in: in the morning, or an hour before the shift on work/uniform days (morning otherwise). Never on away days, at most once a day, with "Wear this" / "Skip" buttons.
   - The latest suggestion per person is kept in memory, not stored; it's regenerated on demand.
10. **"Wear this" doesn't log a wear:** taps (or "Wore it") do. It only marks the outfit chosen. Skip adds one to each garment's skip count.
11. **"Still want this?":**
    - Asked when a garment has 8+ skips and 120+ eligible days since its last wear.
    - An eligible day is a day it was put away and active, not a uniform; counted once a day.
    - A wear resets both counts.
    - At most 2 new cards a week per person.
    - Keep resets the counts and snoozes it for 120 days. Store → stored. Donate → donated. Sell → a listing, then for sale.
12. **Listings:**
    - With AI: title, 2–4 sentences and an asking price, from the name, description, brand, size, purchase price/date and wear count.
    - Without AI: a title from brand, name and size; the description summary, colours and material; and about 35 % of the purchase price (at least 5), or no price.
    - The price goes into `sale_price`. "Rewrite" makes a new one; "Copy" copies it.
13. **Archiving frees the tag** for **sold** and **donated** garments only (they leave the house); the history is kept. Stored and for-sale garments keep their tag until then.
14. **Stats:**
    - Per person: active, non-uniform garments; worn in the last 90 days (count and %), and unworn.
    - Sensors `sensor.laundry_hub_<person>_worn_90d_pct` and `_unworn_90d`, named after the person entity, are added as people appear.
    - New garments count as unworn until their first wear. This is simple and matches "unworn".
15. **Members** see and change only their own schedule, suggestions and stats; admins see everyone's. The suggestion and listing fields are only sent when the wardrobe is on.

# Decisions (v0.3.0)

Choices made while building v0.3.0 without asking. Each line: decision, then reason.

1. **Wear logic sits outside the state machine.** `statemachine.decide()` is mutation-tested and unchanged except that it accepts the new stored state `wearing` (a closet tap puts it away, a laundry tap sends it to the wash). New `wear.py` runs before and after it. This keeps the tested core small.
2. **"Out" tap = a tap at the closet it's already put away in**, unless that closet tap came less than 60 s after putting it away (a double tap). A tap at the *other* closet still means "moved closets", as before.
3. **Wear dating:** an outing's wear is dated when it left the closet, not when it reached the hamper, so "last worn" is the day you wore it. An untapped grab is dated at the laundry tap (the only time known).
4. **Never two wears per outing:** the outing records the wear's id. "Wore it" during an outing becomes that outing's wear; a second "Wore it" answers the same entry with `already: true` (no error, so the app needs no special case).
5. **The 4-hour rule runs every 15 minutes** (and at a closet tap, in case the check was missed). So a wear can appear up to 15 minutes after the 4 hours.
6. **Pile stations** are an option (`station_roles`, set with "Pile stations" in Configure) on the existing closet stations, so no new hardware or firmware. On the pile: `location` is the pile station, state `wearing`, `out.pile: true`. Putting something straight from the closet on the pile counts as worn (one wear that day). Moving an outing to the pile carries its wear over as the pile's first, so the 3-per-out-period cap counts it.
7. **Phone actions:** `wore` = "Wore it" now; `wearing` = taken out (no wear yet); `out` = on the pile (logs the outing's wear when it came straight from the closet). They act like taps: recent taps record `wearing`/`pile` from `phone:<device>`.
8. **Attach sessions:** one at a time. Someone else's open session is refused with `link_busy` ("Alex is linking a tag — try again in 90s"); the same person on the same garment restarts theirs. The name is the HA person linked to that user, else the HA user's name cached from the websocket call, else "Someone". Members see someone else's session without its garment id.
9. **Pile reminder:** off by default, per person, needs that person's notify service (set in Settings → Wear & fit). It's sent once a day at or after the chosen time, only when something is out. Phone notifications show a single picture, so it shows the first out item's photo plus buttons for up to 3 items (Back to closet / To laundry each); the message names up to 5. The link opens the Closet.
10. **Wear stats:** `wear_count` and `last_worn` (from v0.2.8), plus `wash_count` (counted from v0.3.0 on, so it starts at 0 for existing garments) and `cost_per_wear` (purchase price / wears, rounded to cents).
11. **Fit score:** each measure maps to 0..100 (just right 100, one step off 70, two steps 20; look 1..5 → 0..100), weighted 45/30/25. Unrated measures count as 50. Confidence: 0.2 unrated, 0.4 from a size chart only, rising to 0.9 with all three rated, ×0.4 when stale (6 months) or the weight has drifted 3 % or more.
12. **Weight** is sampled once a day from the chosen sensor, kept 60 days, and averaged over 14 days. It shifts only the tightness answer (1 step per 3 % change), never length or look. Children never get weight sampling, and turning "Child" on clears the weight sensor.
13. **No size charts are bundled.** The spec asks for a starting score from body measurements and a brand chart; there's no reliable chart data to ship, so the hook exists (`SIZE_CHARTS`) but is empty, and measurements are stored for later. Without a chart the score starts at 50 with low confidence.
14. **Asking:** at the tap-out moment (an "out" tap, a phone `wearing`, or "Wore it"), after the first wear, on drift, or 6 months after the last answer; children: "Still fits?" every 3 months. Limits: opted in, not paused, 1 a day, 3 in any 7 days, one open question per garment. Skip just closes it; Pause stops all of that person's questions for 30 days.
15. **Notification buttons:** tightness as five steps plus Skip and Pause. iPhones show them all; Android shows only the first three, so on Android the full card is in the panel (the notification links there). The follow-up (length and look & feel) is a card in the panel and app, not a notification, as the spec says.
16. **Neutral wording:** "How's the fit on the {name} lately?" / "Does the {name} still fit?". Never weight, numbers or direction. Tests check the notification text.
17. **Shrinkage hint:** length rated "a bit short" or shorter, lower than before, within the first 3 washes. Shown as a care tip on the garment.
18. **Retire suggestion:** the last two rated answers are both extreme (±2, look 1, or "No" to still fits). Shown as a card with Keep it / Open; nothing changes on its own.
19. **Privacy:** `fit_feedback`, `fit_score` and `fit_state` are redacted in diagnostics, and diagnostics only say whether a weight sensor or measurements are set, never which or what. Views never include raw answers; `fit` (score) is sent only when that person turned on "Show fit scores". Owner settings in views leave out weight samples and ask times. Members only ever receive their own person's settings and can only change their own (`owner/settings`, `fit/pause`).
20. **Settings for wear and fit are in the panel** (Settings → Wear & fit), not in the integration's Configure dialog, because members need to set their own.
21. **Notify target per person** is a free-text `notify.*` service name (validated as `notify.<name>`), matching the existing global notify field.

# Decisions (v0.2.8)

Choices made while building v0.2.8 without asking. Each line: decision, then reason.

1. **No data migration was needed.**
   - Every garment already had its own ULID `id`, independent of its tags, since the v0.2 store. `uids` is a list, and an untagged garment simply has an empty one.
   - Ids, storage keys, photo filenames (which use the id), recent taps, `wear_log` and entity unique_ids are untouched. There are no per-garment entities, and the sensors' unique_ids don't depend on garments.
   - Two new stored fields, `state_source` and `state_updated`, default to null. A v0.2.7 store loads unchanged, and the test checks that every other stored key is identical after a reload.
2. **Old uid-style refs keep working everywhere** (`resolve_garment` already accepted an id or a tag UID). Views add `tagged`, `state_source`, `state_updated` and `state_confidence`. This is additive, so `api_version` stays 1. Capability: `untagged_garments`.
3. **"Never claim a location you don't know":**
   - An untagged garment's `location` is always null. `put_away` with a null location means "clean, somewhere", shown as "Put away".
   - The validity rules and the store's auto-repair accept that for untagged garments only. Creating an untagged garment with a location is refused (`untagged_location`).
   - Removing a garment's last tag clears its location, since no station can vouch for it any more.
4. **Untagged garments are never "missing"** (no station can see them), and they're left out of `count()` and `per_zone()`, so they never appear in the closet, in-wash or drying sensors or the bin counts. Unknown-tag flows only ever deal with tags, so untagged garments don't affect them.
5. **Manual actions:**
   - `garment/manual_state` takes `to_laundry` (in the wash) or `put_away` (clean / put away). It works on untagged garments only (`garment_has_tag`); a tagged garment changes state through its taps.
   - Each action is written to recent taps as "By hand", so the history shows it.
   - Members may use it on their own garments.
6. **`state_confidence` (0..1):**
   - Tagged garments: 1.
   - Untagged: 1 for 2 days after a manual update, then fading linearly to 0.25 at 30 days. Never set: 0.5.
   - The constants live in hub.py. The panel shows "may be out of date" once it drops below 1.
7. **Linking a tag:**
   - The brief's "existing link session" doesn't exist in the code, so `start_link` adds a small server-side one: one session at a time (a new one replaces the old), lasting 2 minutes.
   - The next *unknown* tap at any station, or a member's/admin's phone tap, links to that garment instead of becoming an unknown tag (no notification).
   - A known tag's tap is processed normally, never moved silently. Moving a tag happens only through the explicit `uid` + `move` path ("Move tag here").
   - A member's session is completed only by an admin's or that member's own phone tap; a station tap completes any session.
8. **Attach by typed ID:** `garment/attach_tag` with `uid` attaches immediately and refuses a tag on another garment with `tag_in_use`, which names that garment. `move: true` moves the tag, and the other garment may become untagged. `replace: true` removes the garment's current tags first.
9. **"Remove tag" removes all tags** (back to untagged; recent taps and the wear log are kept). `uid` removes just one. The old "never the last tag" rule now applies only to `garment/update remove_uid`, which is unchanged.
10. **Link candidates:**
    - The tag carries no information about the garment, so ranking uses who tapped it: that member's owner's untagged garments come first, then the newest. Type and colour are shown on each row so similar garments are easy to spot.
    - Only active (not archived) untagged garments are offered. Members get only their own.
11. **The unknown-tag notification** adds a second action, "Link to an untagged garment…" (`?page=link&uid=…`), only when untagged garments exist. The panel opens the picker from that link.
12. **"New garment from this"** creates an untagged garment named after the card, using the first wash bin and dry type and the card's assigned owner. It matches one unit of the card, then opens the garment for editing.
13. **The panel's quick actions and tag controls live on the garment's detail card.** The Closet grid shows the "No tag" badge, and Tagged / No tag filter chips appear once any untagged garment exists.
14. **Member rights for tags:**
    - A typed tag must be the unknown tag the member just tapped with their phone, or a tag already on another of their own garments.
    - Moving a tag from someone else's garment is refused.
    - Creating without a tag skips the "recent tap" requirement; the owner is still forced.
15. **"Not clothing" keeps the card's photos**; a plain Dismiss and auto-archiving still delete them, as before.
16. **New purge:** archived and dismissed cards (with their photos) are deleted 365 days after they were archived or dismissed. The brief says photos go when an archived card is purged, but no purge existed.
    - The "Not clothing" rules and the seen Message-IDs stay, so a purged card never comes back.
    - Matched cards are never purged.
17. **The v0.2.6 release notes file gets the "Install v0.2.7 or later instead" line under its title**: line 1 must stay the title for the version check. The published v0.2.6 release page isn't regenerated by the Release workflow (it skips existing releases), and no available tool edits a release body.
18. **One `lib.errorText(err, fallback)` turns every error into text**: the loader, `ws()`, uploads, the action dispatcher and the tag-conflict path in the detail view.
    - Order: `message`, then `error.message`, then `body.message`, then known codes, then `Error: <code>`, then short JSON (max 120 characters), then the fallback.
    - Known codes: 1 "Can't connect to Home Assistant", 2 "Home Assistant needs you to log in again", 3 "Lost connection to Home Assistant", `unknown_command` and `not_loaded` "Laundry Hub is still starting".
    - It never returns a string containing "[object Object]".
    - Every failure is logged with `console.error("Laundry Hub: <command> failed", rawError)`, handled errors such as `tag_in_use` included, because you asked for every error to be logged. The smoke test therefore ignores the panel's own "Laundry Hub: …" log lines and still fails on any other console or page error.
19. **The first load is single-flight:**
    - `_load()` returns the in-flight promise to every caller (`_init`, the "ready" listener, `_subscribe` after a reconnect, change events), so two loads never overlap and overlapping callers share one `laundry_hub/data` call.
    - Before the first success, a transient error (codes 1/3, `unknown_command`, `not_loaded`) or one that arrives while reconnecting shows no toast. "Loading…" stays, and it retries with backoff 1, 2, 4, … up to 30 s.
    - When the backoff reaches 30 s, one clear message appears with "Try again", and retries continue.
    - A non-transient first-load error shows the message card (no toast). Errors after the first success are toasts, as before.
20. **Purchases on Home:**
    - A top card "Purchases · N to review", with 3 thumbnails, appears whenever waiting cards exist (wardrobe on). It opens Closet → Purchases.
    - The Closet tab shows the same count as a badge. Inside Closet, the Purchases chip was already the first chip, with its count.
    - `?tab=closet&view=purchases` opens Purchases, and the panel writes `view=purchases` to the URL while it's open.
21. **Heather's answers to the v0.2.8 questions:**
    - Q1: foundation only.
    - Q2: merge and tag when CI is green.
    - Q3: keep the 1-year purge, shown in Settings; health items stay deleted at once.
    - Q4: a tap never moves a tag; "Move tag here" opens a picker; typing stays as an advanced fallback.
    - Q5: Heather edits the v0.2.6 release page herself.
22. **"Wore it" is on every garment.**
    - It appends `{id, at, source: "manual"}` to the garment's wear log and sets `out_since`, the field reserved for v0.3's "out". It's sent as `worn_since`.
    - The laundry `state` is never changed, so stations and their logic are untouched.
    - "Worn" ends when the laundry state next changes, by a station or phone tap or a manual To laundry / Clean.
    - The log keeps the latest 1000 entries.
23. **Wear-log shape for v0.3 without a migration:**
    - Every entry has a ULID `id`, plus `at` and `source`. A station wear will add `station`.
    - Readers skip entries without `at` and ignore unknown keys.
    - `wear_count` counts valid entries, and `last_worn` is the latest `at`.
    - Capability `wear_log` (the docs had reserved that name for v0.3), listed now since "Wore it" works.
24. **Undo:**
    - `garment/wear_undo` removes a *manual* entry by id. Station entries, when they come, aren't undoable this way.
    - "Worn" goes back to what it was before that wear (kept in memory for the session); otherwise it's cleared if it came from that entry.
    - The 10-second limit is the panel toast's; the server has none, which also lets v0.3 edit or delete wears later.
25. **The ranking helper stays internal** (`availability()` and `rank_available()` in hub.py, tested, with no command and no UI):
    - Base: put away 1, new 0.6, in the wash or drying 0. Worn and not back yet: 0.3.
    - Blend: `trust × base + (1 − trust) × 0.5`, where trust is `state_confidence`. A stale untagged "in the wash" scores 0.375, not 0: its state carries less weight instead of being believed.
    - Worn in the last 2 days: × 0.7. Archived garments are excluded.
26. **"Move tag here"** opens a picker of the other tagged garments:
    - each row shows the photo, owner and type; one row per tag when a garment has several;
    - the panel then asks "Move tag from <garment> to <garment>?" and moves it with one call;
    - it's on untagged and tagged garments (a second tag);
    - typing an ID is under "Advanced: type a tag ID" in the waiting state;
    - the tag_in_use answer to a typed ID still offers "Move tag here" for that tag.
27. **Settings → Purchase emails says "Archived cards and their photos are deleted 1 year after archiving."** Health items are still deleted at once (cleanup and extraction).
28. **The toast gained an optional action button** (`ctx.toast(text, error, {label, run})`), shown for 10 seconds. It's used for "Wore it" → Undo.

# Decisions (v0.2.7)

Choices made while building v0.2.7 without asking. Each line: decision, then reason.

1. **Non-clothing in the cleanup is marked, not deleted:**
   - The card gets `not_clothing: true`, the product is remembered for that store (the same rule as the "Not clothing" button), and its remaining units are dismissed.
   - Photos are kept, so Restore needs no download. Restore clears the flag and lifts the rule.
   - A card that was already dismissed is just marked. Health and medication items are still deleted with their photos.
   - The "Not clothing" button now also sets `not_clothing: true`; otherwise it behaves as before (its photos are deleted, and Restore downloads them again).
2. **Cards marked not clothing are left out of duplicate grouping** and of later reclassifying, so each stays restorable on its own and is never counted twice.
3. **"Done" means the cleanup ran with AI answers** (`version` ≥ `CLEANUP_VERSION` and `classified` not false). A store with no waiting or dismissed cards is done straight away, since there's nothing to ask about.
4. **When the AI is unavailable or fails, nothing changes:**
   - No classification, grouping or name splitting, so the real run sees the cards as they were.
   - Only an attempt count is stored: `{version: 0, classified: false, attempts, gave_up}`.
   - The first attempt (2 minutes after startup or at the first check) is followed by 3 retries at the next checks. After the 4th failed attempt it gives up (`gave_up: true`), and Settings shows the note with the button.
   - Each failure logs one warning: counts only, no product names.
5. **`CLEANUP_VERSION` stays 1.** A v0.2.6 state (version 1, `classified: false`) counts as pending and starts counting attempts afresh. A v0.2.6 state with `classified: true` stays done (no install has one).
6. **"Reclassify old cards"** (`purchases/reclassify`, admin) runs the cleanup at any time, whatever its state:
   - It answers `{classified, cleanup}`.
   - When the AI is still down, it records attempt 1 again, so the note returns after the retries.
   - The button is shown only with the note.
7. **The cleanup status shape changed** (it was never released to an install): `data.purchases.cleanup` is `{not_clothing, health, grouped}` until OK is tapped, `{skipped: true}` after giving up, otherwise `null`. Diagnostics report the same counts plus attempts and gave_up.
8. **Heather's answers to the v0.2.6 questions:**
   - Q1: retry the cleanup at the next 3 checks, then a note with Reclassify (built above).
   - Q2: "Not clothing" stays a dismiss, not a delete.
   - Q3: one card across sizes; Split separates them when needed.
   - Q4: app build 1 is the lowest accepted build (`MIN_CLIENT = 1`).

# Decisions (v0.2.6)

Choices made while building v0.2.6 without asking. Each line: decision, then reason.

1. **A card is a group:** it keeps `history` (one line per purchase: order_ref, order_date, store, unit_price, currency, quantity, plus internal email kinds and Message-IDs that are never sent to clients), `quantity`, `quantity_locked`, `matches` (`[{garment_id, units}]`), `dismissed_units` and `owner`. Older cards get a one-line history on first use, so no store migration is needed. `order_ref`, `order_date` and `unit_price` at the top stay, showing the latest purchase, so older clients keep working.
2. **Same purchase vs new purchase** (`grouping.py`, pure functions):
   - The same normalized order_ref is the same units, whatever the email kind.
   - Different refs are a new purchase.
   - With a ref missing on either side, it's the same units only within 14 days, with agreeing colour, size, cut and price wherever both have one, and not a confirmation that comes after another confirmation (or after a later email about that item).
   - A new purchase of an item that already has an unmatched card joins it (quantity added, its own history line). Otherwise it's a new card.
3. **Email kind comes from the subject** (delivery, shipping, confirmation, other). The body isn't kept, so the subject is the only clue left. The confirmation's quantity wins. Without a confirmation, the largest quantity seen is used, so a partial shipment never lowers it.
4. **Ref normalization:** upper case, without spaces, "-" and "#". Refs are compared as written *and* without a 1-2 digit shipment suffix, but only when at least 5 characters remain, so "8176491-1" equals "8176491" while "113-1" and "113-2" stay different. A leading-letter prefix is ignored when at least 4 characters remain ("Z1751170" = "1751170", "WEB35683056" = "35683056"). Refs are only compared within one store.
5. **Item identity = same store + `item_key`:** the name without a " - A / B / C" suffix and without words already in the colour, size or cut fields, lower case, no punctuation. Size differences don't split a group (the RUMIA dress in L and XL is one card ×2, which covers a size exchange). Split handles a wrong grouping.
6. **Matched cards:** an email about units already matched still finds that card, so it never creates a duplicate, and only fills empty fields. A *new* purchase never joins a matched card; it starts a new one. "Grouping never touches matched ones."
7. **Matching up to N:** `purchases/match` takes `units` (1..remaining, default all remaining), so an older client's single match still uses the whole card as before. The same garment matched twice adds units to one match line. The card stays `new` until remaining is 0, then becomes `matched`. The garment gets the card's latest purchase details.
8. **Dismiss on a partly matched group** dismisses the remaining units and the card becomes `matched` (its other units live on with their garments). Photos are deleted once no units remain, as dismiss always did; garments keep their copies.
9. **A new purchase of a dismissed or archived item** reopens the card as `new`. The old units stay dismissed, and the new ones wait to be matched. Before v0.2.6, a new order made a new visible card too.
10. **Quantity lock:** `set_quantity` locks; `null` unlocks and recounts from the history. It can't go below the matched units (`quantity_too_low`). A locked card's later emails add history only.
11. **Split** needs at least two purchases and refuses to leave fewer units than are matched. The new card copies the item fields and owner, gets copies of the photos (new files), and starts unmatched.
12. **Merge** keeps the fuller card (more filled fields; photos count double), appends the other's history, sums units (dismissed units carry over), keeps the first owner, and deletes the other card (a tombstone in `changes`). Matched cards can't be merged.
13. **The one-time cleanup** (store meta `cleanup.version = 1`) runs at the start of the first check after the update, or 2 minutes after startup, whichever is first. Steps:
    - Re-classify every new and dismissed card with step-2 request (a), by name only, since email bodies aren't kept.
    - Delete health items always. With clothing-only on, also delete non-apparel cards and their photos outright.
    - A card the AI didn't answer for is kept: deletion fails closed. If the AI is unavailable, nothing is removed and that's logged once.
    - Then group duplicates. A same-ref or same-purchase pair keeps the earlier card's quantity, and a dismissed copy of the same units doesn't count as dismissed. A different order adds a history line.
    - Then split name suffixes.
    - Counts are logged, never names. The Settings line shows until the admin taps OK (`purchases/cleanup_seen`).
14. **Health and medication items are dropped whatever "Clothing only" says** ("default-exclude"), via a new `is_health` field in step-2 request (a). Amazon Pharmacy mail is rejected at the header check, before any body fetch:
    - the `pharmacy@amazon.com` local part (or any local part starting "pharmacy");
    - `pharmacy.amazon.com` and its subdomains;
    - the display name "Amazon Pharmacy".
15. **Budget:** step-2 request (a) is now name, is_apparel, is_health, quantity, unit_price, line_total (7 fields). Request (b) adds brand (7 fields). The full item request is exactly at the 12-field budget. The cleanup reuses request (a) with its own prompt (names only), so no new structure was added. Every structure is still checked by `tests/test_ai_schema.py`.
16. **unit_price from a line total** only when no unit price is given: total ÷ quantity, rounded to cents.
17. **Cut mapping:** tall, petite, plus and maternity → `size.cut`. Otherwise the cut's words are matched to a fit option (slim, regular, relaxed…). Anything else isn't copied. The fit is set only when it isn't user-set and is empty or came from an import. A user-set brand or size is never overwritten (unchanged rule).
18. **Shopify:**
    - A shop id comes from the plus-address (`store+<digits>@`). A known id wins. A name match is refused when that shop's id is known and differs.
    - Ids are learned on the first match of any Shopify entry without one (user-added names, and First Tactical), and stored in the inbox meta.
    - Gmail search adds `from:store+<id>@` for known ids.
    - A Shopify store's own domain (amallitalli.com) is searched and matched directly.
    - Another shop is still rejected at the header check and never body-fetched.
19. **Assignment:** an owner is a `person` entity, or `null` for unassigned (validated like garment owners).
    - Members see cards assigned to their owner, plus cards already matched to their own garments, in `data`, `changes` (others come back as tombstones) and the photo views.
    - New `Policy.PURCHASE` allows match (own garment only) and dismiss (with Not clothing). Restore, assign, quantity, split, merge and check stay admin-only.
    - The "Not clothing" rule a member creates applies to the whole household, as it does for admins.
20. **Suggestions are computed on the fly** from currently assigned cards. Keys: `line:<word>` (kids, toddler, girls, boys, baby, youth, juniors, tall, petite, plus, maternity), and `product:<store>:<first two words>`. An owner needs at least 2 similar assigned cards. Size-line keys beat product keys, and the higher count wins. Nothing is stored, so reassigning corrects suggestions immediately.
21. **"Not clothing" still dismisses** (photos deleted, the product remembered for that store) rather than deleting the card, so Restore still works; with clothing-only on that card is gone from the inbox either way.
22. **The panel is admins' view:** the member experience is in the app (API above). The panel inbox gains:
    - ×N, the stepper and history with Split;
    - Assign/Suggested, Merge…;
    - owner filter chips;
    - Select → Assign to…;
    - in the match sheet, the choice "All N for one garment" or "1 of N".23. **Follow-up A, client compatibility:**
    - `api_info` adds `api_versions_supported` ([1]) and `min_client` (1).
    - The constants live in const.py next to `API_VERSION`.
    - `hello` takes both fields optionally. `client_api_versions` defaults to [1], so a bare hello is compatible.
    - A build below `min_client` is `client_too_old`, whatever versions it speaks.
    - With no shared version: if every client version is newer than every server one, it's `server_too_old`; otherwise `client_too_old`.
    - The answer also echoes `min_client` and `api_versions_supported`, an addition beyond the brief, so a client has everything in one reply.
    - `hello` uses the read policy, like `api_info`, so a member locked out by "Admins only" still gets `unauthorized` (a separate signal for the app).
    - Nothing is stored about clients.
24. **Follow-up B, naming:**
    - Only the sidebar title (`PANEL_TITLE`) and the panel's headings (Home page title, wide-screen top bar) changed to "Laundry Hub". The URL path stays `laundry`.
    - User-facing text that named the panel ("the Laundry panel") now says "the Laundry Hub panel": four strings, one log hint, the media-browser message and the README.
    - "Laundry" as a station, a zone or a colour name ("Laundry station", "Laundry teal") is unchanged.
    - No screenshots are committed. CI regenerates them on every run, with the new heading.

# Decisions (v0.2.5)

Choices made while building v0.2.5 without asking. Each line: decision, then reason.

1. **The budget is measured on the JSON schema Home Assistant actually sends**, built the way HA's Anthropic integration builds it (`probatio.to_openapi` with `llm.selector_serializer`). `ai_schema.complexity` counts named fields at every level, optional fields, unions, object depth and enum values. The selector source is only an approximation of what the provider sees.
2. **Budget (`const.AI_STRUCTURE_BUDGET`, one place): at most 12 fields, 0 optional, 0 unions, depth 2, 150 enum values per structure.** Anthropic documents 24 optional and 16 union parameters per request, plus an unpublished grammar-size limit that "Schema is too complex" reports. Its docs say each optional field roughly doubles part of the grammar, and nested optional fields compound it. The old extraction had 16 optional fields, 9 of them inside the item list. The budget is ours and deliberately conservative, not an official limit.
3. **Every field is now required, and an unknown value is an empty string.** That's the cheapest grammar, and `validate()` already treats empty text as missing. No AI Task provider validates answers against the structure (checked in HA's Anthropic, OpenAI, Google, Ollama, OpenRouter and Cloud `ai_task` code), so a required key can't fail a call. OpenAI's strict mode needs every key required anyway.
4. **Pass 1: is_order, store, order_ref, order_date, currency, and items[name, image_url] (8 fields).** If that fails, items as plain strings (6 fields, depth 1). `total` is no longer asked; it was never used.
5. **Pass 2: at most 10 names per call; items[name, is_apparel, colour, size, cut, quantity, unit_price, product_url] (9 fields).** If that fails, two calls: (a) is_apparel, quantity, unit_price, then (b) colour, size, cut, **product_url**. product_url was added to (b) so the product link isn't lost when the split is used (6 fields, still within budget).
6. **Fallback order: order → order_lines; item → item_apparel → item_look.** Any failure moves to the next smaller structure, not only a schema error. v0.2.4 already did that, and a JSON-parse failure also tends to clear up with a smaller answer.
7. **With clothing-only on, a batch is never accepted without is_apparel:** if (a) fails too, the email counts as a failed read (the v0.2.4 retry and unreadable handling apply). With clothing-only off, the items are kept with what (b) could read. A failing (b) never fails the email; colour, size and cut are extras.
8. **Pass-2 answers are matched to the names asked by name, else by position when the counts match. Only that structure's own fields are kept**, so a stray key can't fill a field the call didn't ask for.
9. **A schema rejection is detected from the error's text, its placeholders and its cause chain**: "Schema is too complex", or a 400 / invalid_request_error that mentions the schema. HA's Anthropic integration wraps the API error in a HomeAssistantError whose `message` placeholder carries the original text. The check doesn't import the anthropic package.
10. **Logged once per check run: "The AI Task provider rejected the purchase-email structure 'item' (9 fields) as too complex; using a smaller one".** The field count comes from the same measurement as the budget test.
11. **Brand is no longer asked.** It isn't in the requested pass-2 field list; the card's store stays. (See the open question.)
12. **`cut` is stored on purchase cards** (card field, merged like colour and size) and in the app API. It isn't shown in the panel yet.
13. **describe_garment is split into two groups**: identity (type, subtype, colors, color_hex, pattern, style_tags, summary: 8 fields, 134 enum values) and details (sleeve, neckline, length, fit, rise, material, formality, warmth, seasons, occasions: 11 fields, 87 enum values). The old single structure had 18 optional fields and about 207 enum values. Subtypes alone are 84 values, so they stay with type.
14. **The free-form `confidence` object is replaced by an `unsure` list per group.** An object without listed keys can only be answered as `{}` under Anthropic's structured output, so per-field confidences never arrived from Claude. A field listed as unsure gets confidence 0 and is stored as empty, which is what low confidence already did. `normalize()` still accepts an old-style `confidence` object.
15. **The describe groups are called one after the other, with the same photos each time.** A failure in either fails the describe, as one failing call did before.
16. **Tests that counted AI calls were updated** (two calls per order email with items, two per describe). One v0.2.4 test now gives the smaller pass-1 answer as plain strings. A v0.2.4 assertion that compared `str(schema)` was vacuous (it printed selector objects); it now compares the JSON schema.

# Decisions (v0.2.4)

Choices made while building v0.2.4 without asking. Each line: decision, then reason.

1. **Heather's answers to the v0.2.3 questions:**
   - (a) Members get AI descriptions only through the automatic describe after the first photo on their own garment. It runs server-side with the integration's AI Task entity. Manual describe and re-describe, `describe_fields` and `reset_field` are admin-only.
   - (b) Members still don't see unmatched purchase cards.
   - (c) Members may enrol garments for themselves.
   - (d) Phone taps still can't move a garment to another bin.
2. **Placeholder fix: with Wardrobe off, the options flow opens the `settings` step (no placeholders) instead of `init`.** `init` is now the Wardrobe-on menu only, so its "Purchase emails: {status}" always has its value. The two steps share the same handler and fields.
3. **The placeholder test records every form, menu and abort our flows render** (by wrapping HA's `async_show_form`, `async_show_menu` and `async_abort`) and checks them against `strings.json`. A coverage check fails if any step, or any placeholder-bearing abort, in `strings.json` is never rendered, so a new step can't skip the check. Repair issues are checked too.
4. **Member enrolment needs a recent phone tap of that tag by that member.** The unknown tag records `tapped_by` (the HA user id), and "recent" means within 30 minutes. A station tap clears `tapped_by`. That is how "a member sees only the unknown tag they just tapped" and "uids other than the tapped one stay admin-only" are enforced.
5. **A member sees at most one unknown tag: their latest phone tap within the window.** "Just tapped" means one tag. Older taps go back to the admins' list.
6. **The member's owner is forced on create**: no owner, or their own owner, is accepted; any other value gets `owner_not_allowed`, and a member without a mapping gets `no_owner_mapping`. A tag that isn't theirs gets `tag_not_yours`. Admin-only fields (`location`, plus brand, purchase and uniform, which `garment/create` never takes) get `unauthorized`.
7. **`tapped_by` never leaves the server for members** (removed from their view) **and is removed from diagnostics.** It's another HA user's id.
8. **The phone tap's unknown answer adds `can_enroll` and `owner` (additive).** The app knows straight away whether to offer "Add it" and for whom.
9. **`member_enroll` is listed whenever App access is Household**, as the prompt says, even for an admin caller. It describes the server, not the caller.
10. **Two v0.2.3 test assertions changed, as direct results of this release:** the member-allowed command set (create added; describe_fields and reset_field removed), and the exact unknown-tap answer (new fields). A third replaced a hard-coded "0.2.3" with `VERSION`. Everything else in the suite runs unchanged.
11. **Purchase import (Heather's install, stuck on one Narvar email): failures are tracked per Message-ID.** Each failure counts; on the 3rd the email is marked unreadable (Message-ID, sender domain, store, date, error class, UID) and its Message-ID is added to the seen list. Without a Message-ID, a `uid:<folder>:<uid>` key is used.
12. **A failing email no longer stops the run (`continue`, not `break`).** The run's `last_uid` stops just below the earliest email still being retried, and emails after it are imported and marked seen. The next run re-reads only the failing one; the others are skipped by Message-ID, which costs one header fetch. Unreadable emails count as handled, so the window moves past them.
13. **"Retry unreadable emails" clears the marks, removes those Message-IDs from the seen list and rewinds the folder's UID and date window to the oldest one**, then checks right away. It's available from Configure (menu, shown only when there are any), from Settings in the panel, and as `purchases/retry_unreadable` (admin).
14. **The extraction structure is now loose:** every field is optional plain text (prices and quantities too), items may be empty, and nothing is required. Prices like "$12.99" or "USD 1,234.50" and quantities like "2 pcs" are parsed locally, and a missing quantity is 1. A missing `is_order` counts as an order; an item without a name is skipped.
15. **If `generate_data` raises, it's retried once with a minimal structure** (is_order, store, order_ref, items[name, image_url]). Only if that fails too does the failure count.
16. **Failure logs include the exception message**, with email addresses replaced by `<address>` and cut to 300 characters. The email body is never logged. The Anthropic provider's own "Failed to parse JSON response" log, which includes the reply, is outside Laundry Hub.
17. **A shipping notice with no items for an unseen order isn't an error:** it's read, makes no card and is marked seen. Recording it against the order when the confirmation arrives isn't built; the confirmation creates the cards anyway.
18. **Heather's answers to the v0.2.4 open questions (no code change):** the 30-minute enrolment window stays fixed, not configurable. Members enrol one tag at a time, the latest they tapped, with no batch of several tags tapped in a row. Admins aren't notified when a member enrols a garment.

# Decisions (v0.2.3)

Choices made while building v0.2.3 without asking. Each line: decision, then reason.

1. **Revs come from fingerprints, not from instrumenting each change.** After any change (and before every "changed" signal, `data` and `changes`), each record is hashed. A changed hash gets the next rev, and a vanished record gets a tombstone. No mutation path can forget to bump a rev, including taps, purchase checks and zone edits made in HA's own UI.
2. **Revs live in the catalog store (`revs`, schema 3.3, a minor bump).** v0.2.2 can still load the file. If someone goes back and forth, the counter restarts, and the app's `since_rev` (now newer than the server's) triggers a `reset`.
3. **Zones get revs too, although they live in config subentries.** A zone edit reloads the entry; the tracker sees the new fingerprint at setup.
4. **`changes` resets when `since_rev` is older than the newest purged tombstone, or newer than the counter.** The first means the 30-day window has passed. The second means the store was restored or downgraded.
5. **"missing" is part of a garment's fingerprint.** Missing is derived from time, and an offline app needs to learn that a garment went missing. The hourly refresh bumps those garments' revs.
6. **Conflicts are a normal websocket error with extra fields (`kind`, `record_id`, `current`).** HA's `send_error` can't carry a record, so the result message is built by hand in HA's error format.
7. **`if_rev` maps to the record named in the message (`garment_id`, `card_id`, `zone_id`, `uid`); bulk commands take `if_revs`.** One rule for every command, with no per-command code.
8. **Policies are declared per command in one table (`access.Policy`), enforced by one wrapper.** A test fails if a command has no policy.
9. **Members may edit name and notes (`garment/update`), size and wear_for (`garment/wardrobe`), description fields, and photos.** That's the prompt's list. Brand, purchase details, owner, bins, tags, location and AI describe stay admin-only. AI describe calls a paid provider.
10. **A member's owner defaults to the person linked to their HA user.** The options mapping overrides it, and an empty value means no owner. Most households already link people to users, so household access works without typing.
11. **"App access" sits on the main settings form, and "Household" opens a people step.** This works whether Wardrobe is on or off, without changing the Wardrobe-off flow.
12. **Members never see unknown tags or unmatched purchase cards.** Neither has an owner, and both are household admin work. Members see cards matched to their own garments (`purchases.mine`).
13. **For members, `changes` reports other owners' changed garments as `deleted`.** If a garment moves to another owner, the member's app must drop it. The cost is that a member learns the ids (not the contents) of other garments that changed.
14. **Phone taps reuse the station state machine by acting as a station.** `put_away:<closet>` acts as that closet, `in_wash` as the laundry station in sort mode, and `drying` as the laundry station in dry mode. Recent taps and the tap event show `phone:<device>`. Phones don't count towards station health or send LED feedback.
15. **`available_actions` offers the garment's own bin and dry type, not every bin.** The state machine always uses the garment's own zones; moving to another bin is a reassignment (admin).
16. **The photo view now checks who's asking (fix).** v0.2.2 served a garment photo to any logged-in HA user who knew its filename. Now only admins, and members for their own garments, get it. The import-preview view is admin-only.
17. **The v0.2.2 test suite runs unchanged except one assertion.** `subscribe`'s "changed" event now carries `rev`, as the prompt requires, so the exact-equality check became "changed is true and rev is an integer". A new test also replays every command the panel calls, as an admin.

# Decisions (v0.2.2)

Choices made while building v0.2.2 without asking. Each line: decision, then reason.

1. **IMAP debug logging stays muted during mail sessions** (Heather's answer). Privacy over debug output.
2. **The Add flow keeps ranking cards by date only** (Heather's answer).
3. **A partial-shipment card needs `is_apparel` true or missing, even with "Clothing only" off.** That's the rule asked for; "Clothing only" still governs new orders.
4. **The "one card, slightly renamed item" merge only applies when the email lists exactly one item.** Otherwise a partial shipment's new item would wrongly merge into the order's only card.
5. **Cards now store the email's image link (`image_url`)** so Restore can re-fetch a deleted photo. Cards from v0.2.1 don't have it and come back without a photo. The link is never sent to the panel.
6. **Restore also lifts a "Not clothing" rule for that product**, since restoring says it is clothing after all.
7. **Auto-archive counts from the last status change, not from creation.** Otherwise a restored old card would be archived again at the next check.
8. **Uniform preset sets `wear_for` to work too**, matching v0.2's rule that a uniform is a work garment. Unticking in the details form undoes both.
9. **The uniform offer is once per store: accepting or "No thanks" both record the store.** It counts matched garments not marked uniform, which covers matches made before v0.2.2 and presets the user unticked.
10. **No store schema change.** New card keys (`image_url`) and meta keys (`uniform_offers_done`) fit the existing 3.2 dicts.
11. **Narvar and Shopify can't be added as custom sender domains** (`narvar.com`, `narvarnotify.com`, `shopifyemail.com` are refused, and ignored if already stored). Either would opt in to thousands of brands.
12. **Shopify shop names match as whole words, case-insensitively, in the From display name or the Subject** (as asked). The body is never used for matching.
13. **Shopify store counts in Step B read headers (never bodies).** Gmail's name search also matches body text, so UID counts alone would overcount other shops.
14. **User-added Shopify names get the key `shopify:<name>`** and aren't uniform suppliers. Only the built-in First Tactical entry is.
15. **Life is Best Outside is left out.** This session's network blocks the site and search finds no shop under that name, so apparel couldn't be confirmed. It can be added as a custom domain.
16. **Senders Heather listed as subdomains (e5.llbean.com, mail.duluthtrading.com, orders.backcountry.com, nat.carhartt.com, info.meundies.com, web.blauer.com) are covered by subdomain matching** of the brand domain; tests check each one.
17. **The CI job `ha-internals` checks the private media-source attribute against HA 2026.11.3 (blocking) and the dev branch (informational).** Both have it today.
18. **Heather's answers to the v0.2.2 open questions (no code change):** Life is Best Outside is not added, and the catalog stays exactly as built (Blauer and First Tactical remain the only uniform suppliers; First Tactical remains the built-in Shopify entry). Partial shipments keep the current rule: non-apparel never creates a card. Restore doesn't unmatch cards. The uniform offer stays limited to Blauer and First Tactical.

# Decisions (v0.2.1)

Choices made while building v0.2.1 without asking. Each line: decision, then reason.

1. **`aioimaplib>=2.0.1,<3`**, not an exact pin. Core IMAP pins `==2.0.1`; a range accepts that version and won't conflict when core moves to a 2.0.x patch.
2. **The app password is stored in the config entry's data, in plain text**, the same way core IMAP stores its password. HA has no secret store for integrations.
3. **aioimaplib's own DEBUG/INFO logging is muted while a Laundry Hub mail session is open.** It echoes server data, including message bodies and the login name. A side effect: core IMAP's debug lines are also dropped during those few seconds.
4. **`EXAMINE` sets aioimaplib's state to SELECTED by hand.** aioimaplib only tracks `SELECT`, and `UID SEARCH`/`FETCH` refuse to run otherwise. `SELECT` would open the mailbox read-write.
5. **The media source is registered directly in media_source's lazy platform cache, not as a `media_source.py` platform.** Any platform file is listed at the media browser's root. This touches a private attribute. If HA changes it, Laundry Hub logs a warning, AI descriptions stop attaching photos, and a test fails in CI.
6. **DNS pinning uses a one-off connector whose resolver only knows the checked host and addresses.** The URL keeps its hostname, so the Host header, SNI and certificate check stay normal. Each fetch opens its own small session (no connection reuse), which is fine for a handful of requests.
7. **With Wardrobe on, Configure opens a menu (Main settings, Purchase emails, …); with it off, the old settings form opens directly.** Nothing changes for people who don't use Wardrobe.
8. **Step A refuses to connect when no AI Task entity is set** (`no_ai_entity`). Without one, emails could be fetched but never read, which would be surprising.
9. **Generic IMAP asks for host, port and folder on a second step.** HA flows can't show or hide fields based on another field.
10. **Store counts use the same search as the real checks** (senders, last 90 days, order words in the subject), so a count matches what could become cards. If counting fails, store names are shown without counts and the flow continues.
11. **37 stores, with each Gap Inc. brand as its own entry**, so labels read "Old Navy — 6 emails". A custom domain is shown by name (`shop.example.com` → "Example").
12. **Sender domains match exactly or as a subdomain.** IMAP `FROM` and Gmail `from:` match substrings, so `news@oldnavy.com.evil.net` comes back from the search; the header check rejects it before any body is fetched.
13. **One card per item**, with the quantity kept on the card.
14. **A known order (same store and order reference) is only ever updated.** Later emails fill empty fields and add a photo if the card has none, but never create cards: shipping emails often list only part of an order.
15. **An item whose `is_apparel` is missing counts as clothing.** Dropping on missing information would lose real garments; "Not clothing" fixes the rest.
16. **Incremental search window = days since the last check + 2, at least 7**, then only UIDs above the last one handled. If the AI fails, the run stops at that message and keeps the old window, so it retries and loses nothing. An unfinished backfill is simply repeated; Message-IDs de-duplicate.
17. **Backfill "Nothing" records the server's next UID** and only reads mail that arrives afterwards.
18. **At most 200 messages per check; the last 3000 Message-IDs are remembered.** This keeps a 365-day backfill and the store file bounded.
19. **Backoff after errors: interval × 2^failures, at most 6 hours.** "Check now" ignores the backoff.
20. **Dismissing or auto-archiving a card deletes the card's photo; matching copies it.** The garment's copy is never touched.
21. **"Not clothing" remembers the normalized product name per store**, and items with that name from that store are skipped from then on.
22. **The Add flow's order question ranks cards by date only**, because owner and bin aren't chosen yet at that step. Full ranking (date, the owner's usual stores, colour versus bin) is in `purchases/suggest` for later use.
23. **Matching fills brand and size only if you didn't set them, and replaces the purchase details with `source: email`.** It never renames a garment from Closet; in Add, the name is pre-filled and stays editable.
24. **Disconnect keeps the store choices and options**, so reconnecting remembers them. It deletes the credentials, UID tracking, seen Message-IDs and the repair issue.
25. **`sensor.laundry_hub_unmatched_purchases` always exists** (0 when not connected). No notifications, as asked.
26. **The first check runs 60 seconds after setup**, then on the interval. Checking during HA startup would slow it down.
27. **Store schema 3.1 → 3.2 is a minor bump without a backup file.** v0.2.0 can load 3.2 (it ignores the new keys). Unknown top-level keys are now kept on save.
28. **HEIC is converted at up to 4000 px on the long edge**, then the usual 9.5 MB check applies. The server resizes to 1600 px anyway.
29. **Diagnostics show only the number of custom sender domains**, not the domains: a small shop's domain can say a lot about someone.
30. **"Check now" in Configure ends with a message** (new and updated counts). HA flows can't show a toast and return to the menu.
31. **v0.2.0's open questions, as answered:** one cover photo with Wardrobe off and 0.7 for Needs review are unchanged; auto-describe after a URL import adds the first photo is kept and now has its own test; the work label stays editable in the panel.

# Decisions (v0.2.0)

Choices made while building v0.2 without asking. Each line: decision, then reason.

1. **Store v2 → v3 is a major version, and a full v2 backup is written first** (`.storage/laundry_hub.v2.backup`). The spec asked for v3, and HA refuses to load a newer major version, so the backup is what makes a downgrade to v0.1.2 possible.
2. **Unknown storage keys are kept** (`Garment.extra`). This makes the migration and every later save lossless, even for keys a newer version wrote.
3. **Photos with Wardrobe off: one cover photo, as in v0.1.** "Off = v0.1.2 behaviour" and v0.1 already had one photo per garment. Uploads use the new resize/strip pipeline either way.
4. **Photo uploads use a multipart HTTP view** (`POST /api/laundry_hub/photos`, admin only), not base64 over the websocket. A 10 MB upload doesn't fit reliably in a websocket message. The old base64 command still works.
5. **Photo URLs are pre-signed in `laundry_hub/data`** (24 h, tied to the session's refresh token). `<img>` can't send auth headers, and signing in bulk avoids one round trip per thumbnail.
6. **AI attachments go through a non-browsable `media_source` platform.** `ai_task.async_generate_data` only accepts media-source IDs that resolve to local files. The platform resolves only photos that belong to the named garment.
7. **AI Task is called through its Python API with a selector-built `structure`**, the same way the `ai_task.generate_data` service builds it, then re-validated against `taxonomy.py`. The provider validates the shape; we validate the vocabulary.
8. **Description provenance is per field: `ai`, `user` or `import`.** Re-describing skips `user` and `import` fields, because purchase/import data beats an AI guess as the spec says. "Reset to AI" restores the last AI value from `description_ai`.
9. **"Needs review" = any of type, subtype, colours, pattern, material, formality, warmth or seasons unset, or an AI field with confidence < 0.7.** Values below 0.5 are already stored as null; 0.7 catches shaky ones.
10. **Taxonomy remap runs on every load**, mapping old values to the closest valid one or null and logging the change. The spec asked for this when the taxonomy changes; it costs nothing when nothing changed.
11. **Product-page attributes are scanned for vocabulary terms** ("95% Cotton, 5% Elastane" → cotton, spandex blend). Product pages use free text, not our enums.
12. **URL import downloads images into memory as a preview token** (30 min, at most 24 previews), and only `import/apply` writes files. The spec says nothing is written until Save.
13. **Every redirect hop and image host passes the SSRF guard again**, with redirects followed manually (at most 5). A public page could otherwise redirect to a private address.
14. **New garments get `lifecycle: active`, and the Closet hides non-active garments unless "Archived" is on.** The chip only appears when an archived garment exists, so it never shows in v0.2.
15. **Per-owner settings (the "work" label) live in the catalog store**, and the panel's Settings tab can edit the label. It isn't part of the config flow and belongs to people, not the entry. `body_profile` and `schedule` are reserved (null).
16. **Station health "online" = any of the station device's entities isn't `unavailable`.** That's how ESPHome marks a device offline. With no device selected it shows "Not set up".
17. **Recent taps (last 10) are stored on each garment** (`recent_taps`). The detail page needs them, and HA's logbook isn't queryable per garment.
18. **Add flow creates the garment when you leave step 2.** Photos and imports need a garment id. Abandoning step 3 still leaves a valid garment.
19. **Dry type defaults to the last choice for that bin**, remembered in the browser's `localStorage` (the spec's "remember the last choice per bin"). It's a per-device convenience, not shared state.
20. **Panel modules are loaded with dynamic `import()` carrying the same `?v=<version>`.** Static imports can't carry the cache-busting query.
21. **No web font is downloaded.** Inter is used if installed, otherwise system-ui. This keeps "no network fetches" true.
22. **Huge camera photos are scaled to 2400 px in the browser before upload, but only when over 9.5 MB.** This keeps phones under the server's 10 MB cap; the server still does the real resize and strip.
23. **New actions `import_product_url` and `describe_garment` are registered even with Wardrobe off**, and refuse with `wardrobe_disabled`. HA registers services at startup, before options are known.
24. **Pantry Hub palette values in `docs/design/tokens.md` other than the four in the mockup** (pressed #8A4219) are my pick, matching the Laundry ratios.
