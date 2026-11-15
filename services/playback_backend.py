"""Audio playback backends.

ytmusicapi can browse/search YouTube Music, but it has NO playback or remote-control
endpoints. Actual audio on the Pi is therefore produced by a local player. The default
backend drives ``mpv`` (which resolves YouTube URLs through yt-dlp) over its JSON IPC.

All methods here are BLOCKING; the service always calls them via ``asyncio.to_thread``.
"""

from __future__ import annotations

import itertools
import json
import logging
import os
import shutil
import socket
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Any, Protocol

log = logging.getLogger(__name__)


class PlayerUnavailableError(RuntimeError):
    """The playback backend (mpv) is missing or failed to start."""


@dataclass
class PlayerStatus:
    paused: bool
    position_sec: float
    duration_sec: float
    idle: bool  # nothing loaded / the last track finished


class PlaybackBackend(Protocol):
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def load(self, url: str) -> None: ...
    def set_paused(self, paused: bool) -> None: ...
    def get_status(self) -> PlayerStatus: ...


class SimulatedBackend:
    """In-memory clock fallback when ``mpv`` is not installed on the dev machine.

    Allows the UI, queue navigation, and metadata sync from ``ytmusicapi`` to work
    interactively even before ``mpv`` + ``yt-dlp`` are installed on the host.
    """

    def __init__(self) -> None:
        self._paused: bool = True
        self._loaded: bool = False
        self._position_sec: float = 0.0
        self._last_ts: float = time.monotonic()

    def start(self) -> None:
        self._last_ts = time.monotonic()

    def stop(self) -> None:
        self._loaded = False
        self._paused = True

    def load(self, url: str) -> None:
        self._loaded = True
        self._paused = False
        self._position_sec = 0.0
        self._last_ts = time.monotonic()

    def set_paused(self, paused: bool) -> None:
        self._sync_clock()
        self._paused = paused

    def get_status(self) -> PlayerStatus:
        self._sync_clock()
        return PlayerStatus(
            paused=self._paused,
            position_sec=self._position_sec,
            duration_sec=0.0,
            idle=not self._loaded,
        )

    def _sync_clock(self) -> None:
        now = time.monotonic()
        if self._loaded and not self._paused:
            self._position_sec += max(0.0, now - self._last_ts)
        self._last_ts = now


class MpvBackend:
    """Controls a headless mpv process through its JSON IPC server."""

    def __init__(self, ipc_name: str = "smartdesk-mpv") -> None:
        self._is_windows = os.name == "nt"
        self._ipc_path = (
            rf"\\.\pipe\{ipc_name}" if self._is_windows else f"/tmp/{ipc_name}.sock"
        )
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()
        self._ids = itertools.count(1)

    # -- lifecycle ---------------------------------------------------------

    def start(self) -> None:
        exe = shutil.which("mpv")
        if exe is None:
            raise PlayerUnavailableError("mpv not found (install mpv and yt-dlp)")
        if not self._is_windows and os.path.exists(self._ipc_path):
            os.unlink(self._ipc_path)
        self._proc = subprocess.Popen(
            [
                exe,
                "--idle=yes",
                "--no-video",
                "--no-terminal",
                "--ytdl-format=bestaudio/best",
                f"--input-ipc-server={self._ipc_path}",
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                raise PlayerUnavailableError("mpv exited during startup")
            try:
                self._command("get_property", "idle-active")
                return
            except OSError:
                time.sleep(0.2)
        raise PlayerUnavailableError("mpv IPC did not come up")

    def stop(self) -> None:
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self._proc.kill()
        self._proc = None

    # -- playback ----------------------------------------------------------

    def load(self, url: str) -> None:
        self._command("loadfile", url, "replace")
        self._command("set_property", "pause", False)

    def set_paused(self, paused: bool) -> None:
        self._command("set_property", "pause", paused)

    def get_status(self) -> PlayerStatus:
        return PlayerStatus(
            paused=bool(self._get("pause", True)),
            position_sec=float(self._get("time-pos", 0.0) or 0.0),
            duration_sec=float(self._get("duration", 0.0) or 0.0),
            idle=bool(self._get("idle-active", True)),
        )

    # -- IPC ---------------------------------------------------------------

    def _get(self, prop: str, default: Any) -> Any:
        try:
            value = self._command("get_property", prop)
        except RuntimeError:  # e.g. "property unavailable" while idle
            return default
        return default if value is None else value

    def _command(self, *args: Any) -> Any:
        request_id = next(self._ids)
        payload = json.dumps({"command": list(args), "request_id": request_id}).encode() + b"\n"
        with self._lock:
            if self._is_windows:
                with open(self._ipc_path, "r+b", buffering=0) as pipe:
                    pipe.write(payload)
                    return self._read_reply(pipe.readline, request_id)
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                sock.settimeout(3)
                sock.connect(self._ipc_path)
                sock.sendall(payload)
                reader = sock.makefile("rb")
                return self._read_reply(reader.readline, request_id)

    @staticmethod
    def _read_reply(readline: Any, request_id: int) -> Any:
        while True:
            line = readline()
            if not line:
                raise OSError("mpv IPC closed")
            message = json.loads(line)
            if message.get("request_id") != request_id:
                continue  # asynchronous event, not our reply
            if message.get("error") != "success":
                raise RuntimeError(message.get("error", "mpv error"))
            return message.get("data")
