"""Focus Mode: Google Calendar agenda, Google Tasks checklist, mini music player."""

from __future__ import annotations

from typing import Any

import flet as ft
from flet.controls.base_control import skip_field

from state.app_state import TOPIC_MUSIC, TOPIC_WORKSPACE
from ui.views.base_view import BaseModeView
from ui.widgets.calendar_widget import CalendarWidget
from ui.widgets.card import build_card
from ui.widgets.music_mini_widget import MusicMiniWidget
from ui.widgets.tasks_widget import TasksWidget

_STATUS_TEXT = {
    "idle": ("Waiting for first sync…", ft.Colors.GREY_500),
    "syncing": ("Syncing…", ft.Colors.GREY_500),
    "setup_required": ("Setup required", ft.Colors.AMBER_400),
    "error": ("Sync error", ft.Colors.RED_300),
}


@ft.control
class FocusModeView(BaseModeView):
    subscribed_topics: tuple[str, ...] = (TOPIC_MUSIC, TOPIC_WORKSPACE)
    # Services (typed Any to keep the UI layer decoupled from service modules).
    workspace_service: Any = skip_field()
    music_service: Any = skip_field()

    def build_content(self) -> ft.Control:
        self._calendar = CalendarWidget()
        self._tasks = TasksWidget()
        self._tasks.set_toggle_handler(self._on_task_toggled)
        self._status = ft.Text(size=12, color=ft.Colors.GREY_500)

        self._music = MusicMiniWidget()
        self._music.set_handlers(self._on_play_pause, self._on_next)

        calendar_card = build_card(
            title="Agenda",
            icon=ft.Icons.CALENDAR_MONTH_OUTLINED,
            subtitle=self._status,
            body=self._calendar,
            expand=3,
        )
        tasks_card = build_card(
            title="Tasks",
            icon=ft.Icons.CHECKLIST,
            body=self._tasks,
            expand=2,
        )
        music_card = ft.Container(
            padding=ft.Padding.symmetric(vertical=10, horizontal=16),
            bgcolor="#171A23",
            border=ft.Border.all(1, "#2A3042"),
            border_radius=ft.BorderRadius.all(14),
            content=self._music,
        )
        return ft.Column(
            expand=True,
            spacing=14,
            controls=[
                ft.Row(expand=True, spacing=14, controls=[calendar_card, tasks_card]),
                music_card,
            ],
        )

    def sync_from_state(self) -> None:
        if self.app_state is None:
            return

        workspace = self.app_state.workspace
        self._calendar.set_events(workspace.events)
        self._tasks.set_tasks(workspace.tasks)
        if workspace.status == "ok" and workspace.last_synced:
            self._status.value = f"Updated {workspace.last_synced:%H:%M}"
            self._status.color = ft.Colors.GREY_500
        else:
            text, colour = _STATUS_TEXT.get(workspace.status, ("", ft.Colors.GREY_500))
            self._status.value = f"{text}: {workspace.error}" if workspace.error else text
            self._status.color = colour

        self._music.sync(self.app_state.music)

    # -- callbacks: fire-and-forget the async service calls on the event loop ----

    def _on_task_toggled(self, task_id: str, completed: bool) -> None:
        if self.workspace_service is not None and self.page is not None:
            self.page.run_task(self.workspace_service.toggle_task, task_id, completed)

    def _on_play_pause(self) -> None:
        if self.music_service is not None and self.page is not None:
            self.page.run_task(self.music_service.play_pause)

    def _on_next(self) -> None:
        if self.music_service is not None and self.page is not None:
            self.page.run_task(self.music_service.next_track)
