"""YouTube Music service (Remote Control + ytmusicapi Metadata).

* ``ytmusicapi`` (synchronous, wrapped in ``asyncio.to_thread``) fetches track metadata
  and queue items from ``credentials/headers_auth.json``.
* ``LaptopRemoteBackend`` sends non-blocking HTTP requests (``/playpause``, ``/next``)
  to ``laptop_music_server.py`` running on the Windows laptop.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ytmusicapi import YTMusic
from ytmusicapi.auth.browser import setup_browser

from services.playback_backend import LaptopRemoteBackend
from state.app_state import TOPIC_MUSIC, AppState

log = logging.getLogger(__name__)

CREDENTIALS_DIR = Path(__file__).resolve().parent.parent / "credentials"
QUEUE_LIMIT = 25


@dataclass
class _Track:
    video_id: str
    title: str
    artist: str
    art_url: str | None
    duration_sec: int


class YTMusicService:
    def __init__(
        self,
        app_state: AppState,
        credentials_dir: Path = CREDENTIALS_DIR,
        poll_interval_sec: int = 4,
        backend: LaptopRemoteBackend | None = None,
    ) -> None:
        self._state = app_state
        self._auth_file = credentials_dir / "headers_auth.json"
        self._poll_ticks = max(2, poll_interval_sec)
        self._backend: LaptopRemoteBackend = backend or LaptopRemoteBackend(
            base_url=None
        )
        self._yt: YTMusic | None = None
        self._ready = False
        self._queue: list[_Track] = []
        self._index = -1
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------------ #
    # Background loop
    # ------------------------------------------------------------------ #

    async def run(self) -> None:
        """Start with ``page.run_task(service.run)``; cancel to stop."""
        try:
            await self._backend.start()
            await self._initialise()
            tick = 0
            while True:
                await asyncio.sleep(1.0)
                tick += 1
                try:
                    async with self._lock:
                        if tick % self._poll_ticks == 0:
                            await self._poll_status()
                        else:
                            self._advance_progress_locally()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    log.exception("Music poll failed")
        finally:
            await asyncio.shield(self._backend.stop())

    async def _initialise(self) -> None:
        """Initialise remote controls and optionally load ytmusicapi metadata."""
        self._ready = True
        if not self._auth_file.exists():
            log.warning("Missing %s — remote keys enabled without metadata", self._auth_file)
            self._publish(
                track_title="Laptop Remote Ready",
                artist=f"Target: {self._backend.base_url}",
                controls_enabled=True,
            )
            return
        try:
            self._yt = await asyncio.to_thread(self._create_client_blocking)
            await asyncio.to_thread(self._yt.get_account_info)
        except Exception as exc:
            log.error(
                "YouTube Music auth rejected (%s). Remote buttons still active.",
                type(exc).__name__,
            )
            self._publish(
                track_title="Laptop Remote Ready",
                artist="Auth expired (re-export headers_auth.json)",
                controls_enabled=True,
            )
            return

        await self._preload_first_track()

    async def _preload_first_track(self) -> None:
        try:
            seed = await asyncio.to_thread(self._pick_seed_blocking)
            if seed is not None:
                self._queue = await asyncio.to_thread(self._fetch_queue_blocking, seed)
            if self._queue:
                first = self._queue[0]
                self._index = 0
                self._publish(
                    track_title=first.title,
                    artist=first.artist,
                    album_art_url=first.art_url,
                    duration_sec=first.duration_sec,
                    progress_sec=0,
                    is_playing=False,
                    controls_enabled=True,
                )
                return
        except Exception:
            log.warning("Could not preload initial YouTube Music track", exc_info=True)
        self._publish(
            track_title="Nothing playing", artist="Tap play to control laptop", controls_enabled=True
        )

    # ------------------------------------------------------------------ #
    # Controls (HTTP requests to laptop + metadata sync)
    # ------------------------------------------------------------------ #

    async def play_pause(self) -> None:
        if not self._ready:
            return
        async with self._lock:
            try:
                was_playing = self._state.music.is_playing
                now_playing = await self._backend.play_pause(is_currently_playing=was_playing)
                if self._index < 0 and self._yt is not None:
                    await self._load_queue_metadata(0)
                self._publish(is_playing=now_playing)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._report_error("play/pause", exc)

    async def next_track(self) -> None:
        if not self._ready:
            return
        async with self._lock:
            try:
                await self._backend.next_track()
                if self._yt is not None:
                    next_idx = 0 if self._index < 0 else self._index + 1
                    await self._load_queue_metadata(next_idx)
                    # Also check if the user played something new in the browser.
                    await self._refresh_latest_from_history()
                else:
                    self._publish(is_playing=True, progress_sec=0)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._report_error("next", exc)

    # ------------------------------------------------------------------ #
    # Internals
    # ------------------------------------------------------------------ #

    async def _load_queue_metadata(self, index: int) -> None:
        if not self._queue and self._yt is not None:
            seed = await asyncio.to_thread(self._pick_seed_blocking)
            if seed is not None:
                self._queue = await asyncio.to_thread(self._fetch_queue_blocking, seed)
        if not self._queue:
            return
        if index >= len(self._queue) and self._yt is not None:
            more = await asyncio.to_thread(self._fetch_queue_blocking, self._queue[-1].video_id)
            known = {t.video_id for t in self._queue}
            self._queue.extend(t for t in more if t.video_id not in known)
            if index >= len(self._queue):
                index = 0
        self._index = index
        track = self._queue[index]
        self._publish(
            track_title=track.title,
            artist=track.artist,
            album_art_url=track.art_url,
            duration_sec=track.duration_sec,
            progress_sec=0,
            is_playing=True,
            controls_enabled=True,
        )

    async def _refresh_latest_from_history(self) -> None:
        """Sync metadata if the laptop switched to a new track in YouTube Music."""
        if self._yt is None:
            return
        try:
            latest = await asyncio.to_thread(self._latest_history_track_blocking)
            if latest is not None and (
                not self._queue or latest.video_id != self._queue[max(0, self._index)].video_id
            ):
                self._publish(
                    track_title=latest.title,
                    artist=latest.artist,
                    album_art_url=latest.art_url,
                    duration_sec=latest.duration_sec,
                )
        except Exception:
            log.debug("History refresh skipped", exc_info=True)

    async def _poll_status(self) -> None:
        status = await self._backend.get_status()
        music = self._state.music
        if music.is_playing and music.duration_sec and status.position_sec >= music.duration_sec:
            if self._yt is not None and self._queue:
                await self._load_queue_metadata(self._index + 1)
                return
        self._publish(
            is_playing=not status.paused,
            progress_sec=min(int(status.position_sec), music.duration_sec or int(status.position_sec)),
        )

    def _advance_progress_locally(self) -> None:
        music = self._state.music
        if music.is_playing:
            cap = music.duration_sec if music.duration_sec > 0 else music.progress_sec + 1
            self._publish(progress_sec=min(music.progress_sec + 1, cap))

    def _publish(self, **changes: Any) -> None:
        music = self._state.music
        for name, value in changes.items():
            setattr(music, name, value)
        self._state.notify(TOPIC_MUSIC)

    def _report_error(self, action: str, exc: Exception) -> None:
        log.error("YouTube Music %s failed: %s", action, exc, exc_info=exc)
        music = self._state.music
        self._publish(artist=f"{action} failed: {str(exc)[:50]}", is_playing=music.is_playing)

    # ------------------------------------------------------------------ #
    # Blocking ytmusicapi code: ONLY call through asyncio.to_thread
    # ------------------------------------------------------------------ #

    def _create_client_blocking(self) -> YTMusic:
        raw = self._auth_file.read_text(encoding="utf-8-sig").strip()
        try:
            headers: dict[str, str] = json.loads(raw)
        except json.JSONDecodeError:
            inner = raw.lstrip("{").rstrip("}").strip()
            cleaned = "\n".join(line.strip() for line in inner.splitlines())
            headers = json.loads(setup_browser(headers_raw=cleaned))

        headers = {
            k: v
            for k, v in headers.items()
            if not k.startswith("/") and "." not in k and k.lower() not in ("post", "get", "https")
        }
        if not any(k.lower() == "authorization" for k in headers):
            headers["Authorization"] = "SAPISIDHASH placeholder"
        self._auth_file.write_text(
            json.dumps(headers, indent=4, sort_keys=True), encoding="utf-8"
        )
        return YTMusic(headers)

    def _latest_history_track_blocking(self) -> _Track | None:
        assert self._yt is not None
        history = self._yt.get_history()
        for item in history:
            track = _parse_track(item)
            if track is not None:
                return track
        return None

    def _pick_seed_blocking(self) -> str | None:
        assert self._yt is not None
        history = self._yt.get_history()
        for item in history:
            if item.get("videoId"):
                return item["videoId"]
        liked = self._yt.get_liked_songs(limit=1)
        for item in liked.get("tracks", []):
            if item.get("videoId"):
                return item["videoId"]
        return None

    def _fetch_queue_blocking(self, video_id: str) -> list[_Track]:
        assert self._yt is not None
        data = self._yt.get_watch_playlist(videoId=video_id, limit=QUEUE_LIMIT)
        return [t for t in (_parse_track(raw) for raw in data.get("tracks", [])) if t]


def _parse_track(raw: dict[str, Any]) -> _Track | None:
    video_id = raw.get("videoId")
    if not video_id:
        return None
    artists = raw.get("artists") or []
    thumbs = raw.get("thumbnail") or raw.get("thumbnails") or []
    return _Track(
        video_id=video_id,
        title=raw.get("title") or "Unknown title",
        artist=", ".join(a.get("name", "") for a in artists if a.get("name")) or "Unknown artist",
        art_url=thumbs[-1].get("url") if thumbs else None,
        duration_sec=_parse_length(raw.get("length")) or int(raw.get("duration_seconds") or 0),
    )


def _parse_length(text: str | None) -> int:
    if not text or not re.fullmatch(r"\d+(:\d{1,2}){1,2}", text):
        return 0
    seconds = 0
    for part in text.split(":"):
        seconds = seconds * 60 + int(part)
    return seconds
