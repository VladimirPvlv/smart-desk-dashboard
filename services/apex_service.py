"""Apex Legends map-rotation service (Mozambique.here API).

Two cooperating coroutines run under one ``run()``:
* a poller that hits the API every 30 minutes (and again as soon as a rotation ends);
* a 1 s ticker that counts ``remaining_sec`` down locally, so the UI timer stays smooth
  without any network traffic.
"""

from __future__ import annotations

import asyncio
import logging
import math
import time
from pathlib import Path
from typing import Any

import httpx

from state.app_state import TOPIC_APEX, AppState
from state.models import ApexMap

log = logging.getLogger(__name__)

# httpx logs full request URLs at INFO, which would leak the API key into the logs.
logging.getLogger("httpx").setLevel(logging.WARNING)

CREDENTIALS_DIR = Path(__file__).resolve().parent.parent / "credentials"
API_URL = "https://api.mozambiquehe.re/maprotation"
POLL_INTERVAL_SEC = 30 * 60
EXPIRED_RETRY_SEC = 10  # rotation ended but the API still shows the old one
MAX_ERROR_BACKOFF_SEC = 15 * 60


class ApexService:
    def __init__(
        self,
        app_state: AppState,
        credentials_dir: Path = CREDENTIALS_DIR,
        poll_interval_sec: float = POLL_INTERVAL_SEC,
    ) -> None:
        self._state = app_state
        self._key_file = credentials_dir / "apex_api_key.txt"
        self._poll_interval = poll_interval_sec
        self._end_monotonic: float | None = None  # when the current rotation ends
        self._expired = asyncio.Event()  # set by the ticker when the timer hits 0

    async def run(self) -> None:
        """Start with ``page.run_task(service.run)``; cancel to stop."""
        log.info("Apex Legends service started.")
        api_key = await asyncio.to_thread(self._read_key)
        if not api_key:
            log.warning("Apex Legends skipped: missing %s", self._key_file)
            self._set_status("setup_required", f"Add your API key to {self._key_file.name}")
            return
        async with httpx.AsyncClient(timeout=10.0) as client:
            async with asyncio.TaskGroup() as group:
                group.create_task(self._poll_loop(client, api_key))
                group.create_task(self._tick_loop())

    # ------------------------------------------------------------------ #

    async def _poll_loop(self, client: httpx.AsyncClient, api_key: str) -> None:
        error_delay = 60.0
        while True:
            self._expired.clear()
            try:
                await self._fetch(client, api_key)
                error_delay = 60.0
                if (self._state.apex.remaining_sec or 0) <= 0:
                    delay = EXPIRED_RETRY_SEC  # stale answer: ask again shortly
                else:
                    delay = self._poll_interval
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("Apex fetch failed: %s", _describe(exc))
                self._set_status("error", _describe(exc), keep_data=True)
                delay = error_delay
                error_delay = min(error_delay * 2, MAX_ERROR_BACKOFF_SEC)
            # Sleep until the next poll, but wake immediately when a rotation ends.
            try:
                await asyncio.wait_for(self._expired.wait(), timeout=delay)
            except TimeoutError:
                pass

    async def _tick_loop(self) -> None:
        while True:
            await asyncio.sleep(1.0)
            if self._end_monotonic is None:
                continue
            remaining = max(0, math.ceil(self._end_monotonic - time.monotonic()))
            apex = self._state.apex
            if remaining == apex.remaining_sec:
                continue
            apex.remaining_sec = remaining
            self._state.notify(TOPIC_APEX)
            if remaining == 0:
                self._end_monotonic = None
                self._expired.set()

    async def _fetch(self, client: httpx.AsyncClient, api_key: str) -> None:
        response = await client.get(API_URL, params={"auth": api_key, "version": 2})
        response.raise_for_status()
        data = response.json()
        if "Error" in data:  # the API reports some failures with HTTP 200
            raise RuntimeError(str(data["Error"]))
        battle_royale = data["battle_royale"]
        current, upcoming = battle_royale["current"], battle_royale["next"]

        remaining = _remaining_seconds(current)
        apex = self._state.apex
        apex.current_map = ApexMap(
            name=current.get("map") or "Unknown",
            image_url=current.get("asset"),
        )
        apex.next_map = ApexMap(name=upcoming.get("map") or "Unknown", image_url=upcoming.get("asset"))
        apex.remaining_sec = remaining
        apex.status = "ok"
        apex.error = None
        self._end_monotonic = time.monotonic() + remaining if remaining > 0 else None
        log.info(
            "Apex map rotation updated: %s (%ds left) -> %s",
            apex.current_map.name,
            remaining,
            apex.next_map.name,
        )
        self._state.notify(TOPIC_APEX)

    # ------------------------------------------------------------------ #

    def _read_key(self) -> str | None:
        try:
            return self._key_file.read_text(encoding="utf-8").strip() or None
        except FileNotFoundError:
            return None

    def _set_status(self, status: str, error: str | None, keep_data: bool = False) -> None:
        apex = self._state.apex
        if not keep_data:
            apex.current_map = ApexMap(name="Setup Required" if status == "setup_required" else "—")
            apex.next_map = ApexMap()
            apex.remaining_sec = 0
        apex.status = status
        apex.error = error
        self._state.notify(TOPIC_APEX)


def _remaining_seconds(entry: dict[str, Any]) -> int:
    """Seconds left in a rotation entry (prefers ``remainingSecs``, falls back to ``end``)."""
    try:
        return max(0, int(entry["remainingSecs"]))
    except (KeyError, TypeError, ValueError):
        pass
    try:
        return max(0, int(entry["end"]) - int(time.time()))
    except (KeyError, TypeError, ValueError):
        return 0


def _describe(exc: Exception) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        if code in (401, 403):
            return "Invalid API key"
        if code == 429:
            return "Rate limited"
        return f"HTTP {code}"
    if isinstance(exc, httpx.TransportError):
        return "Network unreachable"
    return f"{type(exc).__name__}: {exc}"[:80]
