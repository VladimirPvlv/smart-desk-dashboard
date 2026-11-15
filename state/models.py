"""Typed state models shared between services and UI (no Flet imports)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class MusicState:
    """Shared YouTube Music playback state consumed by Focus and Free views."""

    track_title: str = "Nothing playing"
    artist: str = ""
    album_art_url: str | None = None
    is_playing: bool = False
    duration_sec: int = 0
    progress_sec: int = 0
    # False while the service is not ready (no auth / no player): buttons are disabled.
    controls_enabled: bool = False


@dataclass
class CalendarEvent:
    """A single calendar entry. Times are timezone-aware, in local time."""

    title: str
    start_time: datetime
    end_time: datetime
    all_day: bool = False


@dataclass
class TaskItem:
    """A single Google Task."""

    id: str
    title: str
    is_completed: bool = False


@dataclass
class GoogleWorkspaceState:
    """Snapshot of Google Calendar + Google Tasks data."""

    events: list[CalendarEvent] = field(default_factory=list)
    tasks: list[TaskItem] = field(default_factory=list)
    # "idle" | "syncing" | "ok" | "setup_required" | "error"
    status: str = "idle"
    error: str | None = None
    last_synced: datetime | None = None


@dataclass
class ApexMap:
    name: str = "—"
    image_url: str | None = None


@dataclass
class ApexState:
    """Battle Royale map rotation."""

    current_map: ApexMap = field(default_factory=ApexMap)
    next_map: ApexMap = field(default_factory=ApexMap)
    remaining_sec: int = 0
    # "idle" | "ok" | "setup_required" | "error"
    status: str = "idle"
    error: str | None = None


PING_HISTORY_LEN = 30
PING_LOST = -1  # value used for "no reply" in ``*_ms`` and the history lists


@dataclass
class PingState:
    """Latest latency (ms, ``PING_LOST`` if no reply) and rolling history per datacenter."""

    frankfurt_ms: int = PING_LOST
    belgium_ms: int = PING_LOST
    frankfurt_history: list[int] = field(default_factory=list)
    belgium_history: list[int] = field(default_factory=list)
    status: str = "idle"  # "idle" | "ok" | "error"
    error: str | None = None


@dataclass
class TelemetryState:
    """Laptop CPU and GPU temperatures (°C or 'N/A')."""

    cpu_temp: int | str = "N/A"
    gpu_temp: int | str = "N/A"
    status: str = "idle"  # "idle" | "ok" | "offline"
    error: str | None = None
