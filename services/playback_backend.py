"""Async HTTP remote-control backend targeting ``laptop_music_server.py`` on the Windows laptop.

Instead of playing audio locally on the Raspberry Pi via ``mpv``, the Pi sends
non-blocking HTTP requests (``/playpause``, ``/next``, ``/status``) to the laptop
server over the local network using ``httpx.AsyncClient``.
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

log = logging.getLogger(__name__)

CREDENTIALS_DIR = Path(__file__).resolve().parent.parent / "credentials"
DEFAULT_LAPTOP_URL = "http://127.0.0.1:8080"


def resolve_laptop_base_url(credentials_dir: Path = CREDENTIALS_DIR) -> str:
    """Resolve ``http://<LAPTOP_IP>:8080`` from env or ``credentials/laptop_ip.txt``."""
    env_url = os.environ.get("LAPTOP_MUSIC_URL", "").strip()
    if env_url:
        return env_url.rstrip("/")

    ip_file = credentials_dir / "laptop_ip.txt"
    if ip_file.exists():
        raw = ip_file.read_text(encoding="utf-8").strip()
        if raw:
            if raw.startswith(("http://", "https://")):
                return raw.rstrip("/")
            if ":" in raw:
                return f"http://{raw}"
            return f"http://{raw}:8080"

    return DEFAULT_LAPTOP_URL


@dataclass
class PlayerStatus:
    paused: bool
    position_sec: float
    duration_sec: float
    idle: bool


class LaptopRemoteBackend:
    """Async HTTP client that sends media commands to the Windows laptop."""

    def __init__(self, base_url: str | None = None, timeout_sec: float = 2.5) -> None:
        self._base_url = (base_url or resolve_laptop_base_url()).rstrip("/")
        self._timeout = timeout_sec
        self._client: httpx.AsyncClient | None = None
        self._paused: bool = True
        self._loaded: bool = False
        self._position_sec: float = 0.0
        self._last_ts: float = time.monotonic()

    @property
    def base_url(self) -> str:
        return self._base_url

    async def start(self) -> None:
        self._last_ts = time.monotonic()
        if self._client is None:
            self._client = httpx.AsyncClient(base_url=self._base_url, timeout=self._timeout)

    async def stop(self) -> None:
        self._loaded = False
        self._paused = True
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def play_pause(self, is_currently_playing: bool = False) -> bool:
        """Send ``POST /playpause`` to the laptop and return the new ``is_playing`` state."""
        self._sync_clock()
        data = await self._request(
            "/playpause", params={"playing": "1" if is_currently_playing else "0"}
        )
        if data is not None and "is_playing" in data:
            self._paused = not bool(data["is_playing"])
        else:
            self._paused = is_currently_playing
        self._loaded = True
        self._last_ts = time.monotonic()
        return not self._paused

    async def next_track(self) -> None:
        """Send ``POST /next`` to the laptop and reset the track timer."""
        await self._request("/next")
        self._loaded = True
        self._paused = False
        self._position_sec = 0.0
        self._last_ts = time.monotonic()

    async def get_status(self) -> PlayerStatus:
        """Poll ``GET /status`` if reachable, falling back to local clock tracking."""
        self._sync_clock()
        data = await self._request("/status", method="GET", quiet=True)
        if data is not None and "is_playing" in data:
            self._paused = not bool(data["is_playing"])
        return PlayerStatus(
            paused=self._paused,
            position_sec=self._position_sec,
            duration_sec=0.0,
            idle=not self._loaded,
        )

    async def _request(
        self,
        path: str,
        method: str = "POST",
        params: dict[str, str] | None = None,
        quiet: bool = False,
    ) -> dict | None:
        if self._client is None:
            await self.start()
        assert self._client is not None
        try:
            resp = await self._client.request(method, path, params=params)
            resp.raise_for_status()
            return resp.json() if resp.content else {}
        except Exception as exc:
            if not quiet:
                log.warning("Laptop music server (%s%s) unreachable: %s", self._base_url, path, exc)
            return None

    def _sync_clock(self) -> None:
        now = time.monotonic()
        if self._loaded and not self._paused:
            self._position_sec += max(0.0, now - self._last_ts)
        self._last_ts = now
