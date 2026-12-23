# Panel ↔ iOS parity

The panel's narrow layout (≤ 600 px, or Home Assistant's `narrow`) follows the
iOS app: the same tab bar with a raised centre **Scan** button, the same Home
card order (Purchases first when there are any), the same garment page section
order, the same labels, and buttons for every swipe. Both use one design spec,
[`design/tokens.json`](../design/tokens.json) (see
[`design/components.md`](../design/components.md)).

## The check

`node tests/panel/parity.mjs` (CI job **panel**) runs the panel at 390×844 in light
and dark mode. It saves `docs/screenshots/panel-mobile/<name>.png`, using the iOS
repo's screenshot names (without the device suffix), and fails if the tab bar or
the Scan button moves between views.

| Screenshot | Screen | iOS |
| --- | --- | --- |
| `1-home-{light,dark}` | Home (no purchases waiting) | same name |
| `12-home-purchases-{light,dark}` | Home with the Purchases card first | same name |
| `2-closet-{light,dark}` | Closet | same name |
| `3-add-{light,dark}` | Add (waiting for a tag) | same name |
| `4-settings-{light,dark}` | Settings | same name |
| `5-detail-{light,dark}` | Garment page | `5-detail-light` |
| `13-purchases-inbox-{light,dark}` | Purchase inbox | same name |
| `15-purchases-review-{light,dark}` | Purchase Review mode | same name |
| `19-closet-no-tag-{light,dark}` | Closet filtered to No tag | `19-closet-no-tag-light` |
| `21-untagged-tags-{light,dark}` | An untagged garment's Tag section | `21-untagged-tags-light` |
| `27-attach-countdown-{light,dark}` | Attach tag: waiting for a tap | new (suggested iOS name) |
| `28-move-tag-picker-{light,dark}` | Move tag here picker | new |
| `29-scan-{light,dark}` | Scan: waiting for a station tap | new |
| `30-suggestions-{light,dark}` | Today's outfit suggestions | new |
| `65-wearing-pick-{light,dark}` | What are you wearing? (v0.3.28) | not in the app yet |
| `66-wearing-home-{light,dark}` | Home: Wearing today (v0.3.28) | not in the app yet |
| `83-wearing-now-{light,dark}` | What are you wearing?, changing it: Wearing now apart from the Standby pile (v0.3.31) | `70-wearing-pick` (1.20) |
| `31-fit-question-{light,dark}` | Fit question card | new |
| `32-still-want-{light,dark}` | Still want this? card | new |
| `33-tried-returned-{light,dark}` | Tried & returned | new |
| `58-closets-settings-{light,dark}` | Settings: Closets and Add wash bin (v0.3.19) | same name (1.12) |
| `59-closet-delete-{light,dark}` | Delete a closet: where its garments go | same name (1.12) |
| `60-bin-delete-{light,dark}` | Delete a wash bin: where its garments go | same name (1.12) |
| `67-owner-closet-{light,dark}` | Untagged garment: only its owner's closet offered (v0.3.27) | same name (1.14) |
| `68-in-owner-closet-{light,dark}` | The same garment once it's in that closet | same name (1.14) |
| `79-garment-care-status-{light,dark}` | Garment page: care icons under the name, Stored beside where it is (v0.3.29) | same name (1.18) |
| `80-garment-status-menu-{light,dark}` | Status in the ⋯ menu | same name (1.18) |
| `81-garment-pickers-{light,dark}` | Edit: the review's pickers, filled from the garment | same name (1.18) |
| `82-garment-shape-care-{light,dark}` | Edit: Fit & shape and care symbols | same name (1.18) |

The numbers 27–33 continue the iOS sequence (the app's last screenshot is 26), so
the app can use the same names for its versions of these screens. 58–60 come from
`tests/panel/smoke.mjs` (the v0.3.19 closets block) and match the app's 1.12 screenshots.

## Intentional differences

- **No NFC on the web.** iOS Scan reads a tag with the phone. The panel's Scan waits
  2 minutes for a tap at any station, with a countdown, and says so. A known
  garment opens; a new tag starts Add.
- **Swipes are buttons.** The panel has no swipe gestures. Every swipe action is a
  visible button (Match, Dismiss, Not clothing…), and Review mode has the same big
  buttons as the app.
- **Sheets cover the tab bar.** In the app the Scan button floats over sheets. In
  the panel a full-height sheet covers the tab bar until it's closed (the tab bar
  doesn't move).
- **Wider screens** (tablets, desktop) use a top bar with segmented tabs and a Scan
  pill instead of the bottom tab bar. The app is phone-only.
- **Follow HA theme** (Configure) switches the panel's accent and surfaces to the
  Home Assistant theme. The default is the shared Linen & Teal look. The app always
  uses Linen & Teal.
- **Settings** that only make sense on a phone (iPhone taps, sync, sign-in) aren't
  in the panel. Settings that live in Home Assistant (bins, stations, purchase
  emails) link to Configure.
- **Dynamic Type** (the app's `ax-xxxl` screenshots) has no web equivalent beyond
  the browser's zoom.
