"""Free Mode (480x320): YouTube Music remote player, Haifa transit, weather & tech news."""

from __future__ import annotations

from typing import Any

import flet as ft
from flet.controls.base_control import skip_field

from state.app_state import TOPIC_MUSIC
from ui.views.base_view import BaseModeView
from ui.widgets.card import build_card
from ui.widgets.music_full_widget import MusicFullWidget


@ft.control
class FreeModeView(BaseModeView):
    subscribed_topics: tuple[str, ...] = (TOPIC_MUSIC,)
    music_service: Any = skip_field()

    def build_content(self) -> ft.Control:
        self._music = MusicFullWidget()
        self._music.set_handlers(self._on_play_pause, self._on_next)

        music_card = build_card(
            title="YouTube Music",
            icon=ft.Icons.MUSIC_NOTE,
            body=self._music,
            expand=3,
        )
        transit_card = build_card(
            title="Haifa Transit",
            icon=ft.Icons.DIRECTIONS_BUS,
            subtitle="Live arrival timers.",
            expand=1,
        )
        weather_news_card = build_card(
            title="Weather & News",
            icon=ft.Icons.WB_SUNNY_OUTLINED,
            subtitle="Haifa forecast & news.",
            expand=1,
        )
        return ft.Row(
            expand=True,
            spacing=5,
            controls=[
                music_card,
                ft.Column(expand=2, spacing=5, controls=[transit_card, weather_news_card]),
            ],
        )

    def sync_from_state(self) -> None:
        if self.app_state is not None:
            self._music.sync(self.app_state.music)

    def _on_play_pause(self) -> None:
        if self.music_service is not None and self.page is not None:
            self.page.run_task(self.music_service.play_pause)

    def _on_next(self) -> None:
        if self.music_service is not None and self.page is not None:
            self.page.run_task(self.music_service.next_track)
