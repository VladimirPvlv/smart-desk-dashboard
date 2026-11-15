"""Central observable store (topic-based Pub/Sub)."""

from __future__ import annotations

import logging
from collections.abc import Callable

from state.models import (
    ApexState,
    GoogleWorkspaceState,
    MusicState,
    PingState,
    TelemetryState,
)

log = logging.getLogger(__name__)

Listener = Callable[[], None]

TOPIC_MUSIC = "music"
TOPIC_WORKSPACE = "workspace"
TOPIC_APEX = "apex"
TOPIC_PING = "ping"
TOPIC_TELEMETRY = "telemetry"


class AppState:
    """Shared state container. Services mutate it, then call ``notify(topic)``.

    All methods must be called on the Flet event loop (services run there via
    ``page.run_task``; blocking work is offloaded with ``asyncio.to_thread`` and
    results are applied back on the loop), so no locking is required.
    """

    def __init__(self) -> None:
        self.music = MusicState()
        self.workspace = GoogleWorkspaceState()
        self.apex = ApexState()
        self.ping = PingState()
        self.telemetry = TelemetryState()
        self._listeners: dict[str, list[Listener]] = {}

    def subscribe(self, topic: str, callback: Listener) -> None:
        listeners = self._listeners.setdefault(topic, [])
        if callback not in listeners:
            listeners.append(callback)

    def unsubscribe(self, topic: str, callback: Listener) -> None:
        listeners = self._listeners.get(topic, [])
        if callback in listeners:
            listeners.remove(callback)

    def notify(self, topic: str) -> None:
        for callback in list(self._listeners.get(topic, [])):
            try:
                callback()
            except Exception:  # one bad subscriber must not break the others
                log.exception("Listener for topic %r failed", topic)
