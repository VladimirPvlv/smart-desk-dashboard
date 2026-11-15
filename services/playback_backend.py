"""Async HTTP remote-control client targeting ``laptop_music_server.py`` on the Windows laptop.

Designed so the Raspberry Pi NEVER blocks or freezes if the laptop is offline, asleep,
or unreachable:
* No background polling of the laptop server.
* Fast 1.0s connect timeout on button presses (``/playpause``, ``/next``).
* Local playback state & progress timer run independently on the Pi.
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
    """Non-blocking HTTP client that sends media commands to the Windows laptop."""

    def __init__(self, base_url: str | None = None) -> None:
        self._base_url = (base_url or resolve_laptop_base_url()).rstrip("/")
        self._timeout = httpx.Timeout(2.0, connect=1.0)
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
        """Toggle local playback state immediately and send ``POST /playpause`` to laptop."""
        self._sync_clock()
        self._paused = is_currently_playing
        self._loaded = True
        self._last_ts = time.monotonic()
        await self._send_command(
            "/playpause", params={"playing": "1" if is_currently_playing else "0"}
        )
        return not self._paused

    async def next_track(self) -> None:
        """Reset local timer immediately and send ``POST /next`` to laptop."""
        self._loaded = True
        self._paused = False
        self._position_sec = 0.0
        self._last_ts = time.monotonic()
        await self._send_command("/next")

    def get_status(self) -> PlayerStatus:
        """Return local playback clock status (zero network I/O)."""
        self._sync_clock()
        return PlayerStatus(
            paused=self._paused,
            position_sec=self._position_sec,
            duration_sec=0.0,
            idle=not self._loaded,
        )

    async def _send_command(
        self,
        path: str,
        params: dict[str, str] | None = None,
    ) -> dict | None:
        if self._client is None:
            await self.start()
        assert self._client is not None
        try:
            resp = await self._client.post(path, params=params)
            resp.raise_for_status()
            return resp.json() if resp.content else {}
        except Exception as exc:
            log.warning("Laptop music server (%s%s) unreachable: %s", self._base_url, path, exc)
            return None

    def _sync_clock(self) -> None:
        now = time.monotonic()
        if self._loaded and not self._paused:
            self._position_sec += max(0.0, now - self._last_ts)
        self._last_ts = now
