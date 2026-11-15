"""YouTube Music service.

* ``ytmusicapi`` (synchronous, authenticated with ``credentials/headers_auth.json``)
  supplies track metadata / the up-next queue.
* A ``PlaybackBackend`` (mpv by default) produces the audio and reports play/pause state
  and progress, because ytmusicapi itself cannot play or control anything.

Every blocking call (ytmusicapi and backend IPC) goes through ``asyncio.to_thread``.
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

from services.playback_backend import (
    MpvBackend,
    PlaybackBackend,
    PlayerUnavailableError,
    SimulatedBackend,
)
from state.app_state import TOPIC_MUSIC, AppState

log = logging.getLogger(__name__)

CREDENTIALS_DIR = Path(__file__).resolve().parent.parent / "credentials"
WATCH_URL = "https://music.youtube.com/watch?v={video_id}"
QUEUE_LIMIT = 25
LOAD_GRACE_SEC = 6.0  # ignore "idle" right after loading a track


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
        backend: PlaybackBackend | None = None,
    ) -> None:
        self._state = app_state
        self._auth_file = credentials_dir / "headers_auth.json"
        self._poll_ticks = max(2, poll_interval_sec)  # loop ticks once per second
        self._backend: PlaybackBackend = backend or MpvBackend()
        self._yt: YTMusic | None = None
        self._ready = False
        self._queue: list[_Track] = []
        self._index = -1
        self._loaded_at = 0.0
        # Serialises control calls and status polls (the player IPC is one-at-a-time).
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------------ #
    # Background loop
    # ------------------------------------------------------------------ #

    async def run(self) -> None:
        """Start with ``page.run_task(service.run)``; cancel to stop and kill the player."""
        try:
            if not await self._initialise():
                return
            tick = 0
            while True:
                await asyncio.sleep(1.0)
                tick += 1
                try:
                    async with self._lock:
                        if tick % self._poll_ticks == 0:
                            await self._poll_backend()
                        else:
                            self._advance_progress_locally()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    log.exception("Music poll failed")
        finally:
            await asyncio.shield(asyncio.to_thread(self._backend.stop))

    async def _initialise(self) -> bool:
        if not self._auth_file.exists():
            log.warning("Missing %s", self._auth_file)
            self._publish_placeholder("Setup Required", "No Auth")
            return False
        try:
            self._yt = await asyncio.to_thread(self._create_client_blocking)
            await asyncio.to_thread(self._yt.get_account_info)  # fails when signed out
        except Exception as exc:
            log.error(
                "YouTube Music auth rejected (%s). Re-export headers_auth.json from a "
                "logged-in music.youtube.com request.",
                type(exc).__name__,
            )
            self._publish_placeholder("Auth Error", "Re-export headers_auth.json")
            return False
        try:
            await asyncio.to_thread(self._backend.start)
        except PlayerUnavailableError as exc:
            log.warning("%s — falling back to simulated playback clock", exc)
            self._backend = SimulatedBackend()
            await asyncio.to_thread(self._backend.start)
        self._ready = True
        await self._preload_first_track()
        return True

    async def _preload_first_track(self) -> None:
        """Load the user's most recent track metadata at startup (paused) so the UI is populated."""
        try:
            seed = await asyncio.to_thread(self._pick_seed_blocking)
            if seed is not None:
                self._queue = await asyncio.to_thread(self._fetch_queue_blocking, seed)
            if self._queue:
                first = self._queue[0]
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
            track_title="Nothing playing", artist="Tap play to start", controls_enabled=True
        )

    # ------------------------------------------------------------------ #
    # Controls
    # ------------------------------------------------------------------ #

    async def play_pause(self) -> None:
        if not self._ready:
            return
        async with self._lock:
            try:
                if self._index < 0:  # nothing loaded yet: build a queue and start it
                    await self._start_from_seed()
                    return
                music = self._state.music
                target_paused = music.is_playing  # playing -> pause, paused -> play
                await asyncio.to_thread(self._backend.set_paused, target_paused)
                self._publish(is_playing=not target_paused)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._report_error("play/pause", exc)

    async def next_track(self) -> None:
        if not self._ready:
            return
        async with self._lock:
            try:
                if self._index < 0 and not self._queue:
                    await self._start_from_seed()
                else:
                    next_idx = 1 if self._index < 0 else self._index + 1
                    await self._play_index(next_idx)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._report_error("next", exc)

    # ------------------------------------------------------------------ #
    # Internals (callers hold self._lock)
    # ------------------------------------------------------------------ #

    async def _start_from_seed(self) -> None:
        if not self._queue:
            seed = await asyncio.to_thread(self._pick_seed_blocking)
            if seed is None:
                self._publish(
                    track_title="No songs found",
                    artist="Play something on YouTube Music first",
                )
                return
            self._queue = await asyncio.to_thread(self._fetch_queue_blocking, seed)
        self._index = -1
        await self._play_index(0)

    async def _play_index(self, index: int) -> None:
        if index >= len(self._queue):  # queue exhausted: extend from the last track
            if not self._queue:
                return
            more = await asyncio.to_thread(self._fetch_queue_blocking, self._queue[-1].video_id)
            known = {t.video_id for t in self._queue}
            self._queue.extend(t for t in more if t.video_id not in known)
            if index >= len(self._queue):
                index = 0  # nothing new: loop the queue
        track = self._queue[index]
        await asyncio.to_thread(self._backend.load, WATCH_URL.format(video_id=track.video_id))
        self._index = index
        self._loaded_at = asyncio.get_running_loop().time()
        self._publish(
            track_title=track.title,
            artist=track.artist,
            album_art_url=track.art_url,
            duration_sec=track.duration_sec,
            progress_sec=0,
            is_playing=True,
            controls_enabled=True,
        )

    async def _poll_backend(self) -> None:
        """Every few seconds: re-sync play state/progress from the player."""
        if self._index < 0:
            return
        status = await asyncio.to_thread(self._backend.get_status)
        now = asyncio.get_running_loop().time()
        if status.idle and now - self._loaded_at > LOAD_GRACE_SEC:
            await self._play_index(self._index + 1)  # track finished: auto-advance
            return
        changes: dict[str, Any] = {
            "is_playing": not status.paused and not status.idle,
            "progress_sec": int(status.position_sec),
        }
        if status.duration_sec > 0:
            changes["duration_sec"] = int(status.duration_sec)
        self._publish(**changes)

    def _advance_progress_locally(self) -> None:
        """Between polls, tick progress locally (no I/O) so the UI bar moves smoothly."""
        music = self._state.music
        if music.is_playing and music.duration_sec:
            self._publish(progress_sec=min(music.progress_sec + 1, music.duration_sec))

    # ------------------------------------------------------------------ #
    # State helpers (event loop only)
    # ------------------------------------------------------------------ #

    def _publish(self, **changes: Any) -> None:
        music = self._state.music
        for name, value in changes.items():
            setattr(music, name, value)
        self._state.notify(TOPIC_MUSIC)

    def _publish_placeholder(self, title: str, artist: str) -> None:
        self._publish(
            track_title=title,
            artist=artist,
            album_art_url=None,
            is_playing=False,
            duration_sec=0,
            progress_sec=0,
            controls_enabled=False,
        )

    def _report_error(self, action: str, exc: Exception) -> None:
        log.error("YouTube Music %s failed: %s", action, exc, exc_info=exc)
        music = self._state.music
        self._publish(artist=f"{action} failed: {str(exc)[:60]}", is_playing=music.is_playing)

    # ------------------------------------------------------------------ #
    # Blocking ytmusicapi code: ONLY call through asyncio.to_thread
    # ------------------------------------------------------------------ #

    def _create_client_blocking(self) -> YTMusic:
        """Build the client from headers_auth.json (supports both JSON and raw pasted headers)."""
        raw = self._auth_file.read_text(encoding="utf-8-sig").strip()
        try:
            headers: dict[str, str] = json.loads(raw)
        except json.JSONDecodeError:
            inner = raw.lstrip("{").rstrip("}").strip()
            cleaned = "\n".join(line.strip() for line in inner.splitlines())
            headers = json.loads(setup_browser(headers_raw=cleaned))

        # Strip HTTP/2 pseudo-header values if Chrome DevTools pasted them on separate lines.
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
    """'3:45' -> 225, '1:02:03' -> 3723; anything unparsable -> 0."""
    if not text or not re.fullmatch(r"\d+(:\d{1,2}){1,2}", text):
        return 0
    seconds = 0
    for part in text.split(":"):
        seconds = seconds * 60 + int(part)
    return seconds
