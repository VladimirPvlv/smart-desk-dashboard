"""Smart Desk Dashboard entry point and navigation shell (optimized for 480x320)."""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

# On Raspberry Pi / Linux (especially over SSH with DISPLAY=:0 and 480x320 framebuffer
# displays that lack DRI3), disable the GTK ATK D-Bus bridge and use software GL so
# Flutter's Impeller renderer doesn't stall or render a blank surface.
if os.name != "nt":
    os.environ.setdefault("NO_AT_BRIDGE", "1")
    os.environ.setdefault("LIBGL_ALWAYS_SOFTWARE", "1")
    os.environ.setdefault("GDK_BACKEND", "x11")

import flet as ft
from flet.controls.base_control import skip_field

from services.apex_service import ApexService
from services.google_workspace import GoogleWorkspaceService
from services.ping_service import PingService
from services.ytmusic_service import YTMusicService
from state.app_state import AppState
from ui.views.base_view import BaseModeView
from ui.views.focus_view import FocusModeView
from ui.views.free_view import FreeModeView
from ui.views.gaming_view import GamingModeView

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)


@ft.control
class SmartDeskShell(ft.Stack):
    """Keeps all mode views mounted in a Stack so tab switching preserves state."""

    app_state: Any = skip_field()
    workspace_service: Any = skip_field()
    music_service: Any = skip_field()
    apex_service: Any = skip_field()
    ping_service: Any = skip_field()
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
        log.info("Starting background services (Workspace, Music, Apex, Ping)...")
        self._tasks.append(page.run_task(self.workspace_service.run))
        self._tasks.append(page.run_task(self.music_service.run))
        self._tasks.append(page.run_task(self.apex_service.run))
        self._tasks.append(page.run_task(self.ping_service.run))

    def will_unmount(self) -> None:
        for task in self._tasks:
            task.cancel()
        self._tasks.clear()

    def switch_tab(self, index: int) -> None:
        for idx, view in enumerate(self._views):
            view.mark_active(idx == index)
        self.update()


async def main(page: ft.Page) -> None:
    log.info("Initializing page layout for 480x320 display...")
    page.title = "Smart Desk Dashboard"
    page.theme_mode = ft.ThemeMode.DARK
    page.bgcolor = "#0E1016"
    page.padding = 0
    page.spacing = 0

    page.window.width = 480
    page.window.height = 320
    if os.environ.get("SMARTDESK_WINDOWED", "0") != "1":
        page.window.full_screen = True

    app_state = AppState()
    shell = SmartDeskShell(
        app_state=app_state,
        workspace_service=GoogleWorkspaceService(app_state),
        music_service=YTMusicService(app_state),
        apex_service=ApexService(app_state),
        ping_service=PingService(app_state),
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
    log.info("Dashboard UI mounted on page.")
    shell.start_services(page)


if __name__ == "__main__":
    ft.run(main)
