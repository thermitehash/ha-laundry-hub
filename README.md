# Laundry Hub

Track every garment with an NFC tag and let Home Assistant sort the laundry. Tap a garment
on a tap station (or your iPhone) and Laundry Hub works out where it goes next. The right
wash bin or drying spot lights up, and your washer is followed through the load.

<img src="docs/screenshots/panel-mobile/1-home-light.png" alt="Laundry Hub's Home screen on a phone: wash a bin, closets and drying" width="300">

> **Status: v0.3.14, not yet tested on real hardware.** Everything is built and tested against
> fakes (see [`docs/build-report.md`](docs/build-report.md)). Stations, readers, tags and WLED
> haven't been tested on real hardware yet.

## Requirements

- **Home Assistant 2026.10 or newer** (the minimum in [`hacs.json`](hacs.json); developed
  against 2026.10 and 2026.11).
- **NFC tags** on your garments, and optionally **tap stations** (ESP32 + NFC reader running
  ESPHome) for the laundry room and closets. Hardware, wiring and flashing:
  [`esphome/README.md`](esphome/README.md). An iPhone can stand in for a station.
- **Optional:** a WLED strip for the bin lights ([`docs/wled.md`](docs/wled.md)), and a washer
  integration (SmartThings, Home Connect, LG ThinQ, GE Home, Miele, Whirlpool) or a power
  sensor (smart plug, CT clamp or SPAN circuit) to follow loads. Manual mode works without
  either.
- **Optional:** an AI Task entity for photo descriptions, Smart add and care suggestions.

## Install

**1. The integration, from Marketplace (HACS)**

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=thermitehash&repository=ha-laundry-hub&category=integration)

1. Open **Marketplace (HACS)** (Home Assistant renamed it in 2026.11) → ⋮ → **Custom
   repositories** → add `https://github.com/thermitehash/ha-laundry-hub` as type
   **Integration** (or use the button above).
2. Install **Laundry Hub**, then restart Home Assistant.
3. **Settings → Devices & services → Add integration → Laundry Hub**.

Manual install: copy `custom_components/laundry_hub` into `/config/custom_components/`.

**2. The iPhone app (optional)**

- iPhone app (beta): join on TestFlight — https://testflight.apple.com/join/FrjE89mb (opens once Apple
  approves the current beta build). The App Store listing follows at 1.0.
- Sign in with your Home Assistant address. To let other people in your household use it, set
  **App access** to *Household* (see [App access](#app-access-iphone-app)).

## Setup

First run, in order:

1. **Wash bins and dry types:** five bins (Darks, Lights & whites, Colors, Reds, Delicates)
   and three dry types (Dryer, Hang rod, Lay flat) are created for you. Rename, recolor, give
   each a light, or add your own (details below).
2. **Stations:** flash the tap stations ([`esphome/README.md`](esphome/README.md)), then pick
   each one's ESPHome device under **Configure** so its LED confirms taps.
3. **People:** each garment has an owner, a person in Home Assistant. Set notify targets and
   day plans per person in the panel's **Settings → People**.
4. **Washer:** in the panel's **Settings → Washer**, press **Find washer** to link it, or
   choose a power sensor or Manual mode.
5. **Tag your clothes:** tap a new tag on any station (or your iPhone) and name the garment
   when Laundry Hub asks.

### Settings in detail


Everything is configured in the UI.

**Main settings** (set at setup, change later with **Configure**):

| Setting                | Default | Meaning |
|------------------------|---------|---------|
| Laundry / Closet 1 / Closet 2 station | – | ESPHome device of each tap station (optional until flashed; used for LED feedback) |
| Feedback timeout       | 2 s     | How long to wait for a station to accept the feedback action |
| Light flash duration   | 15 s    | How long a zone light stays on |
| Missing after          | 14 days | Not tapped for this long → missing |
| Notify target          | –       | `notify.xyz` entity or a notify action such as `mobile_app_phone` (enrollment prompts) |
| Wardrobe catalog       | off     | Photos, purchase details and AI descriptions per garment (see below) |
| AI Task entity         | –       | Used to describe garments from their photos (optional) |
| Follow HA theme color  | off     | Use your HA theme's primary color instead of Laundry teal  |
| App access             | Admins only | *Household* lets other HA users use the iPhone app for their own garments (see below) |

With Wardrobe on, **Configure** opens a menu: **Main settings** (the table above) and
**Purchase emails** (see below).

**Wash bins and dry types** are config subentries under **Settings → Devices & services →
Laundry Hub**. Use *Add wash bin* / *Add dry type*, or **Reconfigure** an existing one to
edit or delete it. Each has a name, a color, an optional light (WLED segment) and an order.
First setup seeds **Darks, Lights & whites, Colors, Reds, Delicates** and **Dryer, Hang rod,
Lay flat**.

Deleting a bin or dry type that garments still use is blocked, with an error that names the
number of garments. Move them first with **Laundry Hub panel → Garments → Bulk reassign**.
If an in-use entry is deleted through the generic subentry menu (which cannot be blocked),
Laundry Hub restores it immediately and raises a repair issue that explains what to do.

## How it works

| Tap at…            | Garment was…                         | Result                                   | Light            |
|--------------------|--------------------------------------|------------------------------------------|------------------|
| Laundry (auto)     | new or put away                      | → **in wash**                            | its wash bin     |
| Laundry (auto)     | in wash, last laundry tap ≥ 5 min ago | → **drying**                            | its dry type     |
| Laundry (auto)     | in wash, last laundry tap < 5 min ago | no change (repeat)                      | its wash bin again |
| Laundry (auto)     | drying (any time)                    | no change, stays drying                  | its dry type again |
| Laundry (sort)     | anything (use this to rewash)        | → **in wash**                            | its wash bin     |
| Laundry (dry)      | anything                             | → **drying**                             | its dry type     |
| Closet 1 / 2       | anything                             | → **put away** in that closet            | –                |
| Any                | unknown tag                          | recorded, enrollment notification sent   | –                |

Station LED: green = known, blue = unknown, red = error, white = moved to a closet,
amber = Home Assistant did not answer. Garments not seen for *missing after* days
(default 14) are listed as **missing**. They are never deleted automatically.

Every laundry-station tap, repeats included, restarts the 5-minute window.

## Garments without a tag (0.2.8)

A garment doesn't need an NFC tag. In **Add**, choose **No tag (wardrobe only)**, or use
**Review** on a purchase card and choose **Wardrobe only**. Untagged garments have the same photos,
details, AI description and fit as any other, with a small "No tag" badge and a
**Tagged / No tag** filter in Closet.

- **Wore it** is on every garment (tagged or not), with **Undo** for 10 seconds; the
  garment shows how often and when it was last worn.
- Their laundry state is set by hand from the garment: **To laundry** and **Clean / put
  away**. Laundry Hub never guesses where they are, never calls them missing, and leaves
  them out of the closet and bin counts.
- **Attach tag** later: the next unknown tap at any station (or from the app) within
  2 minutes links to that garment. **Move tag here** takes a tag from another garment: pick
  it by name and photo, confirm once (typing a tag ID is under *Advanced*). **Replace tag** (lost tag) and **Remove tag** (back to
  untagged; history is kept) are on every tagged garment.
- An unknown tag's notification and the Add page's *Seen recently* list also offer
  **Link to an untagged garment…**.

## Wears and fit (v0.3.0)

- **Wears from taps:** tap a garment at the closet it hangs in when you take it out ("Wearing").
  Into the hamper, or still out after 4 hours = one wear; back in the closet within 4 hours =
  no wear. A garment grabbed without a tap and tapped at the laundry still counts.
- **Pile stations:** in Configure, mark a closet station as a bedside pile ("Out, could wear
  again"): at most one wear a day and three before it's washed.
- **Stats** on every garment: wears, last worn, washes and cost per wear.
- **Fit checks** (Settings → Wear & fit, per person, off by default): an occasional
  "How's the fit?" when something is taken out, at most once a day and three times a week,
  with Skip and Pause 30 days. Children get "Still fits?" every 3 months. Scores stay hidden
  unless you turn on **Show fit scores**.
- **Privacy:** weight, body measurements and fit answers stay in Home Assistant. They're
  never sent to the AI provider, never in notifications, and are redacted from diagnostics.
  Family members only see their own.

## Outfit suggestions (v0.3.1)

- **Home → Suggest an outfit** (or Occasion / Athletic): up to three outfits from what's
  clean, what's on the pile and things you haven't worn in a while, matched to your day and
  the weather (pick a weather entity in Configure; it shows in Home Assistant's units).
  One is a wildcard.
- **Days** (Settings → Days & suggestions): a weekly plan, a rotation such as 24 on / 48
  off, a calendar ("shift" = work, "DMAT"/"deployment"/"travel" = away) or what you usually
  wear. Uniform days suggest only the uniform; no phone suggestion on away days.
- **On your phone** each morning or an hour before the shift, with Wear this / Skip. Since
  v0.3.5 suggestions use the forecast for the hours you're out (high/low, rain chance,
  wind), and the latest ones survive a restart. Since v0.3.6 a calendar shift's own start
  and end set the hours (overnight and 24 h included), and "Evening ends at" sets a day
  off's.
- **Still want this?** after 8 skips and 120 unworn days: Keep, Store, Donate or Sell (a
  listing with a suggested price). Sold and donated garments free their tag.
- **Stats:** `sensor.laundry_hub_<person>_worn_90d_pct` and `_unworn_90d` (uniforms not
  counted).
- With an AI Task entity, the AI only sees garment names and descriptions: never photos,
  fit, weight or measurements.
- **Standby pile first (v0.3.28):** outfits use what's on your Standby pile, and the closet
  only for what the pile can't cover (and for the wildcard).
- **Pick what I'm wearing (v0.3.28):** on Home, choose what you have on, suggested or not. Home
  and the outfit card show it until midnight. It goes onto the Standby pile and counts as worn
  after 4 hours.

### Outfit card on a dashboard (v0.3.23)

A dashboard card shows today's suggested outfit for one or more people, one column each,
with **Wear this**, **Skip**, **Another idea** (the next of the three) and **Change** after
choosing. It shows the suggestion Laundry Hub already made (the morning one, refreshed when
the weather changes) and only makes one when there is none for today. Nothing to install:
the card loads with Laundry Hub.

```yaml
type: custom:laundry-outfit-card
people:
  - person.heather_smith
  - person.jenna_smith
display_user: 0123abcd...   # optional (v0.3.24): the screen's login; the editor fills it
full_height: true   # optional: fill a panel view (wall displays)
```

**Wall screens with their own login:** a screen signed in as a non-admin user that isn't a
person can't see anyone's outfits until an admin allows it. Edit the card, pick **People** and
the screen's login under **Screen login**, and save (v0.3.24). The card saves the share when it
next shows in an admin's browser, which is right after you save. **Configure → Outfit displays**
shows the same shares and is the place to remove one. It can then see and answer only those people's suggestions and the
photos of the garments in them, nothing else in Laundry Hub, whatever App access is set to.
Administrators see everyone; household members see themselves.

![Outfit card, wall display](docs/screenshots/outfit-card/outfit-card-wide-light.png)

Once someone picks what they're wearing (v0.3.28), their column shows that instead:

![Outfit card, wearing today](docs/screenshots/outfit-card/outfit-card-wearing-wide-light.png)

## Try-ons and returns (v0.3.2)

- **Tried — returning** on a purchase card, **Returned it** on a garment (its tag is
  freed). Both go to **Closet → Tried & returned**, with reasons, totals (waiting for
  refunds, refunded) and a reminder after 14 days.
- **Return and refund emails** from your stores are matched by order number (they never
  add cards); your phone asks why it went back.
- **Tried in a store:** photograph the label and the AI fills in brand, size and price (the
  photo is deleted right after). "Left it there", or "Bought it" to add it untagged.
- **Size notes** per brand and a **Tried before** note on cards and garments.

## Easiest adding (v0.3.4)

- **Paste a product link** in Add (or accept "Use link from clipboard?"). Shopify stores'
  own data first (with the size from the link), then the page's product data, then the
  page's text read by AI. A screenshot is the fallback when a store blocks reading. You get
  an editable preview saying how it was read, and nothing is saved until you add it.
- **From photos:** the garment and its label/care tag. The AI reads brand, size, material,
  care and color; only the garment photo is kept.
- **Up to 20 photos** become drafts you keep, edit or discard one by one (hidden until
  kept).
- **Reviewing a purchase card** also reads the email's product link.
- **From the store page:** styling notes from the model photos, "Pairs with" / "Similar"
  products, "You already own something like this" and "You have 3 navy cardigans".
  **Refresh from link** fills in empty details only.

## Care suggestions (v0.3.7)

- **No hunting for the garment:** reviewing a purchase card (in the panel or the app) suggests the wash bin and dry type from the color, material, care text,
  brand and type, for example "Darks · Hang rod". Accept, change, or **Decide care later**.
- **Care to confirm:** unsure or postponed garments get a "Confirm care" badge and a Closet
  filter. One screen lists them with photo, suggestion and bin/dry chips, plus **Accept all
  suggestions** for the sure ones.
- **At the laundry:** the first time one is tapped in, your phone asks "Darks · Hang rod —
  right?". Tapping it into a different bin on your phone is the answer, and the notification
  offers Undo.
- **Care rules:** changes are remembered for similar garments ("red cotton t-shirt → Reds")
  and listed in Settings → Care rules, where an admin can delete them.
- Nothing is blocked while care is a suggestion; it's marked "(suggested)". The AI only
  sees the garment's facts and your bin names, never fit, weight or measurements.

## Washer and dryer settings (v0.3.8)

- **Every wash bin carries its washer settings:** cycle, water temperature, spin, soil, detergent, softener/bleach
  compartment, bubble soak, extra rinse, wrinkle prevent, cycle length and handling notes.
- **Every dry type carries its dryer settings:** heat, dryness and time, or hang / lay flat / drip-dry
  instructions.
- Both have sensible defaults by name and are edited in Settings.
- **Drying is per garment:** "Wash a bin" on Home splits the load by each garment's dry type, with photos: "Dry
  in machine: 9 (Low, Normal dry)", "Take out before drying: 3 — hang 2, lay flat 1".
- **Washer-dryers:** the dry phase uses the gentlest heat any garment allows, and your phone lists what to take
  out when the spin ends. Afterwards machine-dried things are clean; hung things are drying until you tap them.
- **Settings → Washer:**
  - Pick your washer and its entities are found automatically: SmartThings, Home Connect, LG ThinQ, GE Home and
    Miele; Whirlpool is status only. Any role can be changed by hand.
  - Starting a load can put the bin's settings on the washer. Remote start is opt-in.
  - Each entity has one job. Time remaining takes only a duration sensor; with none, it's calculated from the
    completion time. A washer-dryer that can't take drying settings shows them to set on the machine, with
    **Done, I set it** to hide the reminder for that load.
  - No integration? Use a smart plug's power sensor, or Manual mode (Start load / Load done with a timer).

## Pause, offline washer, clean laundry (v0.3.9)

- **Pause washer / Resume** on the take-out notification and the Wash a bin screen, only when the washer is linked
  and its remote control is on. It never pauses by itself. Since v0.3.14 Resume counts as a remote start: it shows
  only for admins with "Start it remotely" on. Anyone can pause.
- **If the washer goes offline** (for example when a cloud integration ends) for 10 minutes, Laundry Hub switches to
  Manual quietly. Every setting is shown as written steps, with a "Washer not connected" banner, and Re-detect is
  offered when a new integration or power sensor appears.
- **Clean (to put away):** a Home tile and `sensor.laundry_hub_clean_to_put_away` for machine-dried garments.
- Garments with unconfirmed care say "(suggested)" in laundry notifications and lists. With firmware 0.3.9 the
  laundry station blinks amber three times for them.
- "Tried — returning" works on unassigned purchase cards ("Whose was this?").
- Stats sensors are created for every person who owns a garment, with no other setup.

## Power meters and owners (v0.3.10)

- **No washer integration? Use a power meter.** A power-monitoring smart plug rated for the load (15 A) on a normal
  120 V outlet, or a CT-clamp energy monitor or your panel's circuit sensor (for example SPAN) on a 240 V circuit.
  Any sensor in W works. The running threshold, quiet period and drying level are in Settings → Washer.
- **Washer-dryers:** the drying phase is spotted from power (a drop after the spin, then a sustained higher draw),
  so "take out before drying" still arrives.
- **Owners:** matched purchase cards give their person to the garment. Settings → Wardrobe can assign all garments
  without an owner in one step, or open them one by one. Garments you add are yours by default.

## Calibrate drying (v0.3.11)

- **Calibrate drying** (Settings → Washer, power-sensor mode) measures the dry phase of your next load and proposes
  a drying level (about 80% of the typical draw) for you to confirm. A finished load where drying wasn't detected
  offers the same from that load.
- A washer-dryer that goes straight from spin into drying is detected too.
- Only admins can start the washer remotely, after confirming. The iPhone app can undo what a phone tap learned.

## Progress flow (v0.3.15)

The top of Home shows where **your own** garments are: **Standby pile → Laundry bin → Drying →
Closet**, with a count on each step. Tap a step to see those garments.

- **Standby pile:** worn and not yet in a bin. What you have on right now isn't on it until you take
  it off or the day ends (v0.3.31).
- **Laundry bin:** in a wash bin, or in a washer load.
- **Drying:** in the dryer or on a rack, plus clean things still in the laundry room
  ("+N to put away").
- **Closet:** clean and put away.

Garments that have never been tapped aren't counted. Admins see their own garments here too, not
the household's.

**Standby pile by hand (v0.3.20):** a garment's page has a **Standby pile** button (panel, and the
iPhone app from 1.13), for tagged and untagged garments. Before, only scanning the tag with the
phone could put something there.

## Closets and wash bins (v0.3.19)

Closet 1 and Closet 2 are only the starting names. In **Settings → Closets** (panel, or the
iPhone app from 1.12) you can:

- **Add** a closet, or a wash bin (pick its color and which bin's washer settings it starts from).
- **Rename** one. The new name shows everywhere; garments stay put. A bin keeps its washer settings.
- **Delete** one. If garments are in it, you choose where they go first (another closet or
  **Not put away**; for a bin, another bin, including garments in the wash now), then confirm.
  Tagged and untagged garments both move. The last closet and the last bin stay.

Untagged garments can be put away in a chosen closet from the garment's **Move** row. Tap stations
keep their closets; a station whose closet was deleted puts garments away in the first closet.

**Whose closet (v0.3.20):** open a closet in **Settings → Closets** and pick the people it belongs
to. It becomes their default closet: **Back to closet** puts their clothes there when the garment
didn't come out of a known closet, and the phone lists it first. From v0.3.21, **Clean** on an
untagged garment puts it in its owner's closet too. Several people can share a closet;
each person has one.

## Laundry Hub panel

The **Laundry Hub** sidebar panel (at `/laundry`) is built for phones first and matches the
iPhone app (v0.3.3). On phones (≤ 600 px) it has the app's tab bar, Home · Closet · **Scan** ·
Add · Settings, with a raised Scan button that waits for a station tap. Wider screens get a top
bar. It uses the shared Linen & Teal look in light and dark mode ("Follow HA theme" in
Configure switches to your Home Assistant theme), and taps, moves and new garments appear
without a refresh. Design spec: [`design/tokens.json`](design/tokens.json) and
[`design/components.md`](design/components.md). Differences from the app:
[`docs/parity.md`](docs/parity.md).

- **Home**: a tile per closet and wash bin with a count and cover photos, drying items, and a
  card for missing garments. Tap a tile to open those garments in Closet.
- **Closet**: photo cards (or initials on the bin color). Search, plus filter chips for owner,
  location and wash bin. **Select** lets you move several garments to a bin, change their dry
  type or owner, set a field, or delete them.
- **Add**: tap the new tag on any station and the form fills in by itself. Then name, owner, wash
  bin and dry type (it remembers your last dry type per bin). With Wardrobe on, you can also add
  photos, purchase details and a description.
- **Settings**: bins, dry types and station health (online, last tap), with a link to the
  integration options for changes.
- **Garment detail**: photos, where it is now, bin and dry type, the care label's symbols, wardrobe
  details and the last 10 taps. Edit, **Status** (Active, Stored, For sale, Sold, Donated,
  Returned) and Delete are in the ⋯ menu; a garment that isn't Active shows its status next to
  where it is (v0.3.29).
- **Edit details (v0.3.29)** opens the purchase review's pickers (kind, size, colors and shades,
  materials and blend, Fit & shape, care symbols) with what the garment has saved. Only what you
  change is saved; the rest stays as it was.

Old links (`/laundry?page=enroll&uid=…`) still open the right screen.

Design tokens shared with Pantry Hub: [`docs/design/tokens.md`](docs/design/tokens.md).

## Wardrobe catalog (optional)

Turn on **Wardrobe catalog** in Laundry Hub → Configure. It's off by default; with it off,
everything works exactly as in v0.1.2.

- **Photos**: up to 8 per garment, taken straight from the phone camera. Each photo is resized to
  1600 px plus a 400 px thumbnail, rotated upright, and stripped of metadata such as location.
  Photos are stored in `/config/laundry_hub/photos/` and only shown to admins (and, with
  Household access, to their owner), never from `/local` or `www/`.
- **Purchase details**: brand, size (as printed, plus size system and cut), store, date, price
  (in your Home Assistant currency), product link and order reference.
- **Import from link**: paste a product page link to fill in name, brand, price and up to 4 photos. If the store answers with a "checking your browser" page, Laundry Hub says so and offers to read a screenshot instead.
  You see a preview first; nothing is saved until you tap Save. Only public http/https pages are
  fetched; local and private network addresses are refused.
- **AI descriptions** (needs an **AI Task entity** in the options): the cover and up to two more
  photos are sent to your AI Task provider, which classifies the garment from a fixed list (type,
  kind, colors, pattern, sleeve, neckline, length, fit, rise, material, formality, warmth, seasons,
  occasions) plus a one-line summary. Uncertain answers are left as "Not set". Anything you change
  by hand is locked, and re-describing never overwrites it (**Reset to AI** unlocks it).
- **Wear context**: what each garment is for (anything, work, never to work, occasions, athletic)
  and whether it's a uniform. Each person's "work" label can be renamed, for example "School".
- **Filters**: every detail above is a Closet filter with counts, plus **Needs photo** and **Needs
  review**. Search also matches details, for example "navy long sleeve".

## Purchase emails (optional)

Order emails from stores you choose become **purchase cards** (item, store, date, price,
product link, photo) that you can match to garments. Needs Wardrobe on and an AI Task entity.

1. **Configure → Purchase emails.** Enter your email address and an **app password**. For
   Gmail, turn on 2-Step Verification, then create one under Google Account → Security →
   [App passwords](https://myaccount.google.com/apppasswords). Your normal password won't
   work. Other providers: choose **Generic IMAP** and enter the server, port and folder.
   The login is tested before anything is saved.
2. **Pick your stores.** Nothing is pre-selected. Each store shows how many matching emails
   arrived in the last 90 days, and stores with emails are listed first. Add any other
   store's sender domain under *Custom sender domains* (subdomains match too). The built-in
   list is best effort: Amazon, Target, Walmart, Kohl's, Gap Inc. brands, Nordstrom, Macy's,
   H&M, Zara, Uniqlo, Lululemon, Nike and more, plus Lands' End, American Tall, L.L.Bean,
   Duluth Trading, Eddie Bauer, Outdoor Research, Backcountry, Columbia, Carhartt,
   Coldwater Creek, Brooks Brothers, Orvis, Darn Tough, Woolx, Outway, MeUndies,
   Underoutfit, Truekind, Cinderella Shoes, Amalli Talli, Blauer and First Tactical.
   - **Narvar** shipping emails are matched only on each brand's own subdomain (for example
     `landsend.narvar.com`); `narvar.com` itself is never matched and can't be added.
   - **Shopify stores by name:** shops on Shopify all send from `shopifyemail.com`, so add
     them by name (comma-separated). An email counts only if the name appears as whole words
     in the sender's name or the subject, or (once learned from the first match) it comes
     from that shop's own `store+<id>@` address. Another shop using the same name is
     refused. First Tactical and Amalli Talli are built in.
   - **Pharmacy** emails (Amazon Pharmacy) are never read, and medication or health items
     in any order are never stored.
3. **Options:** check every N minutes (default 30, at least 15), how far back the first check
   looks (none, 30, **90** or 365 days), clothing only (default on: an Amazon order for
   batteries is skipped), and archive unmatched cards after N days (default 60).

Afterwards the menu shows the status ("connected (5 stores) · last check 12 min ago · 3 new
cards") with **Edit stores**, **Change password**, **Check now** and **Disconnect**. Disconnect
deletes the stored address and password and asks whether to keep or delete existing cards.

**Using cards:**
- **Add:** after the tag, Laundry Hub asks *Is this from a recent order?* with a scrolling
  row of cards. Tapping one fills in the name, brand, size, purchase details and photo (the
  photo is copied, so dismissing the card later never deletes it). *None of these* carries
  on as normal. Nothing is ever matched automatically.
- **Finding them:** Home shows "Purchases · N to review" whenever cards are waiting, the
  Closet tab shows the count, and `/laundry?tab=closet&view=purchases` opens Purchases.
- **Closet → Purchases:** one card per item. Emails about the same order (confirmation,
  shipping, delivery) never add up; buying the same item again adds to the card's quantity
  ("×2") with its own line in the card's purchase history. Each card offers *Match to
  garment* (one garment for all units, or one unit per garment), a quantity stepper (a
  quantity you set stays put until you choose *Use the emails' count*), *Split* (pull a
  purchase out into its own card), *Merge…*, *Dismiss*, and *Not clothing* (dismisses it
  and remembers that product for that store).
- **Review one card (v0.3.16):** each card has **Review** (or tap its photo or name). Pick
  whose it is first (preselected to you; members skip this), then the details from the
  email (name, brand, size, color, material, care, each marked "from email"; blanks where
  the email didn't say), then wash bin and dry type (suggested from the care text or your
  past choices), then **Tag it now** (tap a station or your phone) or **Wardrobe only**.
  The garment joins the closet and the card leaves To review; you land back where you were.
  A ×2 card or an order with several items offers **Next item in this order**; stop any
  time with **Done**. The **Review** button at the top walks every card the same way.
  Which fields each store's emails provide: [docs/purchase-email-fields.md](docs/purchase-email-fields.md).
- **Pickers and suggestions (v0.3.18):** the details step uses pickers, not text boxes:
  kind of item, size by how it's sized (letter, number with country, waist × inseam,
  shoes with width; Length separate), up to three colors with shades (or **Match with
  camera** / **From a photo**), materials with optional blend %, and optional **Fit &
  shape** (rise, sleeve, neckline...). The care step adds the **care symbols** grouped by
  Wash, Bleach, Dry, Iron and Professional, with contradicting choices turned off. Chips
  under the fields suggest what you've used for the same brand and kind, and single-brand
  stores (Lands' End, Old Navy...) fill in the brand. If an email's color and size didn't
  come through, **Read the email again** fills them.
- **Assigning cards:** you can still select several cards and use *Assign to…* at the
  bottom, but no card needs an owner before review. Filter the inbox by All, Unassigned
  (not reviewed yet) or person. After you assign two similar items (the same size line such as "Kids", or the same
  product line) to one person, new similar cards show *Suggested: <name>*; nothing is
  assigned without a tap. With App access set to Household, members see (in the app) only
  the cards assigned to them, and can match them to their own garments, dismiss them or mark
  them Not clothing.
- **Garment detail:** a matched garment shows "From your Old Navy order, Nov 22" with a link
  to the product.
- Shipping and delivery emails for an order you already have update its card. If one lists a
  clothing item that isn't on a card yet (a partial shipment), it gets its own card.
- **Archived** (in Purchases) lists dismissed and auto-archived cards, newest first. **Restore**
  puts one back; its photo is downloaded again if the email had one.
- **Uniform suppliers** (Blauer, First Tactical): garments matched to their orders start with
  *Uniform* ticked (you can untick it). Purchases offers once per store to mark garments you
  already matched from them as uniform.
- **Settings** shows a read-only *Purchase emails* row (connected, stores, last check, new
  cards, last problem) with a link to Configure. After updating it shows once "Cleaned up:
  X marked not clothing (restorable), Y health items removed, Z duplicates grouped" for
  cards made by older versions; cards marked not clothing are in Purchases → Archived,
  where Restore brings them back. If the AI wasn't available for that cleanup (it tries at
  the next 3 checks), Settings says so and offers **Reclassify old cards**.

> **Privacy:** Laundry Hub only reads mail, and only from the stores you opt in to. It opens
> the folder read-only and never sends, deletes, moves or flags messages. It reads the
> headers of matching messages first and fetches the text of opted-in senders only (no
> attachments). That text is sent to the AI provider behind your AI Task entity to find the
> items. Only the card fields are kept, plus the sender's domain and Message-ID to avoid
> duplicates. Email text, subjects, addresses and the AI's raw answer are never stored or
> logged, and diagnostics never show them or the password.

If Google stops accepting the password (for example, you revoked the app password), a repair
appears under **Settings → Repairs**; it asks for a new app password and tests it.

> **Privacy:** when a garment is described, its photos and details are sent to the AI
> provider behind the AI Task entity you chose. Nothing is sent unless Wardrobe is on and an
> AI Task entity is set. Product-link imports fetch only the page you paste and its images.

## App access (iPhone app)

Laundry Hub can serve a second client, the iPhone app, through Home Assistant's own login and
websocket. The contract is in [`docs/app-api.md`](docs/app-api.md).

- **Admins only** (default): only HA administrators can use Laundry Hub, exactly as before.
- **Household:** other HA users (members) can use the app too. Each member sees, phone-taps and
  edits only their own owner's garments (name, notes, photos, size and wear for). They can also
  add a garment for themselves: tap the new tag with their phone, then name it and pick a wash
  bin and dry type (within 30 minutes of the tap). Their first photo is described automatically
  if an AI Task entity is set. Deleting, zones, bulk changes, editing descriptions, purchase
  emails and other people's garments stay admin-only.
  After choosing Household, pick which person each HA user is. Users linked to a person in
  Settings → People are filled in for you.
- A phone can act as a tap station. Its taps go through the same rules, flash the zone light,
  and show up in `event.laundry_hub_tap` with station `phone:<device name>`.

## Entities

| Entity | State | Attributes |
|--------|-------|------------|
| `sensor.laundry_hub_<closet>_count` (one per closet, named after it: `closet_1_count`, `closet_2_count`, `hall_closet_count`...) | tagged garments put away there | – |
| `sensor.laundry_hub_in_wash` | garments in the wash | `bins` (name → count), `bin_ids` |
| `sensor.laundry_hub_drying` | garments drying | `dry_types` (name → count) |
| `sensor.laundry_hub_missing` | missing garments | `garments` (up to 50), `truncated` |
| `sensor.laundry_hub_unknown_tags` | unknown tags not yet enrolled | `last_unknown` |
| `sensor.laundry_hub_unmatched_purchases` | purchase cards waiting to be matched | – |
| `sensor.laundry_hub_bin_<slug>` | garments in that wash bin (one per bin, created and removed with the bin) | – |
| `event.laundry_hub_tap` | event types `in_wash`, `drying`, `put_away`, `unknown` | garment, uid, station, mode, zone, repeat |

## Actions

| Action | Fields |
|--------|--------|
| `laundry_hub.enroll_garment` | `uid`, `name`, `wash_bin`?, `dry_type`?, `owner`?, `notes`?, `location`? (returns `garment_id`) |
| `laundry_hub.update_garment` | `garment` (id or UID), `name`?, `owner`?, `wash_bin`?, `dry_type`?, `notes`?, `add_uid`?, `remove_uid`? |
| `laundry_hub.remove_garment` | `garment` |
| `laundry_hub.set_location` | `garment`, `location` (`closet_1`, `closet_2`, `in_wash`, `drying`) |
| `laundry_hub.reassign` | `field` (`wash_bin`/`dry_type`), `to`, and `garments` or `from` (returns `moved`) |
| `laundry_hub.flash_zone` | `zone` (wash bin or dry type, name or id) |
| `laundry_hub.import_product_url` | `url`, `garment`?, `apply`? (returns the details found; with `apply` saves them). Needs Wardrobe on |
| `laundry_hub.describe_garment` | `garment` (describes it with the AI Task entity). Needs Wardrobe on |
| `laundry_hub.check_purchase_emails` | – (checks the connected mailbox now; returns counts of new and updated cards) |

Wash bins and dry types accept a name (case-insensitive) or a subentry id. A garment can
have several tags (replacement tags), and a tag belongs to at most one garment.

Example automation, announcing when something goes in the dryer:

```yaml
triggers:
  - trigger: state
    entity_id: event.laundry_hub_tap
    attribute: event_type
    to: drying
actions:
  - action: notify.mobile_app_phone
    data:
      message: "{{ state_attr('event.laundry_hub_tap', 'name') }} → {{ state_attr('event.laundry_hub_tap', 'zone') }}"
```

## Tap stations and lights

- Station firmware, wiring and flashing: [`esphome/README.md`](esphome/README.md)
- WLED segment table and power limits: [`docs/wled.md`](docs/wled.md)

| Seg | Zone            | LEDs (start–stop excl.) |
|----:|-----------------|-------------------------|
| 0–4 | Darks, Lights & whites, Colors, Reds, Delicates | 0–24, 24–48, 48–72, 72–96, 96–120 |
| 5–7 | Dryer, Hang rod, Lay flat | 120–138, 138–156, 156–174 |

## Compatibility

The iPhone app and the server agree on a version through `api_info` and `hello` (see
[`docs/app-api.md`](docs/app-api.md#compatibility-026)).

| | Server (this integration) | iPhone app |
|---|---|---|
| API version | Speaks `api_version` 1 (`api_versions_supported: [1]`) | Speaks `api_version` 1 |
| Oldest accepted | `min_client` 1: any app build | Every build needs Laundry Hub 0.2.3 or later |
| New features | Announced in `capabilities` | Shows a feature only when the server announces it |

Every app build works with Laundry Hub 0.2.3 or later; each feature turns on when the server
announces its capability. For everything a build can do, it needs:

| App version (build) | Needs Laundry Hub for all its features |
|---|---|
| 1.0 (build 1) | 0.2.3 |
| 1.1 (builds 2–3) | 0.2.8 |
| 1.2 (build 4) | 0.3.6 |
| 1.3 (build 5) | 0.3.9 |
| 1.4 (build 6) | 0.3.13 |
| 1.5 (builds 7–8) | 0.3.14 |

If the app says the server is too old, update Laundry Hub in Marketplace (HACS). If the server says the app
is too old, update the app.

## Privacy

No data leaves your Home Assistant except to services you configure. The developer collects
nothing. The full policy, covering this integration and the iPhone app:
[`PRIVACY.md`](PRIVACY.md). It's also linked from the panel's **Settings → About**.

### Where data is stored

The catalog is stored locally in `/config/.storage/laundry_hub` (format v3.3): versioned, written
atomically and debounced. Purchase cards are kept there too. Photos (garments and cards) live in
`/config/laundry_hub/photos/`. Diagnostics redact names, owners, notes, tag UIDs, photos,
purchase details, notify targets, the email address, the password and custom sender domains.

**Going back to v0.2.0–v0.2.2:** no restore is needed. They read the v3.3 file and ignore the
parts they don't know (purchase cards, revision numbers).

Garment photos are served only to administrators, and to members (Household access) for their
own garments.

**Going back to v0.1.2:** v0.2 converts the catalog to a new format and keeps the old one as
`/config/.storage/laundry_hub.v2.backup`. To roll back: stop Home Assistant, install v0.1.2,
replace `/config/.storage/laundry_hub` with the backup file (rename it), then start Home Assistant.
Changes made under v0.2 are not in the backup.

## Support

Ask questions and report bugs in [GitHub Issues](https://github.com/thermitehash/ha-laundry-hub/issues).
Please include:

- the Laundry Hub version (panel **Settings → About**), the Home Assistant version, and the
  iPhone app build if it's involved;
- what you did, what you expected, and what happened;
- debug logs: add this to `configuration.yaml`, restart, reproduce the problem, then copy the
  `custom_components.laundry_hub` lines from **Settings → System → Logs**:

  ```yaml
  logger:
    logs:
      custom_components.laundry_hub: debug
  ```

- diagnostics (**Settings → Devices & services → Laundry Hub → ⋮ → Download diagnostics**).
  Names, tags, photos, purchases and credentials are redacted, but read the file before
  posting it.

## Troubleshooting

- **No LED feedback**: select the station's ESPHome device in Laundry Hub → Configure. The
  log says `Feedback action esphome.<name>_feedback not available` if the device is offline.
- **Taps ignored**: check the log for `Ignoring tap`. A bad UID, an unknown `station_id`, or a
  tap from a device other than the configured one is logged and dropped.
- **Purchase emails: "Google rejected the password"**: use an app password, not your normal
  password, and check that 2-Step Verification is on.
- **Purchase emails: "1 email couldn't be read"**: one order email failed three times and was
  set aside so the rest keep importing. Use **Retry unreadable emails** (Settings in the panel,
  or Configure); the HA log line "An order email from … couldn't be read" says why.
- **Purchase emails: no cards**: check that the store is ticked in *Edit stores* and that
  its emails come from a domain in the list (add it under *Custom sender domains* if not).
  *Check now* shows the counts.
- **Light does not flash**: the zone needs a light entity, and the entity must be available.
  Use *Test light* on the Status page.

## Known limitations

- Hardware-dependent behaviour (reader timing, RF range through silicone tags, WLED segment
  power-on behaviour) is untested.
- One flash at a time across all zones (last tap wins), by design.
- The missing sensor refreshes hourly (and on every change).
- Purchase emails: the store list is best effort, and extraction quality depends on your AI
  Task provider. Links are only kept if they appear exactly in the email.

## Uninstall

1. Delete the integration under **Settings → Devices & services → Laundry Hub**, then remove
   it in Marketplace (HACS).
2. Optionally delete `/config/.storage/laundry_hub` and `/config/laundry_hub/` (photos) to
   remove every file.
3. In the iPhone app, sign out first: signing out revokes the token and removes it from your
   iPhone. Then delete the app. If you delete the app without signing out, iOS keeps the token
   in the Keychain until the app is reinstalled and opened (it's then deleted). You can also
   revoke it any time in your Home Assistant profile → **Security**.

## Releases and versions

`custom_components/laundry_hub/manifest.json` → `version` is the single source of truth.
`const.py`, `pyproject.toml` and the firmware's `firmware_version` must match it (CI checks this).

To release, bump all four in a PR that also adds `docs/releases/v<version>.md` (line 1:
`# v<version>: <short title>`, then plain-language bullets). A PR that changes
`custom_components/` or `esphome/` fails CI unless it raises the version. After merge, the
**Release** workflow runs when **Validate** passes on `main` and publishes the GitHub release
`v<version>` from that exact commit. If that version was already released, it does nothing.
Never tag by hand.

Validate runs on Linux. To add the macOS jobs, start it by hand (Actions → Validate → Run
workflow) and tick the macOS box.

## Development

```bash
pip install -r requirements_test.txt
pytest tests --cov            # 90 % coverage gate
ruff check . && mypy --strict && yamllint .
mutmut run && mutmut export-cicd-stats && python script/mutation_gate.py
make -C esphome/tap-station/tests
```

## License

MIT. See [`LICENSE`](LICENSE).
