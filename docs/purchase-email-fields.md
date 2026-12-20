# Which fields each store's order email provides

Laundry Hub has no per-store parsers. Every opted-in order email goes through one AI read
(`extract.py`), and the review (v0.3.16) prefills whatever that read returns. So what you
see prefilled depends on what the store prints in its email.

**Important:** the table is built from the test fixtures, which are **hand-written samples**
modelled on each store's email layout, not real emails. None of Heather's real sample
emails print material or care. Treat this as "what we test", not a guarantee of what a
store sends.

Key: **yes** = its own field or label · **in name** = folded into the product name and split
out (for example "Wow Jeans - Black / 8 / Tall") · **—** = not in the email, left blank in
the review

| Store (sample) | Name | Brand | Color | Size | Material | Care | Qty |
|---|---|---|---|---|---|---|---|
| Old Navy | yes | from store (v0.3.18) | in name | in name (incl. Tall) | — | — | — (1) |
| Amazon | yes | yes (when the listing has one) | yes / in name | yes (incl. Tall) | — | — | yes |
| Target | yes | in name (e.g. Universal Thread) | in name | in name | — | — | — (1) |
| Lands' End | yes | from store (v0.3.18) | yes ("Color: Estate Green") | yes ("Size: XL"; Tall from the name) | — | — | — (1) |
| Shopify store (variant line) | yes | — | in name (after size) | in name (before color) | — | — | — (1) |
| Shoe store | yes | — | yes | yes (incl. width, e.g. 8.5 W) | — | — | — (1) |
| Outdoor Research, Blauer, First Tactical | yes | — | in name | in name | — | — | — (1) |

"— (1)" means the email doesn't print a quantity, so the card counts 1 per line.

**Material and care.** No store above prints them in the samples. The extraction still
accepts them, and one test (`lands_end_care` in `tests/test_v0316.py`) feeds a hypothetical
email that does print them, to prove they'd be prefilled and marked "from email". When an
email has no care text, the wash bin and dry type are suggested from the garment name's
fabric word or the owner's past choices for that brand, never marked "from email".

Fixtures: `tests/test_v0316.py` (`EMAILS`, one per email shape) and `tests/fixtures/email/*.eml`
(full sample emails used by the purchase tests).

v0.3.18: single-brand stores fill the brand from the store ("from store"). The Lands'
End emails print `Color:` and `Size:` per item; cards imported while the AI read that
carries them failed came in without them. That read is now retried and logged, and
**Read the email again** on the review fills cards already imported.
