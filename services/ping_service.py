"""Latency monitor for the EU Apex datacenters, using the system ``ping`` binary.

``asyncio.create_subprocess_exec`` keeps the Flet event loop free, and plain ICMP ping
needs no root (``iputils-ping`` on Raspberry Pi OS is already set up for that).
"""

from __future__ import annotations

import asyncio
import logging
import os
import re

from state.app_state import TOPIC_PING, AppState
from state.models import PING_HISTORY_LEN, PING_LOST

log = logging.getLogger(__name__)

# PLACEHOLDER targets: anycast resolvers answer ICMP reliably but are NOT the game
# servers. Replace with the IPs/hostnames you want to measure. Note that many cloud
# endpoints (e.g. *.amazonaws.com) drop ICMP, so pick hosts that actually reply.
FRANKFURT_TARGET = "ec2.eu-central-1.amazonaws.com"
BELGIUM_TARGET = "104.199.82.109"

PING_INTERVAL_SEC = 10.0
PING_TIMEOUT_SEC = 1.5

_IS_WINDOWS = os.name == "nt"
_TIME_RE = re.compile(r"time\s*[=<]\s*([\d.,]+)\s*ms", re.IGNORECASE)


class PingService:
    def __init__(
        self,
        app_state: AppState,
        frankfurt_target: str = FRANKFURT_TARGET,
        belgium_target: str = BELGIUM_TARGET,
        interval_sec: float = PING_INTERVAL_SEC,
    ) -> None:
        self._state = app_state
        self._frankfurt = frankfurt_target
        self._belgium = belgium_target
        self._interval = interval_sec

    async def run(self) -> None:
        """Start with ``page.run_task(service.run)``; cancel to stop."""
        log.info("Ping latency service started (%s, %s).", self._frankfurt, self._belgium)
        first_cycle = True
        while True:
            started = asyncio.get_running_loop().time()
            try:
                frankfurt, belgium = await asyncio.gather(
                    self._ping_once(self._frankfurt), self._ping_once(self._belgium)
                )
                self._record(frankfurt, belgium)
                if first_cycle:
                    log.info(
                        "Initial ping recorded — Frankfurt: %s, Belgium: %s",
                        f"{frankfurt}ms" if frankfurt != PING_LOST else "timeout",
                        f"{belgium}ms" if belgium != PING_LOST else "timeout",
                    )
                    first_cycle = False
            except FileNotFoundError:
                self._state.ping.status = "error"
                self._state.ping.error = "`ping` command not found"
                self._state.notify(TOPIC_PING)
                return
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Ping cycle failed")
            elapsed = asyncio.get_running_loop().time() - started
            await asyncio.sleep(max(0.0, self._interval - elapsed))

    def _record(self, frankfurt_ms: int, belgium_ms: int) -> None:
        ping = self._state.ping
        ping.frankfurt_ms = frankfurt_ms
        ping.belgium_ms = belgium_ms
        ping.frankfurt_history.append(frankfurt_ms)
        ping.belgium_history.append(belgium_ms)
        del ping.frankfurt_history[:-PING_HISTORY_LEN]
        del ping.belgium_history[:-PING_HISTORY_LEN]
        ping.status = "ok"
        ping.error = None
        self._state.notify(TOPIC_PING)

    @staticmethod
    async def _ping_once(host: str) -> int:
        """One ICMP echo. Returns round-trip ms, or ``PING_LOST`` on timeout/failure."""
        if _IS_WINDOWS:
            cmd = ["ping", "-n", "1", "-w", str(int(PING_TIMEOUT_SEC * 1000)), host]
        else:
            cmd = ["ping", "-c", "1", "-W", str(max(1, round(PING_TIMEOUT_SEC))), host]
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=PING_TIMEOUT_SEC + 2)
        except TimeoutError:
            proc.kill()
            await proc.wait()
            return PING_LOST
        except asyncio.CancelledError:
            proc.kill()
            await proc.wait()
            raise
        match = _TIME_RE.search(stdout.decode(errors="replace"))
        if proc.returncode != 0 or match is None:
            return PING_LOST
        return max(1, round(float(match.group(1).replace(",", "."))))
