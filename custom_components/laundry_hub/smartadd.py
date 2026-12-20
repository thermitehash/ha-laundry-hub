"""The easiest possible adding (v0.3.4).

One paste, one share or one photo, then a confirm:

* **A product link** is read in this order:
  1. Shopify ``<product>.js`` / ``.json`` (with the size variant from
     ``?variant=`` or the chosen size);
  2. the page's JSON-LD / Open Graph data;
  3. the page's visible text read by AI (no cookies, size-capped);
  4. a screenshot of the page read by AI (the last resort, when the store
     blocks automatic reads).

  The preview says which worked (``method``), every field is editable, and
  nothing is saved until Apply. Tracking parameters are stripped and the
  clean link is kept on the garment, so "Refresh from link" can re-read it on
  demand. A refresh only fills empty fields and never touches fields the user
  edited.
* **Styling** from the page's model/lifestyle photos (AI, images only, at
  most 6, discarded afterwards): ``styling_notes`` and ``styled_with``
  (garment-type descriptors, never brands). **Related items** ("Pairs with",
  "Similar", at most 8) come from JSON-LD and Shopify recommendations, and
  are matched against the wardrobe ("You already own something like this").
* **Photos first:** the garment and/or its label and care tag; the AI reads
  brand, size, material, care, colour and type. The first photo is kept;
  label photos are read and discarded.
* **Bulk:** up to 20 photos become *draft* garments, reviewed one by one
  (Keep / Edit / Discard). Drafts are invisible everywhere else until kept.

Every fetch goes through ``importer``'s SSRF guard (pinned DNS, public hosts
only, re-checked redirects, size caps).
"""

from __future__ import annotations

from collections.abc import Callable
import logging
import re
from typing import TYPE_CHECKING, Any

from homeassistant.helpers import selector
import probatio

from . import taxonomy as tx
from .const import IMPORT_MAX_IMAGES, SUBENTRY_DRY_TYPE, SUBENTRY_WASH_BIN
from .importer import (
    MAX_GALLERY,
    MAX_RELATED,
    ImportFailed,
    ProductData,
    care_from,
    check_url,
    fetch_image,
    fetch_product,
    fetch_shopify,
    strip_tracking,
)
from .photos import PhotoError, ProcessedImage, process_image

if TYPE_CHECKING:
    from .hub import LaundryHub
    from .models import Garment

_LOGGER = logging.getLogger(__name__)

MAX_PHOTOS = 3  # photo-first: the front, the label, the care tag
MAX_BULK = 20
DRAFT = "draft"
METHOD_LABEL = {
    "store_data": "Read from store data",
    "ai_text": "Read by AI",
    "ai_screenshot": "Read by AI from a screenshot",
    "ai_photo": "Read by AI from your photos",
}
_SIZE_LINE = re.compile(
    r"\b(kids?|girls?|boys?|toddler|baby|infant|youth|junior|mens|men|womens|women)\b",
    re.I,
)
_LINE_ALIAS = {
    "kid": "kids", "girl": "girls", "boy": "boys", "men": "mens", "women": "womens",
    "infant": "baby", "junior": "youth",
}  # fmt: skip
_WORD = re.compile(r"[a-z]+")


def _text(value: Any, limit: int) -> str | None:
    text = " ".join(str(value or "").split())[:limit]
    return text or None


def _words(value: Any) -> set[str]:
    return set(_WORD.findall(str(value or "").lower()))


class SmartAdd:
    """Link, screenshot and photo imports; drafts; refresh; owned matches."""

    def __init__(self, hub: LaundryHub) -> None:
        """Initialize."""
        self.hub = hub

    # --- AI structures (all within the schema budget) ------------------------------

    @staticmethod
    def product_structure() -> probatio.Schema:
        """What a product page (text or screenshot) says."""
        text = selector.TextSelector()
        number = selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=0, max=100000, mode=selector.NumberSelectorMode.BOX
            )
        )
        fields = {
            "name": "Product name",
            "brand": "Brand, or empty",
            "color": "Colour of this item, or empty",
            "material": "Fibre content, or empty",
            "sizes": "Sizes offered, comma separated, or empty",
            "care": "Care instructions, or empty",
            "currency": "ISO currency code, or empty",
        }
        schema: dict[Any, Any] = {
            probatio.Required(k, description=d): text for k, d in fields.items()
        }
        schema[probatio.Required("price", description="Price, 0 if none")] = number
        return probatio.Schema(schema, extra=probatio.REMOVE_EXTRA)

    @staticmethod
    def photo_structure() -> probatio.Schema:
        """What garment / label / care-tag photos show."""
        text = selector.TextSelector()
        types = selector.SelectSelector(
            selector.SelectSelectorConfig(options=list(tx.TYPES))
        )
        fields = {
            "name": "A short name for the garment",
            "brand": "Brand on the label, or empty",
            "size": "Size on the label, or empty",
            "material": "Fibre content, or empty",
            "care": "Care symbols or text as words, or empty",
            "color": "Main colour",
            "subtype": "Kind, e.g. cardigan, jeans",
        }
        schema: dict[Any, Any] = {
            probatio.Required(k, description=d): text for k, d in fields.items()
        }
        schema[probatio.Required("type", description="Garment type")] = types
        return probatio.Schema(schema, extra=probatio.REMOVE_EXTRA)

    @staticmethod
    def styling_structure() -> probatio.Schema:
        """How the store's model photos wear the item."""
        text = selector.TextSelector()
        fields = {
            "styling_notes": "One or two sentences: how it's worn",
            "styled_with": "Garment types it's paired with, comma separated",
            "occasion": "Occasion or vibe, a few words",
            "fit_as_worn": "Fit as worn, e.g. oversized, cropped, belted",
        }
        return probatio.Schema(
            {probatio.Required(k, description=d): text for k, d in fields.items()},
            extra=probatio.REMOVE_EXTRA,
        )

    async def _ai(
        self,
        task: str,
        instructions: str,
        structure: probatio.Schema,
        attachments: list[dict[str, str]] | None = None,
    ) -> dict[str, Any] | None:
        entity = self.hub.wardrobe.ai_entity
        if not entity:
            return None
        from .describe import _generate_data  # noqa: PLC0415

        try:
            result = await _generate_data(
                self.hub.hass,
                task_name=task,
                entity_id=entity,
                instructions=instructions,
                structure=structure,
                attachments=attachments or None,
            )
        except Exception as err:
            _LOGGER.debug("AI %s unavailable: %s", task, err)
            return None
        return result.data if isinstance(result.data, dict) else None

    # --- reading a link ------------------------------------------------------------

    async def async_read_link(
        self, url: str, *, size: str | None = None
    ) -> ProductData:
        """Store data first, then the page's text read by AI."""
        clean = strip_tracking(url)
        try:
            await check_url(self.hub.hass, clean)
        except ImportFailed as err:
            raise self._err(err) from err
        product = await fetch_shopify(self.hub.hass, url, size=size)
        if product is not None:
            return product
        try:
            product = await fetch_product(self.hub.hass, url, allow_text=True)
        except ImportFailed as err:
            if err.key in ("import_blocked", "import_timeout", "import_unreachable"):
                from .hub import validation_error  # noqa: PLC0415

                raise validation_error(
                    "import_needs_screenshot",
                    f"{err.reason} You can add a screenshot of the page instead.",
                ) from err
            raise self._err(err) from err
        product.url = strip_tracking(product.url or url)
        if product.empty() or not product.name:
            read = await self._ai(
                "Laundry Hub product page",
                "Read this product page's text and fill in the product details. "
                "Copy what the page says; leave a field empty (price 0) if it isn't "
                "there.\n\nPAGE TEXT:\n" + product.text,
                self.product_structure(),
            )
            if read is None:
                from .hub import validation_error  # noqa: PLC0415

                raise validation_error(
                    "import_nothing",
                    "Couldn't find product details on that page — add them by hand, "
                    "or add a screenshot.",
                )
            self._fill(product, read)
            product.method = "ai_text"
        if not product.care and product.text:
            product.care = care_from(product.text)
        if size and not product.size and size in product.sizes:
            product.size = size
        return product

    @staticmethod
    def _fill(product: ProductData, read: dict[str, Any]) -> None:
        product.name = product.name or _text(read.get("name"), 100)
        product.brand = product.brand or _text(read.get("brand"), 60)
        product.color = product.color or _text(read.get("color"), 40)
        product.material = product.material or _text(read.get("material"), 120)
        product.care = product.care or _text(read.get("care"), 300)
        sizes = [
            s.strip() for s in str(read.get("sizes") or "").split(",") if s.strip()
        ]
        product.sizes = product.sizes or sizes[:30]
        price = read.get("price")
        if product.price is None and isinstance(price, (int, float)) and price > 0:
            product.price = round(float(price), 2)
        currency = _text(read.get("currency"), 3)
        product.currency = product.currency or (currency.upper() if currency else None)

    @staticmethod
    def _err(err: ImportFailed) -> Exception:
        from .hub import validation_error  # noqa: PLC0415

        return validation_error(err.key, err.reason)

    async def async_read_screenshot(self, raw: bytes, url: str | None) -> ProductData:
        """The last resort: a screenshot of the product page, read by AI."""
        from .hub import validation_error  # noqa: PLC0415

        if not self.hub.wardrobe.ai_entity:
            raise validation_error(
                "ai_not_configured", "Choose an AI Task entity to read screenshots"
            )
        async with self.hub.scans.temporary(raw) as attachment:
            read = await self._ai(
                "Laundry Hub product screenshot",
                "This is a screenshot of a clothing product page. Fill in the "
                "product details shown; leave a field empty (price 0) if it isn't.",
                self.product_structure(),
                [attachment],
            )
        if read is None:
            raise validation_error("import_nothing", "Couldn't read that screenshot")
        product = ProductData(
            url=strip_tracking(url) if url else None, method="ai_screenshot"
        )
        self._fill(product, read)
        return product

    async def _styling(self, product: ProductData) -> tuple[str | None, list[str]]:
        """How the model photos wear it (images only, ≤ 6, discarded after)."""
        if not self.hub.wardrobe.ai_entity or not product.gallery:
            return None, []
        raws: list[bytes] = []
        for url in product.gallery:
            if len(raws) >= MAX_GALLERY:
                break
            try:
                raws.append(await fetch_image(self.hub.hass, url))
            except ImportFailed as err:
                _LOGGER.debug("Skipped styling photo: %s", err.key)
        if not raws:
            return None, []
        from contextlib import AsyncExitStack  # noqa: PLC0415

        async with AsyncExitStack() as stack:
            attachments = []
            for raw in raws:
                try:
                    attachments.append(
                        await stack.enter_async_context(self.hub.scans.temporary(raw))
                    )
                except PhotoError:
                    continue
            if not attachments:
                return None, []
            read = await self._ai(
                "Laundry Hub styling",
                f"These are the store's photos of '{product.name or 'this item'}' "
                "being worn. Describe how it's styled: what it's paired with "
                "(garment types, not brands), the occasion or vibe, layering and the "
                "fit as worn.",
                self.styling_structure(),
                attachments,
            )
        if read is None:
            return None, []
        parts = [
            _text(read.get(k), 200)
            for k in ("styling_notes", "occasion", "fit_as_worn")
        ]
        notes = ". ".join(p.rstrip(".") for p in parts if p)[:400] or None
        styled = [
            " ".join(s.split()).lower()[:40]
            for s in str(read.get("styled_with") or "").split(",")
            if s.strip()
        ][:6]
        return notes, styled

    # --- preview -------------------------------------------------------------------

    async def async_preview(
        self,
        product: ProductData,
        *,
        owner: str | None,
        with_styling: bool = True,
    ) -> dict[str, Any]:
        """Download photos, add styling, related items and checks; store pending."""
        images: list[ProcessedImage] = []
        for image_url in product.images:
            if len(images) >= IMPORT_MAX_IMAGES:
                break
            try:
                raw = await fetch_image(self.hub.hass, image_url)
                images.append(
                    await self.hub.hass.async_add_executor_job(process_image, raw)
                )
            except (ImportFailed, PhotoError) as err:
                _LOGGER.debug("Skipped import image %s: %s", image_url, err)
        notes, styled = await self._styling(product) if with_styling else (None, [])
        proposal = self._proposal(product, owner)
        proposal.update(
            image_count=len(images),
            styling_notes=notes,
            styled_with=styled,
        )
        return self._store(images, proposal)

    def _proposal(self, product: ProductData, owner: str | None) -> dict[str, Any]:
        currency = product.currency or self.hub.hass.config.currency
        colors = tx.coerce_field("colors", tx.extract(product.color, "colors"))
        subtype = self._guess_subtype(product.name)
        proposal: dict[str, Any] = {
            "name": product.name,
            "brand": product.brand,
            "size": {"label": product.size, "system": "other"}
            if product.size
            else None,
            "purchase": {
                "store": product.store,
                "price": product.price,
                "currency": currency,
                "product_url": product.url,
                "source": "url",
            },
            "colors": colors,
            "material": tx.extract(product.material, "material"),
            "product_title": product.name,
            "care": product.care,
            "sizes": product.sizes,
            "size_needed": bool(product.sizes) and not product.size,
            "method": product.method,
            "method_label": METHOD_LABEL[product.method],
            "related_items": [
                self._related(r, owner) for r in product.related[:MAX_RELATED]
            ],
            "owner": owner,
        }
        proposal["duplicates"] = self.duplicates(owner, subtype, colors)
        return proposal

    def _store(
        self, images: list[ProcessedImage], proposal: dict[str, Any]
    ) -> dict[str, Any]:
        from homeassistant.util.ulid import ulid_now  # noqa: PLC0415

        from .wardrobe import PendingImport  # noqa: PLC0415

        wardrobe = self.hub.wardrobe
        wardrobe._prune_pending()
        token = ulid_now()
        wardrobe._pending[token] = PendingImport(images, proposal)
        return {"token": token, **proposal}

    # --- the wardrobe checks -------------------------------------------------------

    @staticmethod
    def _guess_subtype(name: Any) -> str | None:
        words = _words(name)
        for subtypes in tx.SUBTYPES.values():
            for sub in subtypes:
                if set(sub.replace("-", " ").split()) <= words:
                    return sub
        return None

    def _mine(self, owner: str | None) -> list[Garment]:
        return [
            g
            for g in self.hub.catalog.garments.values()
            if g.lifecycle == "active" and (owner is None or g.owner == owner)
        ]

    def owned_like(self, descriptor: str, owner: str | None) -> Garment | None:
        """An owned garment matching a descriptor ("wide-leg trousers") or item."""
        words = _words(descriptor)
        best: tuple[int, Garment] | None = None
        for g in self._mine(owner):
            desc = g.description or {}
            sub = str(desc.get("subtype") or "")
            sub_words = set(sub.replace("-", " ").split())
            if not sub_words or not sub_words <= words | _words(g.name):
                continue
            if not sub_words & words:
                continue
            score = len(words & (_words(g.name) | sub_words | _words(desc.get("fit"))))
            colors = {
                str(c.get("name"))
                for c in desc.get("colors") or []
                if isinstance(c, dict)
            }
            score += sum(1 for c in colors if c in words)
            if best is None or score > best[0]:
                best = (score, g)
        return best[1] if best else None

    def _related(self, item: dict[str, Any], owner: str | None) -> dict[str, Any]:
        owned = self.owned_like(str(item.get("name") or ""), owner)
        return {
            **item,
            "owned_like": {"id": owned.id, "name": owned.name} if owned else None,
        }

    def duplicates(
        self, owner: str | None, subtype: str | None, colors: Any
    ) -> dict[str, Any] | None:
        """Same kind and colour already owned ("You have 3 navy cardigans")."""
        if not subtype:
            return None
        color = next(
            (str(c.get("name")) for c in colors or [] if isinstance(c, dict)), None
        )
        same = []
        for g in self._mine(owner):
            desc = g.description or {}
            if desc.get("subtype") != subtype:
                continue
            names = {
                str(c.get("name"))
                for c in desc.get("colors") or []
                if isinstance(c, dict)
            }
            if color and color not in names:
                continue
            same.append(g)
        if not same:
            return None
        noun = subtype if len(same) == 1 or subtype.endswith("s") else f"{subtype}s"
        label = f"{color} {noun}" if color else noun
        return {
            "count": len(same),
            "text": f"You have {len(same)} {label}",
            "garment_ids": [g.id for g in same][:10],
        }

    def default_owner(
        self, caller_owner: str | None, is_admin: bool, text: str | None = None
    ) -> str | None:
        """The person adding, or the person the size line points to ("Kids")."""
        if not is_admin:
            return caller_owner
        match = _SIZE_LINE.search(text or "")
        if match:
            word = match.group(1).lower().replace("'", "")
            line = _LINE_ALIAS.get(word, word)
            counts: dict[str, int] = {}
            for card in self.hub.purchases.cards.values():
                owner = card.get("owner")
                found = _SIZE_LINE.search(
                    f"{card.get('name') or ''} {card.get('size') or ''}"
                )
                if owner and found:
                    w = found.group(1).lower()
                    if _LINE_ALIAS.get(w, w) == line:
                        counts[owner] = counts.get(owner, 0) + 1
            if counts:
                return max(counts, key=lambda o: counts[o])
        return caller_owner

    # --- apply, refresh ------------------------------------------------------------

    async def async_apply(
        self,
        token: str,
        *,
        garment: Garment | None,
        owner: str | None,
        edits: dict[str, Any] | None = None,
        images: list[int] | None = None,
        fields: list[str] | None = None,
    ) -> Garment:
        """Save a preview: onto a garment, or as a new untagged garment."""
        pending = self.hub.wardrobe._pending.get(token)
        if pending is None:
            from .hub import validation_error  # noqa: PLC0415

            raise validation_error(
                "import_expired", "That import has expired — import the link again"
            )
        proposal = pending.proposal
        self._edit(proposal, edits or {})
        if garment is None:
            garment = self.hub.quick_add_garment(
                owner or proposal.get("owner"),
                {"name": proposal.get("name")},
                bought=False,
            )
        extra = {
            k: proposal.get(k)
            for k in ("care", "styling_notes", "styled_with", "related_items")
        }
        await self.hub.wardrobe.async_apply_import(
            garment, token, fields=fields, images=images
        )
        every = fields is None
        chosen = set(fields or [])
        if (every or "care" in chosen) and extra["care"]:
            garment.care = str(extra["care"])[:300]
        if (every or "styling" in chosen) and extra["styling_notes"]:
            garment.styling_notes = extra["styling_notes"]
            garment.styled_with = list(extra["styled_with"] or [])
        if (every or "related_items" in chosen) and extra["related_items"]:
            garment.related_items = self._clean_related(extra["related_items"])
        self.hub.catalog.schedule_save()
        self.hub.notify_changed()
        return garment

    def _edit(self, proposal: dict[str, Any], edits: dict[str, Any]) -> None:
        """The editable preview: the user's values replace what was read."""
        if edits.get("name"):
            proposal["name"] = _text(edits["name"], 100)
        if "brand" in edits:
            proposal["brand"] = _text(edits["brand"], 60)
        if "size" in edits:
            label = _text(edits["size"], 30)
            proposal["size"] = {"label": label, "system": "other"} if label else None
        if "color" in edits:
            proposal["colors"] = tx.coerce_field(
                "colors", tx.extract(edits["color"], "colors")
            )
        if "material" in edits:
            proposal["material"] = tx.extract(edits["material"], "material")
        if "care" in edits:
            proposal["care"] = _text(edits["care"], 300)
        purchase = dict(proposal.get("purchase") or {})
        for key in ("price", "store"):
            if key in edits:
                purchase[key] = edits[key]
        proposal["purchase"] = purchase

    @staticmethod
    def _clean_related(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out = []
        for item in items[:MAX_RELATED]:
            url = item.get("url")
            out.append(
                {
                    "name": _text(item.get("name"), 100),
                    "url": strip_tracking(url) if isinstance(url, str) else None,
                    "image": item.get("image")
                    if isinstance(item.get("image"), str)
                    else None,
                    "price": item.get("price"),
                    "currency": item.get("currency"),
                    "kind": "pairs_with"
                    if item.get("kind") == "pairs_with"
                    else "similar",
                }
            )
        return out

    async def async_refresh(self, garment: Garment) -> dict[str, Any]:
        """Re-read the garment's link; fill empty fields only, never user edits."""
        from .hub import validation_error  # noqa: PLC0415

        url = (garment.purchase or {}).get("product_url")
        if not url:
            raise validation_error("no_link", f"{garment.name} has no product link")
        size = (garment.size or {}).get("label")
        product = await self.async_read_link(str(url), size=size)
        preview = await self.async_preview(
            product, owner=garment.owner, with_styling=not garment.styling_notes
        )
        return await self.async_fill_empty(garment, preview["token"])

    async def async_fill_empty(self, garment: Garment, token: str) -> dict[str, Any]:
        """Apply a preview without overwriting anything already set or edited."""
        pending = self.hub.wardrobe._pending.pop(token, None)
        if pending is None:
            return {"filled": []}
        p = pending.proposal
        filled: list[str] = []
        prov = garment.description_provenance

        def editable(key: str) -> bool:
            return prov.get(key) != "user"

        if not garment.brand and p.get("brand") and editable("brand"):
            garment.brand = _text(p["brand"], 60)
            prov["brand"] = "import"
            filled.append("brand")
        if not garment.size and p.get("size") and editable("size"):
            garment.size = self.hub.wardrobe.clean_size(p["size"])
            prov["size"] = "import"
            filled.append("size")
        desc = dict(garment.description or dict.fromkeys(tx.DESCRIPTION_FIELDS))
        for key in ("colors", "material"):
            if not desc.get(key) and p.get(key) and editable(key):
                desc[key] = p[key]
                prov[key] = "import"
                filled.append(key)
        garment.description = desc
        purchase = dict(garment.purchase or {})
        for key in ("store", "price", "currency"):
            if purchase.get(key) in (None, "") and (p.get("purchase") or {}).get(key):
                purchase[key] = p["purchase"][key]
                filled.append(f"purchase.{key}")
        if purchase:
            garment.purchase = self.hub.wardrobe.clean_purchase(
                purchase, source=purchase.get("source") or "url"
            )
        if not garment.care and p.get("care"):
            garment.care = str(p["care"])[:300]
            filled.append("care")
        if not garment.styling_notes and p.get("styling_notes"):
            garment.styling_notes = p["styling_notes"]
            garment.styled_with = list(p.get("styled_with") or [])
            filled.append("styling")
        if not garment.related_items and p.get("related_items"):
            garment.related_items = self._clean_related(p["related_items"])
            filled.append("related_items")
        if not garment.photos and pending.images:
            for image in pending.images[: self.hub.wardrobe.photo_limit()]:
                await self.hub.wardrobe._async_store(garment, image)
            filled.append("photos")
        self.hub.catalog.schedule_save()
        self.hub.notify_changed()
        return {"filled": filled, "method": p.get("method")}

    # --- purchase cards ------------------------------------------------------------

    async def async_from_card(
        self,
        card: dict[str, Any],
        owner: str | None,
        care_choice: str | dict[str, Any] = "accept",
        *,
        owner_chosen: bool = False,
        prepare: Callable[[Garment], None] | None = None,
    ) -> Garment:
        """New garment from a card: its details, plus the link's photos etc.

        ``owner_chosen`` (v0.3.16, the review's owner step): ``owner`` wins over
        the card's own owner, None included. ``prepare`` (v0.3.18) puts the
        review's values on the garment before the care suggestion runs, so
        care symbols and fabrics picked in the review steer it.
        """
        bins = self.hub.zones_of(SUBENTRY_WASH_BIN)
        dries = self.hub.zones_of(SUBENTRY_DRY_TYPE)
        garment = self.hub.enroll(
            uid=None,
            name=str(card.get("name") or "New garment")[:60],
            owner=owner if owner_chosen else (card.get("owner") or owner),
            wash_bin=bins[0].id if bins else None,
            dry_type=dries[0].id if dries else None,
        )
        await self.hub.purchases.async_match(str(card["id"]), garment, units=1)
        if owner_chosen:
            garment.owner = owner  # matching gives an unowned garment the card's owner
        url = card.get("product_url")
        if url:
            try:
                product = await self.async_read_link(str(url), size=card.get("size"))
                preview = await self.async_preview(product, owner=garment.owner)
                await self.async_fill_empty(garment, preview["token"])
            except Exception as err:
                _LOGGER.debug("Auto-import for card skipped: %s", err)
        if prepare is not None:
            prepare(garment)
        # v0.3.7: never block on a wash bin / dry type: suggest them.
        care = self.hub.care
        if isinstance(care_choice, dict):
            care.apply(
                garment,
                await care.async_suggest(care.facts(garment, card)),
                accept=False,
            )
            care.confirm(
                garment,
                wash_bin=care_choice.get("wash_bin"),
                dry_type=care_choice.get("dry_type"),
            )
        else:
            suggestion = await care.async_suggest(care.facts(garment, card))
            care.apply(garment, suggestion, accept=care_choice == "accept")
        return garment

    # --- photos first, and bulk drafts ---------------------------------------------

    async def async_read_photos(
        self, raws: list[bytes], *, owner: str | None
    ) -> dict[str, Any]:
        """Front / label / care-tag photos → a preview; the first photo is kept."""
        from .hub import validation_error  # noqa: PLC0415

        if not raws:
            raise validation_error("photo_invalid", "Add at least one photo")
        processed = [
            await self.hub.hass.async_add_executor_job(process_image, raw)
            for raw in raws[:MAX_PHOTOS]
        ]
        read: dict[str, Any] | None = None
        if self.hub.wardrobe.ai_entity:
            from contextlib import AsyncExitStack  # noqa: PLC0415

            async with AsyncExitStack() as stack:
                attachments = [
                    await stack.enter_async_context(self.hub.scans.temporary(raw))
                    for raw in raws[:MAX_PHOTOS]
                ]
                read = await self._ai(
                    "Laundry Hub photo add",
                    "These photos show one garment: its front and maybe its label or "
                    "care tag. Read the brand, size, material and care from the label; "
                    "say the colour and the type and kind of garment. Leave a field "
                    "empty if it isn't shown.",
                    self.photo_structure(),
                    attachments,
                )
        read = read or {}
        type_ = read.get("type") if read.get("type") in tx.TYPES else None
        subtype = tx.coerce_field("subtype", read.get("subtype"), type_=type_)
        colors = tx.coerce_field("colors", tx.extract(read.get("color"), "colors"))
        proposal: dict[str, Any] = {
            "name": _text(read.get("name"), 100) or "New garment",
            "brand": _text(read.get("brand"), 60),
            "size": {"label": _text(read.get("size"), 30), "system": "other"}
            if _text(read.get("size"), 30)
            else None,
            "purchase": None,
            "colors": colors,
            "material": tx.extract(read.get("material"), "material"),
            "care": _text(read.get("care"), 300),
            "type": type_,
            "subtype": subtype,
            "method": "ai_photo",
            "method_label": METHOD_LABEL["ai_photo"] if read else "From your photo",
            "sizes": [],
            "size_needed": False,
            "related_items": [],
            "owner": owner,
            "duplicates": self.duplicates(owner, subtype, colors),
            "image_count": 1,
        }
        # Only the first photo (the garment) is kept; label photos were read and gone.
        return self._store(processed[:1], proposal)

    async def async_bulk_drafts(
        self, raws: list[bytes], *, owner: str | None
    ) -> list[Garment]:
        """Up to 20 photos → draft garments (hidden until kept)."""
        drafts = []
        for raw in raws[:MAX_BULK]:
            preview = await self.async_read_photos([raw], owner=owner)
            garment = self.hub.quick_add_garment(
                owner, {"name": preview["name"]}, bought=False
            )
            garment.lifecycle = DRAFT
            await self.async_apply(preview["token"], garment=garment, owner=owner)
            pending_type = preview.get("type")
            if pending_type:
                desc = dict(garment.description or dict.fromkeys(tx.DESCRIPTION_FIELDS))
                desc["type"], desc["subtype"] = pending_type, preview.get("subtype")
                garment.description = desc
            # v0.3.5: what the app's review queue shows about the read.
            read = [
                k
                for k in ("brand", "size", "colors", "material", "care", "type")
                if preview.get(k)
            ]
            garment.extra["draft"] = {
                "created": garment.created.isoformat(),
                "read_by": "ai"
                if preview["method_label"] == METHOD_LABEL["ai_photo"]
                else "none",
                "fields_read": read,
            }
            drafts.append(garment)
        self.hub.catalog.schedule_save()
        self.hub.notify_changed()
        return drafts

    def drafts(self, owner: str | None) -> list[Garment]:
        """Draft garments (one person's, or all)."""
        return [
            g
            for g in self.hub.catalog.garments.values()
            if g.lifecycle == DRAFT and (owner is None or g.owner == owner)
        ]

    def draft_view(self, garment: Garment) -> dict[str, Any]:
        """The ``draft`` block for the review queue (what was read, duplicates)."""
        info = dict(garment.extra.get("draft") or {})
        desc = garment.description or {}
        dup = self.duplicates(garment.owner, desc.get("subtype"), desc.get("colors"))
        if dup:
            ids = [i for i in dup["garment_ids"] if i != garment.id]
            dup = {**dup, "garment_ids": ids, "count": len(ids)} if ids else None
            if dup:
                noun = str(desc.get("subtype") or "")
                color = next(
                    (
                        str(c.get("name"))
                        for c in desc.get("colors") or []
                        if isinstance(c, dict)
                    ),
                    None,
                )
                plural = noun if dup["count"] == 1 or noun.endswith("s") else f"{noun}s"
                dup["text"] = (
                    f"You have {dup['count']} {(color + ' ') if color else ''}{plural}"
                )
        return {
            "created": info.get("created") or garment.created.isoformat(),
            "read_by": info.get("read_by", "none"),
            "fields_read": list(info.get("fields_read") or []),
            "duplicates": dup,
        }

    def edit_draft(
        self, garment: Garment, edits: dict[str, Any], *, may_set_owner: bool
    ) -> Garment:
        """Edit a draft in the review queue (before or while keeping it)."""
        from .hub import validation_error  # noqa: PLC0415

        if edits.get("name"):
            garment.name = str(_text(edits["name"], 100))
        if "brand" in edits:
            garment.brand = _text(edits["brand"], 60)
            garment.description_provenance["brand"] = "user"
        if "size" in edits:
            label = _text(edits["size"], 30)
            garment.size = self.hub.wardrobe.clean_size(
                {"label": label, "system": "other"} if label else None
            )
            garment.description_provenance["size"] = "user"
        if "care" in edits:
            garment.care = _text(edits["care"], 300)
        desc = dict(garment.description or dict.fromkeys(tx.DESCRIPTION_FIELDS))
        if "color" in edits:
            desc["colors"] = tx.coerce_field(
                "colors", tx.extract(edits["color"], "colors")
            )
            garment.description_provenance["colors"] = "user"
        if "material" in edits:
            desc["material"] = tx.extract(edits["material"], "material")
            garment.description_provenance["material"] = "user"
        if "type" in edits:
            desc["type"] = edits["type"] if edits["type"] in tx.TYPES else None
            garment.description_provenance["type"] = "user"
        if "subtype" in edits:
            desc["subtype"] = tx.coerce_field(
                "subtype", edits["subtype"], type_=desc.get("type")
            )
            garment.description_provenance["subtype"] = "user"
        garment.description = desc
        for key in ("wash_bin", "dry_type"):
            if edits.get(key):
                garment_zone = self.hub.resolve_zone(
                    str(edits[key]),
                    SUBENTRY_WASH_BIN if key == "wash_bin" else SUBENTRY_DRY_TYPE,
                )
                setattr(garment, key, garment_zone.id)
        if "owner" in edits:
            if not may_set_owner:
                raise validation_error(
                    "owner_not_allowed", "You can only add garments for yourself"
                )
            owner = self.hub.validate_owner(edits["owner"]) if edits["owner"] else None
            if edits["owner"] and owner is None:
                raise validation_error("invalid_owner", "Choose a person")
            garment.owner = owner
        self.hub.catalog.schedule_save()
        self.hub.notify_changed()
        return garment

    async def async_keep(self, garment: Garment) -> Garment:
        """Keep a draft: it becomes a normal (untagged) garment."""
        garment.lifecycle = "active"
        garment.extra.pop("draft", None)
        self.hub.catalog.schedule_save()
        self.hub.notify_changed()
        return garment

    async def async_discard(self, garment: Garment) -> None:
        """Discard a draft and its photos."""
        await self.hub.async_remove(garment.id)
