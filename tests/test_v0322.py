"""v0.3.22: link import reads the whole page, skips placeholder photos, spots bot checks.

Blauer (Magento) pages are ~3 MB with the product JSON-LD near the end. The
importer read only the first network chunk of every response, so it never saw
it. Their og:image / JSON-LD image is a stock "no image" picture; the real
photos are in Magento's gallery script. Some answers are a JavaScript bot
check ("Client Challenge") with status 200, whose text went to the AI.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

from aiohttp import web
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.laundry_hub import importer
from custom_components.laundry_hub.const import IMPORT_MAX_HTML
from custom_components.laundry_hub.importer import (
    ImportFailed,
    _read_capped,
    is_bot_challenge,
    parse_product,
)

FIXTURES = Path(__file__).parent / "fixtures" / "import"
PAGE = "https://shop.example.com/covert-tactical-pant-8666c.html"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text()


class _Trickle:
    """A stream that hands out at most ``step`` bytes per read, like a socket."""

    def __init__(self, body: bytes, step: int) -> None:
        self.body, self.step, self.reads = body, step, 0

    async def read(self, n: int) -> bytes:
        self.reads += 1
        chunk = self.body[: min(n, self.step)]
        self.body = self.body[len(chunk) :]
        return chunk


async def test_read_capped_keeps_reading_until_the_end() -> None:
    stream = _Trickle(b"x" * 10_000, step=1_000)
    assert await _read_capped(stream, 50_000) == b"x" * 10_000
    assert stream.reads == 11  # ten chunks, then end of body


async def test_read_capped_stops_at_the_cap() -> None:
    stream = _Trickle(b"x" * 10_000, step=3_000)
    assert len(await _read_capped(stream, 4_000)) == 4_000


def test_cap_fits_large_store_pages() -> None:
    assert IMPORT_MAX_HTML >= 6 * 1024 * 1024  # Blauer's page is 2.9 MB


def test_placeholder_photo_replaced_by_magento_gallery() -> None:
    data = parse_product(fixture("magento_placeholder.html"), PAGE)
    assert data.name == "Covert Tactical Pant"
    assert (data.price, data.currency) == (69.99, "USD")
    assert data.images == [  # main photo first, "full" over "img", no videos
        "https://shop.example.com/media/f/front.jpg",
        "https://shop.example.com/media/f/back.jpg",
        "https://shop.example.com/media/m/detail.jpg",
    ]
    assert not any("no-image" in g for g in data.gallery)


def test_real_photos_win_over_magento_gallery() -> None:
    html = fixture("magento_placeholder.html").replace(
        "media/catalog/product/placeholder/default/no-image-base.jpg",
        "media/real/front.jpg",
        1,
    )
    data = parse_product(html, PAGE)
    assert data.images[0] == "https://shop.example.com/media/real/front.jpg"
    assert "https://shop.example.com/media/f/front.jpg" not in data.images


def test_only_placeholder_and_no_gallery_means_no_photos() -> None:
    html = (
        '<meta property="og:title" content="Pant"/>'
        '<meta property="og:image" content="https://s.example.com/img/no_image.png"/>'
    )
    data = parse_product(html, PAGE)
    assert data.name == "Pant" and data.images == []


@pytest.mark.pinned_session
async def test_large_page_over_real_socket(
    hass: HomeAssistant, socket_enabled: None
) -> None:
    """A real aiohttp fetch of a 3 MB page finds JSON-LD near the end."""
    page = fixture("magento_placeholder.html")
    head, tail = page.split("<h1>", 1)
    body = (head + "<!--" + "x" * (3 * 1024 * 1024) + "-->" + "<h1>" + tail).encode()

    async def handler(request: web.Request) -> web.StreamResponse:
        resp = web.StreamResponse(headers={"Content-Type": "text/html"})
        await resp.prepare(request)
        for i in range(0, len(body), 65_536):
            await resp.write(body[i : i + 65_536])
        await resp.write_eof()
        return resp

    app = web.Application()
    app.router.add_get("/p.html", handler)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]  # type: ignore[union-attr]  # noqa: SLF001
    try:
        with (
            patch.object(importer, "_resolve", AsyncMock(return_value=["127.0.0.1"])),
            patch.object(importer, "_ip_allowed", lambda _a: True),
        ):
            data: Any = await importer.fetch_product(
                hass, f"http://shop.invalid:{port}/p.html"
            )
    finally:
        await runner.cleanup()
    assert data.price == 69.99  # only in the JSON-LD after the 3 MB filler
    assert data.images[0].endswith("/media/f/front.jpg")


def test_bot_challenge_detected() -> None:
    assert is_bot_challenge(fixture("bot_challenge.html"))
    assert is_bot_challenge("<html><title>Just a moment...</title></html>")
    assert not is_bot_challenge(fixture("magento_placeholder.html"))
    assert not is_bot_challenge(fixture("jsonld.html"))
    # A product page that names a challenge path still imports.
    assert not is_bot_challenge(
        '<script src="/cdn-cgi/challenge-platform/x.js"></script>'
        '<script type="application/ld+json">{"@type":"Product","name":"Tee"}</script>'
    )


async def test_bot_challenge_is_blocked_not_read_by_ai(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(
        PAGE,
        text=fixture("bot_challenge.html"),
        headers={"content-type": "text/html; charset=utf-8"},
    )
    with (
        patch.object(importer, "_resolve", AsyncMock(return_value=["93.184.216.34"])),
        pytest.raises(ImportFailed) as err,
    ):
        await importer.fetch_product(hass, PAGE, allow_text=True)
    assert err.value.key == "import_blocked"  # Smart Add offers a screenshot
