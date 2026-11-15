"""Smart Desk Dashboard entry point and navigation shell (optimized for 480x320)."""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import subprocess
import sys
from typing import Any

# On Raspberry Pi / Linux (especially over SSH with DISPLAY=:0 and 480x320 framebuffer
# displays that lack DRI3):
# 1. Disable Flutter's Impeller backend (FLET_NO_IMPELLER=true) so Flet's Linux client
#    uses Skia instead of stalling/blanking on OpenGLESSDF without DRI3.
# 2. Disable the GTK ATK accessibility bridge (NO_AT_BRIDGE=1) and allow software GL.
if os.name != "nt":
    os.environ.setdefault("FLET_NO_IMPELLER", "true")
    os.environ.setdefault("NO_AT_BRIDGE", "1")
    os.environ.setdefault("LIBGL_ALWAYS_SOFTWARE", "1")
    if "XDG_RUNTIME_DIR" not in os.environ:
        runtime_dir = f"/run/user/{os.getuid()}"
        if os.path.isdir(runtime_dir):
            os.environ["XDG_RUNTIME_DIR"] = runtime_dir

import flet as ft
from flet.controls.base_control import skip_field

from services.apex_service import ApexService
from services.google_workspace import GoogleWorkspaceService
from services.ping_service import PingService
from services.telemetry_service import TelemetryService
from services.ytmusic_service import YTMusicService
from state.app_state import AppState
from ui.views.base_view import BaseModeView
from ui.views.focus_view import FocusModeView
from ui.views.free_view import FreeModeView
from ui.views.gaming_view import GamingModeView

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

WINDOW_TITLE = "Smart Desk Dashboard"


@ft.control
class SmartDeskShell(ft.Stack):
    """Keeps all mode views mounted in a Stack so tab switching preserves state."""

    app_state: Any = skip_field()
    workspace_service: Any = skip_field()
    music_service: Any = skip_field()
    apex_service: Any = skip_field()
    ping_service: Any = skip_field()
    telemetry_service: Any = skip_field()
    expand: bool | int | None = True

    def init(self) -> None:
        self._views: list[BaseModeView] = [
            FocusModeView(
                app_state=self.app_state,
                workspace_service=self.workspace_service,
                music_service=self.music_service,
                visible=True,
            ),
            FreeModeView(
                app_state=self.app_state,
                music_service=self.music_service,
                visible=False,
            ),
            GamingModeView(app_state=self.app_state, visible=False),
        ]
        self._tasks: list[asyncio.Future] = []
        self.controls = list(self._views)

    def start_services(self, page: ft.Page) -> None:
        """Schedule background services once the shell is mounted on the page."""
        if self._tasks:
            return
        log.info("Starting background services (Workspace, Music, Apex, Ping, Telemetry)...")
        self._tasks.append(page.run_task(self.workspace_service.run))
        self._tasks.append(page.run_task(self.music_service.run))
        self._tasks.append(page.run_task(self.apex_service.run))
        self._tasks.append(page.run_task(self.ping_service.run))
        self._tasks.append(page.run_task(self.telemetry_service.run))
        log.info("All 5 background service tasks scheduled. Dashboard is live!")

    def will_unmount(self) -> None:
        for task in self._tasks:
            task.cancel()
        self._tasks.clear()

    def switch_tab(self, index: int) -> None:
        for idx, view in enumerate(self._views):
            view.mark_active(idx == index)
        self.update()


def _apply_linux_borderless_480x320() -> None:
    """Strip X11 titlebar in-place and snap to 0,0 (480x320) without GTK surface reset."""
    if os.name == "nt":
        return
    try:
        # Remove window decorations in-place via Motif WM hints so the window stays on the
        # 480x320 LCD instead of jumping to an unplugged HDMI output on fullscreen.
        if shutil.which("xprop"):
            subprocess.run(
                [
                    "xprop",
                    "-name",
                    WINDOW_TITLE,
                    "-f",
                    "_MOTIF_WM_HINTS",
                    "32c",
                    "-set",
                    "_MOTIF_WM_HINTS",
                    "0x2, 0x0, 0x0, 0x0, 0x0",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2.0,
            )
        if shutil.which("wmctrl"):
            subprocess.run(
                ["wmctrl", "-r", WINDOW_TITLE, "-e", "0,0,0,480,320"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2.0,
            )
        elif shutil.which("xdotool"):
            subprocess.run(
                [
                    "xdotool",
                    "search",
                    "--name",
                    WINDOW_TITLE,
                    "windowmove",
                    "0",
                    "0",
                    "windowsize",
                    "480",
                    "320",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2.0,
            )
    except Exception:
        log.debug("X11 borderless helper skipped", exc_info=True)


async def main(page: ft.Page) -> None:
    log.info("Initializing page layout for 480x320 display...")
    page.title = WINDOW_TITLE
    page.theme_mode = ft.ThemeMode.DARK
    page.bgcolor = "#0E1016"
    page.padding = 0
    page.spacing = 0

    # NOTE: Do NOT set page.window.full_screen = True or page.window.frameless = True
    # before mounting on Raspberry Pi — GTK/X11 either unmaps the software GL surface
    # or moves the fullscreen window to the disconnected HDMI0 output.
    page.window.width = 480
    page.window.height = 320
    page.window.min_width = 480
    page.window.min_height = 320
    page.window.left = 0
    page.window.top = 0

    app_state = AppState()
    shell = SmartDeskShell(
        app_state=app_state,
        workspace_service=GoogleWorkspaceService(app_state),
        music_service=YTMusicService(app_state),
        apex_service=ApexService(app_state),
        ping_service=PingService(app_state),
        telemetry_service=TelemetryService(app_state),
    )

    page.navigation_bar = ft.NavigationBar(
        height=42,
        bgcolor="#151821",
        indicator_color=ft.Colors.INDIGO_700,
        selected_index=0,
        on_change=lambda e: shell.switch_tab(e.control.selected_index),
        destinations=[
            ft.NavigationBarDestination(
                icon=ft.Icons.DASHBOARD_OUTLINED,
                selected_icon=ft.Icons.DASHBOARD,
                label="Focus",
            ),
            ft.NavigationBarDestination(
                icon=ft.Icons.MUSIC_NOTE_OUTLINED,
                selected_icon=ft.Icons.MUSIC_NOTE,
                label="Free",
            ),
            ft.NavigationBarDestination(
                icon=ft.Icons.SPORTS_ESPORTS_OUTLINED,
                selected_icon=ft.Icons.SPORTS_ESPORTS,
                label="Apex",
            ),
        ],
    )

    page.add(shell)
    page.update()
    log.info("Dashboard UI mounted on page.")

    # Yield briefly so the initial 480x320 UI frame flushes to the display before
    # background services start pushing state updates.
    await asyncio.sleep(0.2)
    shell.start_services(page)

    if os.name != "nt" and os.environ.get("SMARTDESK_WINDOWED", "0") != "1":
        await asyncio.sleep(0.8)
        await asyncio.to_thread(_apply_linux_borderless_480x320)


def _launch_chromium_kiosk(url: str) -> None:
    """On Linux/Raspberry Pi, launch Chromium in 480x320 kiosk mode if available."""
    if os.name == "nt":
        return
    for binary in ("chromium-browser", "chromium", "google-chrome"):
        exe = shutil.which(binary)
        if exe:
            log.info("Launching %s in 480x320 kiosk mode -> %s", binary, url)
            subprocess.Popen(
                [
                    exe,
                    f"--app={url}",
                    "--kiosk",
                    "--window-size=480,320",
                    "--window-position=0,0",
                    "--noerrdialogs",
                    "--disable-infobars",
                    "--check-for-update-interval=31536000",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return
    log.info("Open %s in a browser on your Raspberry Pi.", url)


if __name__ == "__main__":
    use_web = "--web" in sys.argv or os.environ.get("SMARTDESK_WEB", "0") == "1"
    if use_web:
        port = int(os.environ.get("SMARTDESK_PORT", "8550"))
        url = f"http://127.0.0.1:{port}"
        log.info("Starting Smart Desk Dashboard in Web/Kiosk mode on %s", url)
        _launch_chromium_kiosk(url)
        ft.run(main, view=ft.AppView.WEB_BROWSER, host="0.0.0.0", port=port)
    else:
        log.info(
            "Starting Flet desktop mode (FLET_NO_IMPELLER=%s). "
            "Tip: run `python3 main.py --web` for Chromium kiosk mode on SPI screens.",
            os.environ.get("FLET_NO_IMPELLER", "false"),
        )
        ft.run(main)
