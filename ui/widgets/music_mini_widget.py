"""Compact mini-player for Focus Mode (480x320)."""

from __future__ import annotations

from collections.abc import Callable

import flet as ft

from state.models import MusicState
from ui.widgets.card import format_mm_ss
from ui.widgets.music_common import make_art_box, set_art, sized_art_url

ART_SIZE = 32
MARQUEE_WIDTH = 24
MARQUEE_STEP = 2
MARQUEE_GAP = "   •   "

Handler = Callable[[], None]


@ft.control
class MusicMiniWidget(ft.Container):
    def init(self) -> None:
        self._on_play_pause: Handler | None = None
        self._on_next: Handler | None = None
        self._title = ""
        self._marquee_offset = 0

        self._art = make_art_box(ART_SIZE, 6)
        self._title_text = ft.Text(
            size=11, weight=ft.FontWeight.W_600, color=ft.Colors.WHITE, no_wrap=True
        )
        self._artist_text = ft.Text(
            size=9, color=ft.Colors.GREY_400, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS
        )
        self._time_text = ft.Text(size=9, color=ft.Colors.GREY_500)
        self._play_btn = ft.IconButton(
            icon=ft.Icons.PLAY_ARROW_ROUNDED,
            icon_size=20,
            width=30,
            height=30,
            padding=ft.Padding.all(0),
            icon_color=ft.Colors.INDIGO_200,
            on_click=lambda _: self._on_play_pause and self._on_play_pause(),
        )
        self._next_btn = ft.IconButton(
            icon=ft.Icons.SKIP_NEXT_ROUNDED,
            icon_size=20,
            width=30,
            height=30,
            padding=ft.Padding.all(0),
            icon_color=ft.Colors.INDIGO_200,
            on_click=lambda _: self._on_next and self._on_next(),
        )
        self.content = ft.Row(
            spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                self._art,
                ft.Column(
                    expand=True,
                    spacing=0,
                    controls=[
                        self._title_text,
                        ft.Row(spacing=6, controls=[self._artist_text, self._time_text]),
                    ],
                ),
                self._play_btn,
                self._next_btn,
            ],
        )

    def set_handlers(self, on_play_pause: Handler | None, on_next: Handler | None) -> None:
        self._on_play_pause = on_play_pause
        self._on_next = on_next

    def sync(self, music: MusicState) -> None:
        if music.track_title != self._title:
            self._title = music.track_title
            self._marquee_offset = 0
        self._title_text.value = self._marquee_text(advance=music.is_playing)
        self._artist_text.value = music.artist
        self._time_text.value = (
            f"{format_mm_ss(music.progress_sec)}/{format_mm_ss(music.duration_sec)}"
            if music.duration_sec
            else ""
        )
        set_art(self._art, sized_art_url(music.album_art_url, ART_SIZE * 2), ART_SIZE)
        self._play_btn.icon = (
            ft.Icons.PAUSE_ROUNDED if music.is_playing else ft.Icons.PLAY_ARROW_ROUNDED
        )
        self._play_btn.disabled = not music.controls_enabled
        self._next_btn.disabled = not music.controls_enabled

    def _marquee_text(self, advance: bool) -> str:
        title = self._title
        if len(title) <= MARQUEE_WIDTH:
            return title
        loop = title + MARQUEE_GAP
        if advance:
            self._marquee_offset = (self._marquee_offset + MARQUEE_STEP) % len(loop)
        doubled = loop * 2
        return doubled[self._marquee_offset : self._marquee_offset + MARQUEE_WIDTH]
