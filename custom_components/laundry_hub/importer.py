"""Import garment details from a product page URL.

Fetches the page with HA's shared aiohttp session and extracts details from
JSON-LD ``Product`` data, then Open Graph / product meta tags, then Twitter
cards. Every host (page, redirect targets, images) passes an SSRF guard: after
DNS resolution, private, loopback, link-local, multicast, reserved and
unspecified addresses are refused, as are ``localhost`` and ``.local`` names.

DNS rebinding: each request is pinned to the addresses that passed the guard.
The request runs on a one-off connector whose resolver only knows that host
and those addresses, so aiohttp never resolves the name a second time. The
URL keeps its hostname, so the Host header, SNI and certificate check are
unchanged. Every redirect hop is checked and pinned again.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from html import unescape as html_unescape
from html.parser import HTMLParser
import ipaddress
import json
import logging
import re
import socket
from typing import Any
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

import aiohttp
from aiohttp.abc import AbstractResolver, ResolveResult
from homeassistant.core import HomeAssistant
from homeassistant.util.ssl import client_context

from .const import (
    IMPORT_MAX_HTML,
    IMPORT_MAX_IMAGES,
    IMPORT_MAX_REDIRECTS,
    IMPORT_TIMEOUT,
    IMPORT_USER_AGENT,
    PHOTO_UPLOAD_MAX_BYTES,
)

_LOGGER = logging.getLogger(__name__)

BLOCKED = "This store blocks automatic imports — add photos with your camera instead."
TIMEOUT = "That page took too long to answer — try again, or add details by hand."
NOTHING = "Couldn't find product details on that page — add them by hand instead."
NOT_ALLOWED = "That address can't be imported (only public http or https pages)."
UNREACHABLE = "Couldn't reach that page — check the link and try again."


class ImportFailed(Exception):
    """A friendly, user-facing import failure."""

    def __init__(self, reason: str, key: str = "import_failed") -> None:
        """Initialize."""
        super().__init__(reason)
        self.reason = reason
        self.key = key


@dataclass(slots=True)
class ProductData:
    """What a page tells us about a product (all optional)."""

    name: str | None = None
    brand: str | None = None
    price: float | None = None
    currency: str | None = None
    color: str | None = None
    material: str | None = None
    size: str | None = None
    store: str | None = None
    url: str | None = None
    images: list[str] = field(default_factory=list)
    # v0.3.4: more from the page.
    sizes: list[str] = field(default_factory=list)  # sizes the page offers
    care: str | None = None
    description: str | None = None
    related: list[dict[str, Any]] = field(default_factory=list)  # ≤ 8
    gallery: list[str] = field(default_factory=list)  # model/lifestyle photos
    text: str = ""  # visible page text (size-capped), for the AI fallback
    method: str = "store_data"  # store_data | ai_text | ai_screenshot

    def empty(self) -> bool:
        """True when nothing useful was found."""
        return not (self.name or self.images or self.price is not None or self.brand)


# --- tracking parameters (v0.3.4) ------------------------------------------------

TRACKING = re.compile(
    r"^(utm_[a-z_]+|fbclid|gclid|gclsrc|dclid|msclkid|mc_cid|mc_eid|_ga|_gl|igshid|"
    r"yclid|twclid|ttclid|srsltid|ref|ref_src|spm|campaign_id|ad_id|cmpid|irclickid)$",
    re.I,
)
TEXT_LIMIT = 12_000  # characters of visible page text for the AI
MAX_RELATED = 8
MAX_GALLERY = 6


def strip_tracking(url: str) -> str:
    """Drop utm_* and similar tracking parameters (keeps ?variant= and the rest)."""
    parts = urlsplit(url.strip())
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if not TRACKING.match(k)]  # fmt: skip
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


# --- SSRF guard ---------------------------------------------------------------


def _ip_allowed(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or not ip.is_global
    )


async def _resolve(hass: HomeAssistant, host: str, port: int) -> list[str]:
    """Resolve a host to IP strings (patched in tests: no live DNS)."""
    infos = await hass.loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [str(info[4][0]) for info in infos]


async def resolve_checked(hass: HomeAssistant, url: str) -> tuple[str, list[str]]:
    """Check a URL; return (host, addresses that passed) or raise ImportFailed."""
    try:
        parts = urlsplit(url.strip())
    except ValueError as err:
        raise ImportFailed(NOT_ALLOWED, "import_not_allowed") from err
    host = (parts.hostname or "").rstrip(".").lower()
    if parts.scheme not in ("http", "https") or not host:
        raise ImportFailed(NOT_ALLOWED, "import_not_allowed")
    if host == "localhost" or host.endswith((".local", ".localhost", ".internal")):
        raise ImportFailed(NOT_ALLOWED, "import_not_allowed")
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError as err:
        raise ImportFailed(NOT_ALLOWED, "import_not_allowed") from err
    try:
        ipaddress.ip_address(host)
    except ValueError:
        try:
            addresses = await _resolve(hass, host, port)
        except (OSError, UnicodeError) as err:
            raise ImportFailed(UNREACHABLE, "import_unreachable") from err
    else:
        addresses = [host]
    if not addresses or not all(_ip_allowed(a) for a in addresses):
        raise ImportFailed(NOT_ALLOWED, "import_not_allowed")
    return host, list(dict.fromkeys(addresses))


async def check_url(hass: HomeAssistant, url: str) -> str:
    """Return the URL if it is a public http(s) URL, else raise ImportFailed."""
    await resolve_checked(hass, url)
    return url.strip()


class PinnedResolver(AbstractResolver):
    """Resolver that only answers for one host, with pre-checked addresses."""

    def __init__(self, host: str, addresses: list[str]) -> None:
        """Initialize."""
        self.host = host
        self.addresses = addresses

    async def resolve(
        self, host: str, port: int = 0, family: socket.AddressFamily = socket.AF_INET
    ) -> list[ResolveResult]:
        """Return the pinned addresses; any other host is refused."""
        if host.rstrip(".").lower() != self.host:
            raise OSError(f"{host} is not the checked host")
        results: list[ResolveResult] = []
        for address in self.addresses:
            ip = ipaddress.ip_address(address.split("%", 1)[0])
            results.append(
                {
                    "hostname": host,
                    "host": str(ip),
                    "port": port,
                    "family": socket.AF_INET6 if ip.version == 6 else socket.AF_INET,
                    "proto": 0,
                    "flags": socket.AI_NUMERICHOST,
                }
            )
        return results

    async def close(self) -> None:
        """Nothing to release."""


def _open_session(hass: HomeAssistant, host: str, addresses: list[str]) -> Any:
    """A one-off session pinned to the checked addresses (patched in tests)."""
    connector = aiohttp.TCPConnector(
        resolver=PinnedResolver(host, addresses),
        ssl=client_context(),
        use_dns_cache=False,
        limit=2,
    )
    return aiohttp.ClientSession(connector=connector)


# --- fetching -----------------------------------------------------------------


async def _get(
    hass: HomeAssistant, url: str, *, accept: str, max_bytes: int
) -> tuple[str, str, bytes]:
    """GET with manual, re-checked and re-pinned redirects.

    Returns (final url, content type, body).
    """
    headers = {"User-Agent": IMPORT_USER_AGENT, "Accept": accept}
    current = url
    for _ in range(IMPORT_MAX_REDIRECTS + 1):
        host, addresses = await resolve_checked(hass, current)
        session = _open_session(hass, host, addresses)
        try:
            async with asyncio.timeout(IMPORT_TIMEOUT):
                async with session.get(
                    current, headers=headers, allow_redirects=False
                ) as resp:
                    if resp.status in (301, 302, 303, 307, 308):
                        location = resp.headers.get("Location")
                        if not location:
                            raise ImportFailed(UNREACHABLE, "import_unreachable")
                        current = urljoin(current, location)
                        continue
                    if resp.status in (401, 403, 429, 451):
                        raise ImportFailed(BLOCKED, "import_blocked")
                    if resp.status >= 400:
                        raise ImportFailed(UNREACHABLE, "import_unreachable")
                    content_type = resp.headers.get("Content-Type", "").lower()
                    body = await _read_capped(resp.content, max_bytes)
                    return current, content_type, body
        except TimeoutError as err:
            raise ImportFailed(TIMEOUT, "import_timeout") from err
        except aiohttp.ClientError as err:
            raise ImportFailed(UNREACHABLE, "import_unreachable") from err
        finally:
            await _close(session)
    raise ImportFailed(UNREACHABLE, "import_unreachable")


async def _read_capped(stream: Any, max_bytes: int) -> bytes:
    """Read the body up to ``max_bytes``.

    ``StreamReader.read(n)`` returns whatever has arrived so far (at most
    ``n``), not ``n`` bytes, so one call got only the first network chunk of
    a large page or photo. Keep reading until the cap or the end of the body.
    """
    chunks: list[bytes] = []
    total = 0
    while total < max_bytes:
        chunk = await stream.read(max_bytes - total)
        if not chunk:
            break
        chunks.append(chunk)
        total += len(chunk)
    return b"".join(chunks)


async def _close(session: Any) -> None:
    close = getattr(session, "close", None)
    if close is not None and not getattr(session, "_laundry_shared", False):
        await close()


async def fetch_image(hass: HomeAssistant, url: str) -> bytes:
    """Download one image (public host, image/* content type, size-capped)."""
    _, content_type, body = await _get(
        hass, url, accept="image/*", max_bytes=PHOTO_UPLOAD_MAX_BYTES
    )
    if not content_type.startswith("image/"):
        raise ImportFailed("Not an image", "import_not_image")
    return body


async def fetch_product(
    hass: HomeAssistant, url: str, *, allow_text: bool = False
) -> ProductData:
    """Fetch a product page and extract its details (no images downloaded)."""
    final_url, content_type, body = await _get(
        hass, url, accept="text/html,application/xhtml+xml", max_bytes=IMPORT_MAX_HTML
    )
    if content_type and "html" not in content_type and "xml" not in content_type:
        raise ImportFailed(NOTHING, "import_nothing")
    html = body.decode("utf-8", errors="replace")
    if is_bot_challenge(html):
        raise ImportFailed(BLOCKED, "import_blocked")
    data = parse_product(html, final_url)
    if data.empty() and not (allow_text and data.text):
        raise ImportFailed(NOTHING, "import_nothing")
    return data


# Bot-check pages ("verify you are human") that need JavaScript to pass. They
# answer 200, so without this their text went to the AI as if it were the page.
_CHALLENGE = re.compile(
    r"<title>\s*(Client Challenge|Just a moment\.\.\.|Attention Required!"
    r"|Pardon Our Interruption|Access Denied)\s*</title>"
    r"|/_fs-ch-|/cdn-cgi/challenge-platform/|_Incapsula_Resource"
    r"|captcha-delivery\.com",
    re.I,
)


def is_bot_challenge(html: str) -> bool:
    """True for a bot-check page (Fastly, Cloudflare, Imperva, DataDome...).

    Only the start of the page is checked, and only when it has no product
    JSON-LD, so a product page that mentions one of these words still imports.
    """
    head = html[:20_000]
    return bool(_CHALLENGE.search(head)) and '"Product"' not in html


# --- parsing ------------------------------------------------------------------


class _MetaParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, list[str]] = {}
        self.json_ld: list[str] = []
        self.magento: list[str] = []  # <script type="text/x-magento-init">
        self.title = ""
        self.canonical: str | None = None
        self._in_ld = False
        self._in_mage = False
        self._in_title = False
        self._buf: list[str] = []
        self._skip = 0  # inside <script>/<style>/<noscript>
        self.text: list[str] = []
        self.imgs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "meta":
            key = (
                a.get("property") or a.get("name") or a.get("itemprop") or ""
            ).lower()
            if key and a.get("content"):
                self.meta.setdefault(key, []).append(a["content"].strip())
        elif tag == "script" and a.get("type", "").lower() == "application/ld+json":
            self._in_ld, self._buf = True, []
        elif tag == "script" and a.get("type", "").lower() == "text/x-magento-init":
            self._in_mage, self._buf = True, []
        elif tag == "title":
            self._in_title = True
        elif tag == "link" and a.get("rel", "").lower() == "canonical":
            self.canonical = a.get("href") or None
        if tag in ("script", "style", "noscript", "svg") and not (
            self._in_ld or self._in_mage
        ):
            self._skip += 1
        elif tag == "img":
            src = a.get("src") or a.get("data-src") or ""
            if src and not src.startswith("data:"):
                self.imgs.append(src)

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._in_ld:
            self.json_ld.append("".join(self._buf))
            self._in_ld = False
        elif tag == "script" and self._in_mage:
            self.magento.append("".join(self._buf))
            self._in_mage = False
        elif tag == "title":
            self._in_title = False
        elif tag in ("script", "style", "noscript", "svg") and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if self._in_ld or self._in_mage:
            self._buf.append(data)
        elif self._in_title:
            self.title += data
        elif not self._skip and data.strip():
            self.text.append(" ".join(data.split()))


def _types(node: dict[str, Any]) -> list[str]:
    t = node.get("@type")
    return [str(x).lower() for x in (t if isinstance(t, list) else [t])]


def _walk(node: Any) -> list[dict[str, Any]]:
    """Every dict in a JSON-LD document (handles @graph and nesting)."""
    found: list[dict[str, Any]] = []
    stack = [node]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            found.append(item)
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    return found


def _text(value: Any) -> str | None:
    if isinstance(value, dict):
        value = value.get("name") or value.get("@value")
    if isinstance(value, list):
        value = next((v for v in value if isinstance(v, str | dict)), None)
        return _text(value)
    if isinstance(value, str | int | float) and str(value).strip():
        # JSON-LD inside <script> is raw text; stores often HTML-escape it.
        return html_unescape(str(value)).strip()
    return None


def _price(value: Any) -> float | None:
    try:
        return round(float(str(value).replace(",", "").strip()), 2)
    except (TypeError, ValueError):
        return None


def _images(value: Any) -> list[str]:
    items = value if isinstance(value, list) else [value]
    out: list[str] = []
    for item in items:
        url = (
            item.get("url") or item.get("contentUrl")
            if isinstance(item, dict)
            else item
        )
        if isinstance(url, str) and url.strip():
            out.append(url.strip())
    return out


def _related(node: dict[str, Any], page_url: str) -> list[dict[str, Any]]:
    """IsRelatedTo (pairs with) and isSimilarTo (similar) products."""
    out: list[dict[str, Any]] = []
    for key, kind in (("isRelatedTo", "pairs_with"), ("isSimilarTo", "similar")):
        value = node.get(key)
        for item in value if isinstance(value, list) else [value]:
            if not isinstance(item, dict):
                continue
            name = _text(item.get("name"))
            url = item.get("url") if isinstance(item.get("url"), str) else None
            if not name and not url:
                continue
            offers = item.get("offers")
            offer = offers[0] if isinstance(offers, list) and offers else offers
            images = _images(item.get("image"))
            out.append(
                {
                    "name": (name or "")[:100] or None,
                    "url": strip_tracking(urljoin(page_url, url)) if url else None,
                    "image": urljoin(page_url, images[0]) if images else None,
                    "price": _price(offer.get("price"))
                    if isinstance(offer, dict)
                    else None,
                    "currency": _text(offer.get("priceCurrency"))
                    if isinstance(offer, dict)
                    else None,
                    "kind": kind,
                }
            )
    return out


def _nested_ids(node: Any) -> set[int]:
    """Ids of the related/similar product nodes (not the page's own product)."""
    ids: set[int] = set()
    for item in _walk(node):
        for key in ("isRelatedTo", "isSimilarTo"):
            value = item.get(key)
            for sub in _walk(value) if value is not None else []:
                ids.add(id(sub))
    return ids


def _from_json_ld(blocks: list[str], data: ProductData, page_url: str = "") -> None:
    for block in blocks:
        try:
            doc = json.loads(block)
        except ValueError:
            continue
        nested = _nested_ids(doc)
        for node in _walk(doc):
            if id(node) in nested:
                continue
            if "product" not in _types(node) and "productgroup" not in _types(node):
                continue
            if not data.related:
                data.related = _related(node, page_url)[:MAX_RELATED]
            data.name = data.name or _text(node.get("name"))
            data.brand = data.brand or _text(node.get("brand"))
            data.color = data.color or _text(node.get("color"))
            data.material = data.material or _text(node.get("material"))
            data.size = data.size or _text(node.get("size"))
            data.images.extend(_images(node.get("image")))
            offers = node.get("offers")
            for offer in offers if isinstance(offers, list) else [offers]:
                if not isinstance(offer, dict):
                    continue
                price = offer.get("price", offer.get("lowPrice"))
                spec = offer.get("priceSpecification")
                if price is None and isinstance(spec, dict):
                    price = spec.get("price")
                if data.price is None and _price(price) is not None:
                    data.price = _price(price)
                    data.currency = data.currency or _text(offer.get("priceCurrency"))
            if data.name:
                return


# Stores (Magento, Shopify and others) fill og:image / JSON-LD with a stock
# "no image" picture when the real photos load later by script.
_PLACEHOLDER = re.compile(
    r"(/placeholder/|no[-_]?image|no[-_]selection|image[-_]coming[-_]soon)", re.I
)


def _magento_gallery(blocks: list[str]) -> list[str]:
    """Photos from Magento's product gallery script (main photo first)."""
    for block in blocks:
        if "mage/gallery/gallery" not in block:
            continue
        try:
            doc = json.loads(block)
        except ValueError:
            continue
        for node in _walk(doc):
            gallery = node.get("mage/gallery/gallery")
            if not isinstance(gallery, dict) or not isinstance(
                gallery.get("data"), list
            ):
                continue
            items = [i for i in gallery["data"] if isinstance(i, dict)]
            items.sort(key=lambda i: not i.get("isMain"))  # stable: main first
            out = []
            for item in items:
                if item.get("type", "image") != "image":
                    continue
                url = item.get("full") or item.get("img")
                if isinstance(url, str) and url.strip():
                    out.append(url.strip())
            if out:
                return out
    return []


def parse_product(html: str, page_url: str) -> ProductData:
    """Extract product details from HTML (JSON-LD, then OG, then Twitter)."""
    parser = _MetaParser()
    try:
        parser.feed(html)
        parser.close()
    except (ValueError, AssertionError):  # pragma: no cover - parser is lenient
        pass
    data = ProductData()
    _from_json_ld(parser.json_ld, data, page_url)
    meta = parser.meta

    def first(*keys: str) -> str | None:
        for key in keys:
            if meta.get(key):
                return meta[key][0]
        return None

    data.name = data.name or first("og:title", "twitter:title")
    if data.price is None:
        data.price = _price(first("product:price:amount", "og:price:amount"))
        data.currency = data.currency or first(
            "product:price:currency", "og:price:currency"
        )
    data.brand = data.brand or first("product:brand", "og:brand")
    data.color = data.color or first("product:color")
    data.images += meta.get("og:image", []) + meta.get("og:image:secure_url", [])
    data.images += meta.get("twitter:image", []) + meta.get("twitter:image:src", [])
    data.images = [i for i in data.images if not _PLACEHOLDER.search(i)]
    if not data.images:
        data.images = _magento_gallery(parser.magento)
    data.store = first("og:site_name") or urlsplit(page_url).hostname
    canonical = first("og:url") or parser.canonical
    data.url = urljoin(page_url, canonical) if canonical else page_url
    seen: list[str] = []
    for image in data.images:
        absolute = urljoin(page_url, image)
        if urlsplit(absolute).scheme in ("http", "https") and absolute not in seen:
            seen.append(absolute)
    data.images = seen[: IMPORT_MAX_IMAGES * 2]  # extras in case some fail
    # v0.3.4: model/lifestyle photos for styling, and the visible text.
    gallery: list[str] = []
    for image in parser.imgs:
        absolute = urljoin(page_url, image)
        if (
            urlsplit(absolute).scheme in ("http", "https")
            and absolute not in seen[:1]
            and absolute not in gallery
            and not re.search(
                r"(logo|icon|sprite|badge|pixel|placeholder)", absolute, re.I
            )
            and not _PLACEHOLDER.search(absolute)
        ):
            gallery.append(absolute)
    data.gallery = ([*seen[1:], *gallery])[: MAX_GALLERY * 2]
    data.text = " ".join(parser.text)[:TEXT_LIMIT]
    if data.name:
        data.name = " ".join(data.name.split())[:100]
    return data


# --- Shopify (v0.3.4) ----------------------------------------------------------------

_SHOPIFY_PATH = re.compile(r"^(.*?/products/[^/?#.]+)")
_TAGS = re.compile(r"<[^>]+>")
_CARE_LINE = re.compile(
    r"[^.]*\b(machine wash|hand wash|wash cold|tumble dry|dry clean|line dry|"
    r"do not bleach|lay flat)\b[^.]*\.?",
    re.I,
)


def shopify_base(url: str) -> str | None:
    """``https://shop/products/handle`` for a Shopify-style product URL, else None."""
    parts = urlsplit(url)
    match = _SHOPIFY_PATH.match(parts.path)
    if not match or parts.scheme not in ("http", "https"):
        return None
    return str(urlunsplit((parts.scheme, parts.netloc, match.group(1), "", "")))


def _plain(html: str | None) -> str:
    return " ".join(html_unescape(_TAGS.sub(" ", html or "")).split())


def care_from(text: str) -> str | None:
    """Care sentences ("Machine wash cold. Tumble dry low.") from product text."""
    found = [" ".join(m.group(0).split()) for m in _CARE_LINE.finditer(text or "")]
    joined: str = " ".join(dict.fromkeys(found))[:300]
    return joined or None


def parse_shopify(
    doc: dict[str, Any], url: str, *, size: str | None = None
) -> ProductData:
    """A Shopify product (``.js`` or ``.json``) → ProductData; picks the variant."""
    nested = doc.get("product")
    product: dict[str, Any] = nested if isinstance(nested, dict) else doc
    dot_json = isinstance(nested, dict)  # .json prices are strings in units
    variants = [v for v in product.get("variants") or [] if isinstance(v, dict)]
    options = product.get("options") or []
    size_index = None
    for i, opt in enumerate(options):
        name = opt.get("name") if isinstance(opt, dict) else opt
        if str(name or "").lower() in ("size", "sizes", "taille", "größe"):
            size_index = i
    sizes: list[str] = []
    if size_index is not None:
        for v in variants:
            label = v.get(f"option{size_index + 1}")
            if label and label not in sizes:
                sizes.append(str(label))
    wanted = dict(parse_qsl(urlsplit(url).query)).get("variant")
    chosen = next((v for v in variants if str(v.get("id")) == str(wanted)), None)
    if chosen is None and size and size_index is not None:
        chosen = next(
            (v for v in variants
             if str(v.get(f"option{size_index + 1}") or "").lower() == size.lower()),
            None,
        )  # fmt: skip
    base: dict[str, Any] = chosen or (variants[0] if variants else {})
    raw_price = base.get("price")
    price = _price(raw_price)
    if price is not None and not dot_json and isinstance(raw_price, int):
        price = round(price / 100, 2)  # .js prices are in cents
    images = []
    for image in product.get("images") or []:
        src = image.get("src") if isinstance(image, dict) else image
        if isinstance(src, str):
            images.append(urljoin(url, "https:" + src if src.startswith("//") else src))
    description = _plain(product.get("description") or product.get("body_html"))
    color = None
    for i, opt in enumerate(options):
        name = opt.get("name") if isinstance(opt, dict) else opt
        if str(name or "").lower() in ("color", "colour") and base:
            color = base.get(f"option{i + 1}")
    return ProductData(
        name=_text(product.get("title")),
        brand=_text(product.get("vendor")),
        price=price,
        color=_text(color),
        size=_text(base.get(f"option{size_index + 1}"))
        if chosen and size_index is not None
        else None,
        url=strip_tracking(url),
        images=images[: IMPORT_MAX_IMAGES * 2],
        sizes=sizes,
        care=care_from(description),
        description=description[:2000] or None,
        gallery=images[1 : 1 + MAX_GALLERY * 2],
        text=description[:TEXT_LIMIT],
        method="store_data",
    )


async def fetch_shopify(
    hass: HomeAssistant, url: str, *, size: str | None = None
) -> ProductData | None:
    """Try ``<product>.js`` then ``.json`` (Shopify stores); None if not Shopify."""
    base = shopify_base(url)
    if base is None:
        return None
    for suffix in (".js", ".json"):
        try:
            _final, content_type, body = await _get(
                hass,
                base + suffix,
                accept="application/json",
                max_bytes=IMPORT_MAX_HTML,
            )
        except ImportFailed:
            continue
        if "json" not in content_type and "javascript" not in content_type:
            continue
        try:
            doc = json.loads(body.decode("utf-8", errors="replace"))
        except ValueError:
            continue
        if not isinstance(doc, dict):
            continue
        data = parse_shopify(doc, url, size=size)
        if data.empty():
            continue
        data.store = urlsplit(url).hostname
        inner = doc.get("product")
        product = inner if isinstance(inner, dict) else doc
        data.related = await _shopify_related(hass, url, product.get("id"))
        return data
    return None


async def _shopify_related(
    hass: HomeAssistant, url: str, product_id: Any
) -> list[dict[str, Any]]:
    """The store's recommendations for this product ("Similar"), best effort."""
    if not product_id:
        return []
    parts = urlsplit(url)
    query = urlencode({"product_id": product_id, "limit": MAX_RELATED})
    rec = urlunsplit(
        (parts.scheme, parts.netloc, "/recommendations/products.json", query, "")
    )
    try:
        _final, _type, body = await _get(
            hass, rec, accept="application/json", max_bytes=512 * 1024
        )
        doc = json.loads(body.decode("utf-8", errors="replace"))
    except (ImportFailed, ValueError):
        return []
    out = []
    for item in (
        (doc.get("products") or [])[:MAX_RELATED] if isinstance(doc, dict) else []
    ):
        if not isinstance(item, dict):
            continue
        handle = item.get("handle")
        image = item.get("featured_image")
        price = _price(item.get("price"))
        out.append(
            {
                "name": _text(item.get("title")),
                "url": urlunsplit(
                    (parts.scheme, parts.netloc, f"/products/{handle}", "", "")
                )
                if handle
                else None,
                "image": (
                    "https:" + image
                    if isinstance(image, str) and image.startswith("//")
                    else image
                )
                if isinstance(image, str)
                else None,
                "price": round(price / 100, 2)
                if price is not None and isinstance(item.get("price"), int)
                else price,
                "currency": None,
                "kind": "similar",
            }
        )
    return out
