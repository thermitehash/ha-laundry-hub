"""Throw-away photos for the AI to read (v0.3.2: clothing labels).

A scan is resized and stripped like any photo, written to the photo folder
under a ``scan-…`` name, offered to AI Task as
``media-source://laundry_hub/_scan/<name>`` and deleted as soon as the read is
done (or within ``SCAN_TTL`` if something goes wrong). Scans never become
garment photos and are never shown in the panel.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from homeassistant.util import dt as dt_util
from homeassistant.util.ulid import ulid_now

from .const import DOMAIN
from .photos import delete_photo, photo_dir, process_image, write_processed

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

SCAN_TTL = timedelta(minutes=10)
SCAN_FOLDER = "_scan"


class Scans:
    """Temporary scan files known to this hub."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize."""
        self.hass = hass
        self._live: dict[str, datetime] = {}

    def known(self, filename: str) -> bool:
        """A live scan (the media source only serves these)."""
        expires = self._live.get(filename)
        return expires is not None and dt_util.utcnow() < expires

    @asynccontextmanager
    async def temporary(self, raw: bytes) -> AsyncIterator[dict[str, str]]:
        """Yield an AI Task attachment for the photo; delete it afterwards."""
        processed = await self.hass.async_add_executor_job(process_image, raw)
        filename = f"scan-{ulid_now().lower()}.jpg"
        directory = photo_dir(self.hass)
        await self.hass.async_add_executor_job(
            write_processed, directory, filename, processed
        )
        self._live[filename] = dt_util.utcnow() + SCAN_TTL
        try:
            yield {
                "media_content_id": f"media-source://{DOMAIN}/{SCAN_FOLDER}/{filename}",
                "media_content_type": "image/jpeg",
            }
        finally:
            self._live.pop(filename, None)
            await self.hass.async_add_executor_job(delete_photo, directory, filename)

    async def async_cleanup(self) -> None:
        """Delete scans left behind by a crash (any scan-* file)."""
        directory = photo_dir(self.hass)

        def sweep() -> None:
            if not directory.is_dir():
                return
            for path in directory.glob("scan-*.jpg"):
                if path.name not in self._live:
                    delete_photo(directory, path.name)

        await self.hass.async_add_executor_job(sweep)
