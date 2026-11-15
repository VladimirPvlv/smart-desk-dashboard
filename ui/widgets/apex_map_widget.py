"""Apex map rotation card: current map, MM:SS countdown, next map."""

from __future__ import annotations

import flet as ft

from state.models import ApexState
from ui.widgets.card import format_mm_ss

APEX_RED = "#E8453C"
_WARNING_SEC = 5 * 60  # timer turns red in the last five minutes


@ft.control
class ApexMapWidget(ft.Container):
    """Presentation only; the owning view subscribes to ``TOPIC_APEX`` and calls ``sync``."""

    def init(self) -> None:
        self._image_url: str | None = None
        self.expand = True
        self.padding = ft.Padding.all(18)
        self.border_radius = ft.BorderRadius.all(12)
        self.bgcolor = "#10131B"
        self.clip_behavior = ft.ClipBehavior.ANTI_ALIAS

        self._mode = ft.Text(
            "BATTLE ROYALE  •  NOW",
            size=11,
            weight=ft.FontWeight.BOLD,
            color=APEX_RED,
            style=ft.TextStyle(letter_spacing=2),
        )
        self._map_name = ft.Text(
            "—", size=30, weight=ft.FontWeight.W_800, color=ft.Colors.WHITE, no_wrap=True
        )
        self._timer_label = ft.Text("NEXT ROTATION IN", size=11, color=ft.Colors.GREY_400)
        self._timer = ft.Text(
            "00:00", size=54, weight=ft.FontWeight.W_900, color=ft.Colors.WHITE
        )
        self._next = ft.Text(size=15, color=ft.Colors.GREY_300, weight=ft.FontWeight.W_500)
        self._note = ft.Text(size=12, color=ft.Colors.AMBER_400, max_lines=2)

        self.content = ft.Column(
            expand=True,
            spacing=2,
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            controls=[
                ft.Column(spacing=2, controls=[self._mode, self._map_name]),
                ft.Column(spacing=0, controls=[self._timer_label, self._timer]),
                ft.Column(
                    spacing=2,
                    controls=[
                        ft.Divider(height=1, color="#2A3042"),
                        self._next,
                        self._note,
                    ],
                ),
            ],
        )

    def sync(self, apex: ApexState) -> None:
        """Copy state into controls. Does not call ``update()``."""
        self._map_name.value = apex.current_map.name
        self._timer.value = format_mm_ss(apex.remaining_sec)
        self._timer.color = (
            APEX_RED if 0 < apex.remaining_sec <= _WARNING_SEC else ft.Colors.WHITE
        )
        self._next.value = f"NEXT:  {apex.next_map.name}" if apex.next_map.name != "—" else ""
        self._note.value = apex.error or ""
        self._note.color = ft.Colors.RED_300 if apex.status == "error" else ft.Colors.AMBER_400
        self._set_background(apex.current_map.image_url)

    def _set_background(self, url: str | None) -> None:
        if url == self._image_url:
            return
        self._image_url = url
        self.image = (
            ft.DecorationImage(src=url, fit=ft.BoxFit.COVER, opacity=0.28) if url else None
        )
