# Laundry Hub components

One description of the shared building blocks, for the Home Assistant panel
(`custom_components/laundry_hub/frontend/`) and the iOS app
(`laundry-hub-ios`). Colours, type, spacing, radii, shadows and icons come
from [`tokens.json`](tokens.json); the panel's `tokens.css` is generated from
it (`script/gen_tokens.py`). Labels are the same words on both platforms.

## Tab bar (narrow layout)

- **Home · Closet · [Scan] · Add · Settings.** Icons: `house`, `square.grid.2x2`,
  `wave.3.right`, `plus.circle`, `gearshape` (SF Symbols) /
  `mdi:home-outline`, `mdi:view-grid-outline`, `mdi:nfc-variant`,
  `mdi:plus-circle-outline`, `mdi:cog-outline`.
- **Scan** is a raised round button (64 pt, accent fill, `shadow.raised`),
  centred, in the same place on every view. On iOS it reads a tag with the
  phone. On the web it waits 2 minutes for a station tap, with a countdown sheet.
- Closet shows a badge with the number of purchases to review.
- Narrow means ≤ 600 px wide, or Home Assistant's `narrow` flag. Wider screens get a
  top bar with segmented tabs and a Scan pill.

## Garment card

Photo (or initials on the wash-bin colour), name, and one status line (where it is).
Optional badges: "No tag", "Wearing"/"Out", "Missing" (warn). Corner radius
`radius.card`; at least `touch` (44) tall. Tapping it opens the garment.

## Purchase card

Thumbnail, name (×N for several units), then store · date · price and brand ·
colour · size · cut. "For <person>" when assigned, and "Tried before: size M,
returned (too small)" when there's an earlier try-on. Actions are always buttons:

- **Review** (primary; tapping the photo or name does the same);
- Tried — returning (asks "Whose was this?" on an unassigned card);
- Match to garment;
- Merge…;
- Dismiss;
- Not clothing.

No owner control on the card (v0.3.16). The app's swipes still work: right is Match,
left is Dismiss.

**Review (v0.3.16)**, for one card or, from the top Review button, for every card:
the card at the top, step dots, then:

1. **Whose is it?** Chips for each person plus "No owner", preselected to the
   signed-in person (then to the last pick, within one review session). Members
   skip this step.
2. **Details:** name, brand, size, colour, material and care text, prefilled from the
   order email with a small "from email" label each; unknown ones blank. Editing a
   value drops its label.
3. **Care:** wash bin and dry type chips, preselected to the suggestion (from the care
   or fabric text, or the person's past choices for that brand and kind) with a
   "suggested" label, else "Suggest for me"; a "Decide care later" checkbox.
4. **Add it to the closet:** a summary, then **Tag it now** (a station or phone tap)
   or **Wardrobe only**.

The first step also offers "It's a garment I have" (Match), Not clothing and, in the
top Review, Skip. After a garment is added: **Next item in this order** for a ×N card
or another card from the same order, and **Done**, which goes back to Purchases at the
same scroll position.

## Chips and filters

Pills (`radius.pill`) with an optional count. `aria-pressed` / a selected state
uses the accent tint. Rows scroll sideways on phones and wrap where noted.

## Status badge

A pill with the laundry state in words: In Closet 1, In wash · Darks,
Drying · Hang rod, Wearing, Out, Missing · …. State colours are in
`state.*` (`put-away`, `wearing`, `in-wash`, `drying`, `missing`, `new`).

## Quick-action row

On the garment page, under the header:

- One compact row of equal tiles (icon over a short label, at least 44 pt tall); more than four wrap in threes.
- "Wore it" and "Standby pile" (any garment).
- Its owner's closet. With no owner, or an owner without a closet: "Put away", a menu of every closet.
- To laundry (untagged garments; on iOS tagged ones get their wash bin and dry type).
- What can't be used now (the closet it's already in, To laundry while in the wash) isn't shown.
- "Back to closet / To laundry" while the garment is out.

It also shows wears, last worn, cost per wear and washes.

## Toast with Undo

A dark bar above the tab bar for 10 seconds: "Wore Navy cardigan · Undo".
Errors are plain words, never codes.

## Empty states

A ring with an icon, one bold line and one hint. For example: "No garments yet ·
Tap a new tag on any station to add your first one", "All reviewed ·
Nothing else is waiting", "Nothing tried and returned".

## Sheets

On phones a sheet is full height (from the top safe area) with a title, a close
button and its actions at the bottom. On wide screens it's a floating panel on
the right.

## Garment page section order

Both platforms use this order:

1. Where it is now (status badge, "No tag"), then photos.
2. Header (name, owner, bin/dry type).
3. Quick actions.
4. Actions (status: Active/Stored/For sale/Sold/Donated/Returned, Returned it, listing).
5. Description.
6. Details.
7. Purchase & fit.
8. Tag.
9. Recent taps.

## Progress flow (v0.3.15)

- On Home just below the "Laundry Hub" title, above every other card: a card with four steps in one row
  at 390 pt, joined by chevrons: **Standby pile → Laundry bin → Drying → Closet**.
- Each step: a 52 pt round icon in the accent tint (`flow-standby`, `flow-bin`,
  `flow-drying`, `flow-closet` in the icon map, tinted with the matching state
  colour), the count as a badge on its top-right corner, the label underneath.
  Drying adds a small "+N to put away" line when some are clean in the laundry room.
- A step at 0 is dimmed (icon and label at 45 %, grey badge) but still opens.
- Counts are the signed-in person's own garments only (admins too), from
  `data.flow`. Hidden when the user isn't linked to a person (`flow: null`).
- Tapping a step opens the garment list filtered to that step:
  - title = the step's name, with a Home back button;
  - a removable chip "Yours · <step>";
  - Drying lists "Drying · N" then "To put away · N";
  - a footer "N garments without a tracked state aren't shown" when there are any.

## v0.3 cards

- **Today (suggestions):** the day type and weather, then up to 3 outfits as a
  row of thumbnails and names (one marked "Wildcard"). Each outfit has Wear this /
  Skip. Below: Suggest again · Occasion · Athletic.
- **Fit question:** the neutral question ("How's the fit on the … lately?"),
  five equal buttons Tight · Snug · Just right · Loose · Baggy, and Skip /
  Pause 30 days. The follow-up card asks length and look & feel (1–5).
- **Still want this?** Skipped N times, not worn in N days, then Keep · Store ·
  Donate · Sell.
- **Tried & returned:**
  - totals (waiting for refunds, refunded, overdue);
  - one card per item with its outcome and reason chips, plus Sent back /
    Refunded / Kept it after all;
  - size notes per brand;
  - Tried in a store, with Read a label.
