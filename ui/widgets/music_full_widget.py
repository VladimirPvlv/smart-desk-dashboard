"""Full player for Free Mode scaled for 480x320 screen."""

from __future__ import annotations

from collections.abc import Callable

import flet as ft

from state.models import MusicState
from ui.widgets.card import format_mm_ss
from ui.widgets.music_common import make_art_box, set_art, sized_art_url

ART_SIZE = 76

Handler = Callable[[], None]


@ft.control
class MusicFullWidget(ft.Container):
    def init(self) -> None:
        self._on_play_pause: Handler | None = None
        self._on_next: Handler | None = None
        self.expand = True

        self._art = make_art_box(ART_SIZE, 10)
        self._title = ft.Text(
            size=12,
            weight=ft.FontWeight.BOLD,
            color=ft.Colors.WHITE,
            text_align=ft.TextAlign.CENTER,
            max_lines=1,
            overflow=ft.TextOverflow.ELLIPSIS,
        )
        self._artist = ft.Text(
            size=10,
            color=ft.Colors.GREY_400,
            text_align=ft.TextAlign.CENTER,
            max_lines=1,
            overflow=ft.TextOverflow.ELLIPSIS,
        )
        self._progress = ft.ProgressBar(value=0.0, color=ft.Colors.INDIGO_400, bgcolor="#2A3042")
        self._elapsed = ft.Text(size=9, color=ft.Colors.GREY_500)
        self._total = ft.Text(size=9, color=ft.Colors.GREY_500)
        self._play_btn = ft.IconButton(
            icon=ft.Icons.PLAY_CIRCLE_FILLED,
            icon_size=34,
            width=40,
            height=40,
            padding=ft.Padding.all(0),
            icon_color=ft.Colors.INDIGO_300,
            on_click=lambda _: self._on_play_pause and self._on_play_pause(),
        )
        self._next_btn = ft.IconButton(
            icon=ft.Icons.SKIP_NEXT_ROUNDED,
            icon_size=26,
            width=34,
            height=34,
            padding=ft.Padding.all(0),
            icon_color=ft.Colors.INDIGO_200,
            on_click=lambda _: self._on_next and self._on_next(),
        )
        self.content = ft.Column(
            expand=True,
            scroll=ft.ScrollMode.AUTO,
            alignment=ft.MainAxisAlignment.CENTER,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=3,
            controls=[
                self._art,
                self._title,
                self._artist,
                self._progress,
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[self._elapsed, self._total],
                ),
                ft.Row(
                    alignment=ft.MainAxisAlignment.CENTER,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=8,
                    controls=[self._play_btn, self._next_btn],
                ),
            ],
        )

    def set_handlers(self, on_play_pause: Handler | None, on_next: Handler | None) -> None:
        self._on_play_pause = on_play_pause
        self._on_next = on_next

    def sync(self, music: MusicState) -> None:
        self._title.value = music.track_title
        self._artist.value = music.artist
        self._progress.value = (
            min(music.progress_sec / music.duration_sec, 1.0) if music.duration_sec else 0.0
        )
        self._elapsed.value = format_mm_ss(music.progress_sec)
        self._total.value = format_mm_ss(music.duration_sec) if music.duration_sec else ""
        set_art(self._art, sized_art_url(music.album_art_url, 256), ART_SIZE)
        self._play_btn.icon = (
            ft.Icons.PAUSE_CIRCLE_FILLED if music.is_playing else ft.Icons.PLAY_CIRCLE_FILLED
        )
        self._play_btn.disabled = not music.controls_enabled
        self._next_btn.disabled = not music.controls_enabled
