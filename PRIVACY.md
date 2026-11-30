# Privacy policy

**Last updated: 30 November 2026**

This policy covers two things:

- **Laundry Hub**, the Home Assistant integration in this repository.
- **Laundry Hub: NFC Wardrobe**, the iPhone app that works with it.

## The short version

The developer collects nothing. There are no accounts, analytics, tracking, ads or crash
reporting code. Laundry Hub itself never sends anything to the developer. Apple may pass on
crash reports, usage data and feedback that you choose to share (see **Apple** below). Your
data stays on your own Home Assistant server and your own devices. It goes elsewhere only to
services you set up yourself.

## Where your data goes

The app talks only to **your own Home Assistant**:

- either its address on your home network;
- or the remote URL you enter yourself, such as Home Assistant Cloud or your own domain.

The integration runs inside your Home Assistant and keeps its data there. The developer runs
no servers. The only thing the developer publishes online is the app's static sign-in page,
hosted by GitHub (see below); it never receives your data.

When you sign in, your Home Assistant server (not the app) loads the app's sign-in page at
thermitehash.github.io/laundry-hub-ios/client/ to confirm the sign-in redirect. GitHub, which
hosts that page, sees your server's internet address, as with any web page.

## What the app and the integration handle, and why

| Data | Why |
|------|-----|
| Garments (name, tag, wash bin, dry type, owner, notes, size, care) | To track where each garment is and how to wash and dry it |
| Photos of garments | To show and recognise your clothes; optionally described by AI (see below) |
| Purchases (order details from the emails you choose to connect) | To add new clothes and track try-ons and returns |
| Wear and try-on records | Wear stats, outfit suggestions and return reminders |
| Fit details you enter | Fit questions and suggestions. Weight, body measurements and fit scores travel only between your Home Assistant and your own devices, and are left out of AI requests, notifications and diagnostics. |
| Washer status | Following a load and telling you when it's done |
| Your Home Assistant access token | To sign in to your server. The app stores it in the iOS Keychain on your iPhone. |

In a household, each member sees only their own garments and records. Admins see everything.

## iPhone permissions

The app asks for these only when a feature needs them. You can turn each off in iOS
Settings.

- **NFC:** to read a garment's tag when you hold it to your iPhone.
- **Camera and photo library:** to take or pick garment photos, and screenshots of product
  pages for Smart add.
- **Notifications:** to tell you when a load is done and what to take out before drying.
  Notifications are created on your iPhone by the app itself (local notifications). There is
  no push service; nothing is sent through Apple's or anyone's servers. Notifications from your
  own Home Assistant automations through the Home Assistant Companion app are separate and not
  part of this app.
- **Local network:** to find your Home Assistant server on your home network.

## AI features

Smart add, garment descriptions and care suggestions don't run on the developer's servers.
They run on your Home Assistant, through the AI provider you configured there, for example
an AI Task entity. That provider's own privacy policy applies to what it receives. If you
haven't configured one, these features don't send anything anywhere.

When Smart add reads a product link, **your Home Assistant server** fetches the page from the
retailer. The request comes from your server, not from the developer.

## Share extension

When you share something to Laundry Hub from another app, only the link, text or image you
shared is sent, and only to your own Home Assistant server.

## Apple

The iPhone app is distributed through TestFlight, and later the App Store. Apple's privacy
policy applies to those services. The app contains no analytics or crash-reporting code, but
Apple may pass on to the developer:

- crash reports and usage data, if you choose to share them with app developers in iOS
  Settings;
- feedback you send through TestFlight, including any screenshots.

These are used only to fix problems.

## Purchase emails (optional)

If you connect an email account in the integration, your Home Assistant reads order emails
from the stores you choose. The address and app password stay on your server and are left
out of diagnostics.

## Deleting your data

- **Garments:** delete them in the app or in the Laundry Hub panel in Home Assistant.
- **On your iPhone:** signing out revokes the token and removes it from your iPhone. If you
  delete the app without signing out, iOS keeps the token in the Keychain until the app is
  reinstalled and opened (it's then deleted). You can also revoke it any time in your Home
  Assistant profile → **Security**.
- **On your server:** removing the Laundry Hub integration removes its data from Home
  Assistant. To remove every file, delete `/config/.storage/laundry_hub` and
  `/config/laundry_hub/` as well.

## Children

Laundry Hub isn't directed at children. It collects no data from anyone, children included.

## Changes to this policy

If this policy changes, the new version is published here with a new date above. Earlier
versions stay in this repository's history.

## Contact

Questions or concerns: open an issue at
<https://github.com/thermitehash/ha-laundry-hub/issues>.
