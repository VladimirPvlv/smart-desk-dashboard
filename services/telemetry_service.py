"""PC Telemetry polling service (CPU & GPU temperatures from the Windows laptop).

Polls ``http://<LAPTOP_IP>:8080/telemetry`` every 3 seconds using ``requests.get``
inside ``asyncio.to_thread()`` with a strict 2-second timeout so the Flet UI never blocks.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import requests

from services.playback_backend import resolve_laptop_base_url
from state.app_state import TOPIC_TELEMETRY, AppState

log = logging.getLogger(__name__)

POLL_INTERVAL_SEC = 3.0
REQUEST_TIMEOUT_SEC = 2.0


class TelemetryService:
    def __init__(
        self,
        app_state: AppState,
        base_url: str | None = None,
        poll_interval_sec: float = POLL_INTERVAL_SEC,
    ) -> None:
        self._state = app_state
        self._base_url = (base_url or resolve_laptop_base_url()).rstrip("/")
        self._endpoint = f"{self._base_url}/telemetry"
        self._interval = poll_interval_sec

    async def run(self) -> None:
        """Start with ``page.run_task(service.run)``; cancel to stop."""
        log.info("Telemetry service started (target: %s).", self._endpoint)
        first_cycle = True
        while True:
            try:
                data = await asyncio.to_thread(self._fetch_blocking)
                cpu = data.get("cpu_temp", "N/A")
                gpu = data.get("gpu_temp", "N/A")
                self._update(cpu_temp=cpu, gpu_temp=gpu, status="ok", error=None)
                if first_cycle:
                    log.info("Initial telemetry — CPU: %s°C, GPU: %s°C", cpu, gpu)
                    first_cycle = False
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                if first_cycle:
                    log.warning("Laptop telemetry unreachable (%s): %s", self._endpoint, exc)
                    first_cycle = False
                self._update(cpu_temp="N/A", gpu_temp="N/A", status="offline", error=str(exc))

            await asyncio.sleep(self._interval)

    def _fetch_blocking(self) -> dict[str, Any]:
        response = requests.get(self._endpoint, timeout=REQUEST_TIMEOUT_SEC)
        response.raise_for_status()
        payload = response.json()
        return payload if isinstance(payload, dict) else {}

    def _update(
        self,
        *,
        cpu_temp: int | str,
        gpu_temp: int | str,
        status: str,
        error: str | None,
    ) -> None:
        tel = self._state.telemetry
        changed = (
            tel.cpu_temp != cpu_temp
            or tel.gpu_temp != gpu_temp
            or tel.status != status
        )
        tel.cpu_temp = cpu_temp
        tel.gpu_temp = gpu_temp
        tel.status = status
        tel.error = error
        if changed:
            self._state.notify(TOPIC_TELEMETRY)
